import logging
from pathlib import Path
from flask import Blueprint, current_app, jsonify, request, send_file

from routes import get_or_create_session_id
from services.exceptions import DependencyError, VideoMindError
from services.pipeline_service import start_pipeline_thread
from services.summarization_service import resolve_ollama_model
from services.transcription_service import ensure_whisper_ready
from services.video_service import (
    extract_youtube_video_id,
    fetch_youtube_metadata,
    find_ffmpeg_binaries,
    validate_upload_filename,
)

logger = logging.getLogger(__name__)

video_bp = Blueprint("video_routes", __name__)


@video_bp.get("/api/health")
def health_check():
    """Report real-time availability of FFmpeg, Whisper, and Ollama without side effects."""
    cfg = current_app.config["VIDEOMIND_CONFIG"]
    job_manager = current_app.config["JOB_MANAGER"]

    ffmpeg_ok, ffmpeg_msg = True, "Ready"
    try:
        find_ffmpeg_binaries()
    except DependencyError as exc:
        ffmpeg_ok, ffmpeg_msg = False, exc.message

    whisper_ok, whisper_msg = True, f"Ready ({cfg.WHISPER_MODEL})"
    try:
        ensure_whisper_ready()
    except DependencyError as exc:
        whisper_ok, whisper_msg = False, exc.message

    ollama_ok, ollama_msg = True, f"Ready ({cfg.OLLAMA_MODEL})"
    try:
        resolved = resolve_ollama_model(cfg.OLLAMA_BASE_URL, cfg.OLLAMA_MODEL)
        ollama_msg = f"Ready ({resolved})"
    except DependencyError as exc:
        ollama_ok, ollama_msg = False, exc.message

    return jsonify(
        {
            "ok": ffmpeg_ok and whisper_ok and ollama_ok,
            "busy": job_manager.is_busy(),
            "dependencies": {
                "ffmpeg": {"available": ffmpeg_ok, "message": ffmpeg_msg},
                "whisper": {"available": whisper_ok, "message": whisper_msg},
                "ollama": {"available": ollama_ok, "message": ollama_msg},
            },
        }
    )


@video_bp.post("/api/upload")
def upload_video():
    """Receive an uploaded video file, validate basics, and start processing."""
    cfg = current_app.config["VIDEOMIND_CONFIG"]
    job_manager = current_app.config["JOB_MANAGER"]
    sid = get_or_create_session_id()

    if "video" not in request.files:
        return jsonify({"error": "No video file was provided."}), 400

    uploaded = request.files["video"]
    try:
        safe_name, ext = validate_upload_filename(
            uploaded.filename or "",
            cfg.ALLOWED_EXTENSIONS,
        )
        job = job_manager.create_job(
            owner_sid=sid,
            source_type="upload",
            video_meta={
                "title": Path(safe_name).stem.replace("_", " "),
                "filename": safe_name,
                "extension": ext,
                "source_type": "upload",
            },
        )
    except VideoMindError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    saved_path = job.job_dir / f"source_{safe_name}"
    try:
        uploaded.save(str(saved_path))
        size_bytes = saved_path.stat().st_size
        if size_bytes == 0:
            job_manager.mark_failed(job.job_id, "The uploaded video file is empty.", retryable=False)
            job_manager.delete_job(job.job_id, sid)
            return jsonify({"error": "The uploaded video file is empty."}), 400

        with job_manager._lock:
            job.video_path = saved_path
            job.video_meta["size_bytes"] = size_bytes

        start_pipeline_thread(job.job_id, job_manager, cfg, extra={"ext": ext})
    except Exception:
        logger.exception("Failed saving uploaded file for job %s", job.job_id)
        job_manager.mark_failed(job.job_id, "Could not save the uploaded file.", retryable=False)
        job_manager.delete_job(job.job_id, sid)
        return jsonify({"error": "Failed to store the uploaded video file."}), 500

    return (
        jsonify(
            {
                "job_id": job.job_id,
                "status_url": f"/api/status/{job.job_id}",
                "results_url": f"/results/{job.job_id}",
            }
        ),
        202,
    )


