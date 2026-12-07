import logging
import threading
from pathlib import Path
from typing import Any, Dict

from config import Config
from services.audio_service import extract_audio_to_wav
from services.cleanup_service import safe_delete_dir, safe_delete_file
from services.exceptions import ValidationError, VideoMindError
from services.job_manager import JobManager
from services.summarization_service import generate_summary_from_transcript
from services.transcription_service import transcribe_audio_file
from services.video_service import (
    download_youtube_audio,
    fetch_youtube_metadata,
    probe_video_file,
)

logger = logging.getLogger(__name__)


def _run_pipeline(job_id: str, job_manager: JobManager, config: Config, extra: Dict[str, Any]) -> None:
    """Execute the sequential 5-stage video summarization pipeline in a background thread."""
    job = None
    wav_path = None
    yt_download_path = None

    with job_manager._lock:
        job = job_manager._jobs.get(job_id)

    if not job or not job.job_dir:
        return

    try:
        # Stage 1: Validate / Retrieve Metadata
        job_manager.set_stage(job_id, "validating")

        if job.source_type == "upload":
            if not job.video_path or not job.video_path.exists():
                raise ValidationError("Uploaded video file could not be located.")
            ext = extra["ext"]
            probe = probe_video_file(
                job.video_path,
                ext=ext,
                max_duration_seconds=config.MAX_VIDEO_DURATION_SECONDS,
            )
            job.video_meta.update(
                {
                    "duration_seconds": probe["duration_seconds"],
                    "format_name": probe["format_name"],
                    "size_bytes": probe["size_bytes"],
                    "playable_local": True,
                }
            )
            media_source_path = job.video_path
        elif job.source_type == "youtube":
            if not job.youtube_url:
                raise ValidationError("Missing YouTube URL.")
            meta = fetch_youtube_metadata(
                job.youtube_url,
                max_duration_seconds=config.MAX_VIDEO_DURATION_SECONDS,
            )
            job.youtube_url = meta["canonical_url"]
            job.video_meta.update(
                {
                    "title": meta["title"],
                    "duration_seconds": meta["duration_seconds"],
                    "uploader": meta["uploader"],
                    "thumbnail": meta["thumbnail"],
                    "youtube_id": meta["video_id"],
                    "youtube_url": meta["canonical_url"],
                    "playable_in_embed": meta["playable_in_embed"],
                    "playable_local": False,
                }
            )
            media_source_path = None
        else:
            raise ValidationError("Unsupported video source type.")

        # Stage 2: Extract Audio (skip only if transcript already cached from a Stage 4 retry)
        if not job.transcript:
            job_manager.set_stage(job_id, "extracting_audio")
            wav_path = job.job_dir / "extracted_audio.wav"

            if job.source_type == "youtube":
                yt_download_path = download_youtube_audio(
                    job.youtube_url,
                    job_dir=job.job_dir,
                    timeout_seconds=config.YTDLP_TIMEOUT_SECONDS,
                )
                media_source_path = yt_download_path

            extract_audio_to_wav(
                input_media_path=media_source_path,
                output_wav_path=wav_path,
                timeout_seconds=config.FFMPEG_TIMEOUT_SECONDS,
            )
            job.audio_path = wav_path

            if yt_download_path:
                safe_delete_file(yt_download_path)
                yt_download_path = None

            # Stage 3: Transcribe with Whisper
            job_manager.set_stage(job_id, "transcribing")
            transcript, detected_lang = transcribe_audio_file(
                wav_path=wav_path,
                model_name=config.WHISPER_MODEL,
                device=config.WHISPER_DEVICE,
                language="te",
            )
            job.transcript = transcript
            job.video_meta["language"] = detected_lang

            # Immediately clean up extracted WAV to save disk & keep temp clean
            safe_delete_file(wav_path)
            job.audio_path = None
            wav_path = None

        # Stage 4: Summarize with local Ollama
        job_manager.set_stage(job_id, "summarizing")
        title = job.video_meta.get("title") or job.video_meta.get("filename") or "Video"
        summary = generate_summary_from_transcript(
            transcript=job.transcript,
            title=title,
            base_url=config.OLLAMA_BASE_URL,
            configured_model=config.OLLAMA_MODEL,
            chunk_chars=config.TRANSCRIPT_CHUNK_CHARS,
            timeout_seconds=config.OLLAMA_TIMEOUT_SECONDS,
            regenerate=False,
        )

        # Stage 5: Finalize
        job_manager.set_stage(job_id, "finalizing")
        job_manager.mark_completed(job_id, transcript=job.transcript, summary=summary)

    except VideoMindError as exc:
        logger.warning("Job %s failed (%s): %s", job_id, type(exc).__name__, exc.message)
        safe_delete_file(wav_path)
        safe_delete_file(yt_download_path)
        job.audio_path = None
        if not exc.retryable and job.job_dir:
            safe_delete_dir(job.job_dir)
            job.video_path = None
        job_manager.mark_failed(job_id, exc.message, retryable=exc.retryable)
    except Exception:
        logger.exception("Unhandled pipeline failure for job %s", job_id)
        safe_delete_file(wav_path)
        safe_delete_file(yt_download_path)
        if job:
            job.audio_path = None
        job_manager.mark_failed(
            job_id,
            "An unexpected error occurred while processing the video. Please try again.",
            retryable=True,
        )


def start_pipeline_thread(
    job_id: str,
    job_manager: JobManager,
    config: Config,
    extra: Dict[str, Any] = None,
) -> threading.Thread:
    """Spawn a background daemon thread for the given job."""
    thread = threading.Thread(
        target=_run_pipeline,
        args=(job_id, job_manager, config, extra or {}),
        daemon=True,
        name=f"videomind-job-{job_id[:8]}",
    )
    thread.start()
    return thread
