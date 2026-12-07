import logging
import os
import shutil
import time
from pathlib import Path
from typing import Iterable, Optional

logger = logging.getLogger(__name__)


def ensure_temp_dir(temp_dir: Path) -> Path:
    """Ensure the root temporary directory exists and return its resolved path."""
    resolved = temp_dir.resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def get_job_temp_dir(temp_dir: Path, job_id: str) -> Path:
    """Return an isolated per-job directory inside temp_dir, preventing traversal."""
    root = ensure_temp_dir(temp_dir)
    safe_id = "".join(c for c in job_id if c.isalnum() or c in ("-", "_"))
    if not safe_id or safe_id != job_id:
        raise ValueError("Invalid job identifier.")
    job_dir = (root / safe_id).resolve()
    if root not in job_dir.parents:
        raise ValueError("Resolved path escapes temporary directory.")
    job_dir.mkdir(parents=True, exist_ok=True)
    return job_dir


def safe_delete_file(file_path: Optional[Path]) -> None:
    """Delete a single file if it exists without raising on transient OS errors."""
    if not file_path:
        return
    try:
        path_obj = Path(file_path)
        if path_obj.is_file():
            path_obj.unlink()
    except OSError as exc:
        logger.warning("Could not delete temporary file %s: %s", file_path, exc)


def safe_delete_files(paths: Iterable[Optional[Path]]) -> None:
    """Delete multiple temporary files safely."""
    for p in paths:
        safe_delete_file(p)


def safe_delete_dir(dir_path: Optional[Path]) -> None:
    """Recursively remove a job temporary directory if it exists."""
    if not dir_path:
        return
    try:
        path_obj = Path(dir_path)
        if path_obj.exists() and path_obj.is_dir():
            shutil.rmtree(path_obj, ignore_errors=True)
    except OSError as exc:
        logger.warning("Could not remove temporary directory %s: %s", dir_path, exc)


def cleanup_stale_temp_entries(temp_dir: Path, max_age_seconds: int, active_job_ids: Optional[set] = None) -> int:
    """Remove orphaned directories/files in temp_dir older than max_age_seconds."""
    root = ensure_temp_dir(temp_dir)
    active_ids = active_job_ids or set()
    now = time.time()
    removed = 0

    for entry in root.iterdir():
        if entry.name == ".gitkeep":
            continue
        if entry.name in active_ids:
            continue
        try:
            mtime = entry.stat().st_mtime
            if (now - mtime) >= max_age_seconds:
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
                removed += 1
        except OSError as exc:
            logger.warning("Failed cleaning stale temp entry %s: %s", entry, exc)

    return removed