@video_bp.post("/api/youtube/preview")
def preview_youtube():
    """Validate a YouTube URL and fetch public metadata without downloading media."""
    cfg = current_app.config["VIDEOMIND_CONFIG"]
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()

    try:
        meta = fetch_youtube_metadata(url, max_duration_seconds=cfg.MAX_VIDEO_DURATION_SECONDS)
        return jsonify({"valid": True, "meta": meta})
    except VideoMindError as exc:
        return jsonify({"valid": False, "error": exc.message}), exc.status_code


@video_bp.post("/api/youtube")
def submit_youtube():
    """Validate a YouTube URL and start a background summarization job."""
    cfg = current_app.config["VIDEOMIND_CONFIG"]
    job_manager = current_app.config["JOB_MANAGER"]
    sid = get_or_create_session_id()

    data = request.get_json(silent=True) or {}
    url = (data.get("url") or request.form.get("url") or "").strip()

    try:
        video_id = extract_youtube_video_id(url)
        canonical_url = f"https://www.youtube.com/watch?v={video_id}"
        job = job_manager.create_job(
            owner_sid=sid,
            source_type="youtube",
            youtube_url=canonical_url,
            video_meta={
                "title": f"YouTube Video ({video_id})",
                "youtube_id": video_id,
                "youtube_url": canonical_url,
                "source_type": "youtube",
            },
        )
    except VideoMindError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    start_pipeline_thread(job.job_id, job_manager, cfg)
    return (
        jsonify(
            {
                "job_id": job.job_id,
                "status_url": f"/api/status/{job.job_id}",
                "results_url": f"/results/{job.job_id}",
            }
        ),
        202,
    )


@video_bp.get("/api/status/<job_id>")
def job_status(job_id: str):
    """Return real-time processing status for a session-owned job."""
    job_manager = current_app.config["JOB_MANAGER"]
    sid = get_or_create_session_id()
    job = job_manager.get_job(job_id, sid)
    if not job:
        return jsonify({"error": "Job not found or has expired."}), 404
    return jsonify(job.to_status_dict())


@video_bp.post("/api/retry/<job_id>")
def retry_job(job_id: str):
    """Retry a failed job without duplicating uploads or bypassing restrictions."""
    cfg = current_app.config["VIDEOMIND_CONFIG"]
    job_manager = current_app.config["JOB_MANAGER"]
    sid = get_or_create_session_id()

    job = job_manager.get_job(job_id, sid)
    if not job:
        return jsonify({"error": "Job not found or has expired."}), 404

    if job.status != "failed":
        return jsonify({"error": "Only failed jobs can be retried."}), 400

    if not job.retryable:
        return jsonify({"error": job.error or "This job cannot be retried."}), 400

    try:
        prepared = job_manager.prepare_retry(job_id, sid)
    except VideoMindError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    if not prepared:
        return jsonify({"error": "Job not found or has expired."}), 404

    extra = {}
    if prepared.source_type == "upload":
        ext = prepared.video_meta.get("extension") or (
            prepared.video_path.suffix.lstrip(".").lower() if prepared.video_path else ""
        )
        extra["ext"] = ext

    start_pipeline_thread(prepared.job_id, job_manager, cfg, extra=extra)
    return jsonify({"job_id": prepared.job_id, "status": "queued"}), 202


@video_bp.get("/api/media/<job_id>")
def stream_uploaded_media(job_id: str):
    """Stream the temporary uploaded video for playback in the Results workspace."""
    job_manager = current_app.config["JOB_MANAGER"]
    sid = get_or_create_session_id()
    job = job_manager.get_job(job_id, sid)
    if not job:
        return jsonify({"error": "Media not found or session expired."}), 404
    if job.source_type != "upload" or not job.video_path or not job.video_path.exists():
        return jsonify({"error": "Local video playback is unavailable for this job."}), 404

    return send_file(str(job.video_path), conditional=True)


@video_bp.delete("/api/job/<job_id>")
def delete_job(job_id: str):
    """Delete an active session job and clean up its temporary files."""
    job_manager = current_app.config["JOB_MANAGER"]
    sid = get_or_create_session_id()
    job = job_manager.get_job(job_id, sid)
    if not job:
        return jsonify({"error": "Job not found or already cleaned up."}), 404
    if job.status in ("queued", "processing"):
        return jsonify({"error": "Cannot delete a job while processing is active."}), 409

    deleted = job_manager.delete_job(job_id, sid)
    if not deleted:
        return jsonify({"error": "Unable to remove job."}), 400
    return jsonify({"deleted": True})
