import logging
import secrets
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from services.cleanup_service import (
    cleanup_stale_temp_entries,
    get_job_temp_dir,
    safe_delete_dir,
    safe_delete_file,
)
from services.exceptions import ConcurrencyLimitError

logger = logging.getLogger(__name__)

STAGES: List[Dict[str, str]] = [
    {"key": "validating", "label": "Receiving and validating video."},
    {"key": "extracting_audio", "label": "Extracting audio using FFmpeg."},
    {"key": "transcribing", "label": "Transcribing audio using Whisper."},
    {"key": "summarizing", "label": "Generating detailed summary using Ollama."},
    {"key": "finalizing", "label": "Preparing final results."},
]

STAGE_INDEX_MAP = {stage["key"]: idx + 1 for idx, stage in enumerate(STAGES)}


@dataclass
class JobRecord:
    """In-memory state for a single active processing job."""

    job_id: str
    owner_sid: str
    source_type: str  # "upload" | "youtube"
    status: str = "queued"  # "queued" | "processing" | "completed" | "failed"
    stage: str = "validating"
    stage_index: int = 1
    stage_message: str = STAGES[0]["label"]
    completed_stages: List[str] = field(default_factory=list)
    error: Optional[str] = None
    retryable: bool = False
    video_meta: Dict[str, Any] = field(default_factory=dict)
    job_dir: Optional[Path] = None
    video_path: Optional[Path] = None
    audio_path: Optional[Path] = None
    youtube_url: Optional[str] = None
    transcript: Optional[str] = None
    summary: Optional[Dict[str, Any]] = None
    regenerating: bool = False
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_status_dict(self) -> Dict[str, Any]:
        return {
            "job_id": self.job_id,
            "source_type": self.source_type,
            "status": self.status,
            "stage": self.stage,
            "stage_index": self.stage_index,
            "total_stages": len(STAGES),
            "stage_message": self.stage_message,
            "completed_stages": list(self.completed_stages),
            "stages": STAGES,
            "error": self.error,
            "retryable": self.retryable,
            "video_meta": self.video_meta,
            "updated_at": self.updated_at,
        }

    def to_result_dict(self) -> Dict[str, Any]:
        return {
            "job_id": self.job_id,
            "source_type": self.source_type,
            "status": self.status,
            "video_meta": self.video_meta,
            "summary": self.summary,
            "regenerating": self.regenerating,
            "has_transcript": bool(self.transcript),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class JobManager:
    """Thread-safe in-memory job coordinator enforcing single-job concurrency."""

    def __init__(self, temp_dir: Path, ttl_seconds: int = 3600):
        self._temp_dir = temp_dir
        self._ttl_seconds = ttl_seconds
        self._lock = threading.RLock()
        self._jobs: Dict[str, JobRecord] = {}
        self._active_job_id: Optional[str] = None

    def create_job(
        self,
        owner_sid: str,
        source_type: str,
        video_meta: Optional[Dict[str, Any]] = None,
        youtube_url: Optional[str] = None,
    ) -> JobRecord:
        with self._lock:
            self._prune_expired_locked()
            if self._active_job_id and self._active_job_id in self._jobs:
                active = self._jobs[self._active_job_id]
                if active.status in ("queued", "processing"):
                    raise ConcurrencyLimitError()

            job_id = secrets.token_urlsafe(16)
            job_dir = get_job_temp_dir(self._temp_dir, job_id)
            record = JobRecord(
                job_id=job_id,
                owner_sid=owner_sid,
                source_type=source_type,
                status="queued",
                stage="validating",
                stage_index=1,
                stage_message=STAGES[0]["label"],
                video_meta=video_meta or {},
                job_dir=job_dir,
                youtube_url=youtube_url,
            )
            self._jobs[job_id] = record
            self._active_job_id = job_id
            return record

    def get_job(self, job_id: str, owner_sid: str) -> Optional[JobRecord]:
        with self._lock:
            self._prune_expired_locked()
            job = self._jobs.get(job_id)
            if not job or job.owner_sid != owner_sid:
                return None
            return job

    def is_busy(self) -> bool:
        with self._lock:
            if not self._active_job_id:
                return False
            active = self._jobs.get(self._active_job_id)
            return bool(active and active.status in ("queued", "processing"))

    def set_stage(self, job_id: str, stage_key: str, custom_message: Optional[str] = None) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            idx = STAGE_INDEX_MAP.get(stage_key, 1)
            job.status = "processing"
            job.stage = stage_key
            job.stage_index = idx
            job.stage_message = custom_message or STAGES[idx - 1]["label"]
            job.completed_stages = [s["key"] for s in STAGES[: idx - 1]]
            job.updated_at = time.time()

    def mark_completed(self, job_id: str, transcript: str, summary: Dict[str, Any]) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job.status = "completed"
            job.stage = "finalizing"
            job.stage_index = len(STAGES)
            job.stage_message = "Summary ready."
            job.completed_stages = [s["key"] for s in STAGES]
            job.error = None
            job.retryable = False
            job.transcript = transcript
            job.summary = summary
            job.updated_at = time.time()
            if self._active_job_id == job_id:
                self._active_job_id = None

    def mark_failed(self, job_id: str, error_message: str, retryable: bool = True) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job.status = "failed"
            job.error = error_message
            job.retryable = retryable
            job.updated_at = time.time()
            if self._active_job_id == job_id:
                self._active_job_id = None

    def prepare_retry(self, job_id: str, owner_sid: str) -> Optional[JobRecord]:
        with self._lock:
            self._prune_expired_locked()
            job = self._jobs.get(job_id)
            if not job or job.owner_sid != owner_sid:
                return None
            if self._active_job_id and self._active_job_id != job_id:
                active = self._jobs.get(self._active_job_id)
                if active and active.status in ("queued", "processing"):
                    raise ConcurrencyLimitError()
            if job.status in ("queued", "processing"):
                raise ConcurrencyLimitError("This job is already in progress.")

            # Clean stale audio artifact before retrying
            if job.audio_path:
                safe_delete_file(job.audio_path)
                job.audio_path = None
            if job.job_dir and not job.job_dir.exists():
                job.job_dir = get_job_temp_dir(self._temp_dir, job.job_id)

            job.status = "queued"
            job.stage = "validating"
            job.stage_index = 1
            job.stage_message = STAGES[0]["label"]
            job.completed_stages = []
            job.error = None
            job.retryable = False
            job.updated_at = time.time()
            self._active_job_id = job.job_id
            return job

    def set_regenerating(self, job_id: str, flag: bool) -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return False
            if flag and job.regenerating:
                return False
            job.regenerating = flag
            job.updated_at = time.time()
            return True

    def update_summary(self, job_id: str, summary: Dict[str, Any]) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job.summary = summary
            job.regenerating = False
            job.updated_at = time.time()

    def delete_job(self, job_id: str, owner_sid: str) -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job or job.owner_sid != owner_sid:
                return False
            if job.status in ("queued", "processing"):
                return False
            self._jobs.pop(job_id, None)
            if self._active_job_id == job_id:
                self._active_job_id = None
            safe_delete_dir(job.job_dir)
            return True

    def _prune_expired_locked(self) -> None:
        now = time.time()
        expired_ids = [
            jid
            for jid, job in self._jobs.items()
            if job.status not in ("queued", "processing")
            and (now - job.updated_at) >= self._ttl_seconds
        ]
        for jid in expired_ids:
            job = self._jobs.pop(jid, None)
            if job and job.job_dir:
                safe_delete_dir(job.job_dir)

        active_ids = set(self._jobs.keys())
        cleanup_stale_temp_entries(self._temp_dir, self._ttl_seconds, active_job_ids=active_ids)
