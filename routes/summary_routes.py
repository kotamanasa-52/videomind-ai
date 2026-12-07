from flask import Blueprint, current_app, jsonify

from routes import get_or_create_session_id
from services.exceptions import VideoMindError
from services.summarization_service import generate_summary_from_transcript

summary_bp = Blueprint("summary_routes", __name__)


@summary_bp.get("/api/result/<job_id>")
def get_result(job_id: str):
    """Return the completed summary and metadata for a session-owned job."""
    job_manager = current_app.config["JOB_MANAGER"]
    sid = get_or_create_session_id()
    job = job_manager.get_job(job_id, sid)
    if not job:
        return jsonify({"error": "Result not found or has expired."}), 404
    if job.status == "failed":
        return jsonify({"error": job.error or "Processing failed.", "status": "failed"}), 400
    if job.status != "completed" or not job.summary:
        return jsonify({"error": "Summary is still being generated.", "status": job.status}), 202
    return jsonify(job.to_result_dict())


@summary_bp.post("/api/regenerate/<job_id>")
def regenerate_summary(job_id: str):
    """Regenerate summary from existing transcript without re-transcribing audio."""
    cfg = current_app.config["VIDEOMIND_CONFIG"]
    job_manager = current_app.config["JOB_MANAGER"]
    sid = get_or_create_session_id()
    job = job_manager.get_job(job_id, sid)

    if not job:
        return jsonify({"error": "Job not found or has expired."}), 404
    if job.status != "completed" or not job.transcript:
        return jsonify({"error": "Transcript is not available for regeneration."}), 400
    if job_manager.is_busy():
        return jsonify(
            {"error": "Another video is currently processing. Please wait before regenerating."}
        ), 429

    if not job_manager.set_regenerating(job_id, True):
        return jsonify({"error": "Summary regeneration is already in progress."}), 409

    try:
        title = job.video_meta.get("title") or job.video_meta.get("filename") or "Video"
        new_summary = generate_summary_from_transcript(
            transcript=job.transcript,
            title=title,
            base_url=cfg.OLLAMA_BASE_URL,
            configured_model=cfg.OLLAMA_MODEL,
            chunk_chars=cfg.TRANSCRIPT_CHUNK_CHARS,
            timeout_seconds=cfg.OLLAMA_TIMEOUT_SECONDS,
            regenerate=True,
        )
        job_manager.update_summary(job_id, new_summary)
        return jsonify({"job_id": job_id, "summary": new_summary})
    except VideoMindError as exc:
        job_manager.set_regenerating(job_id, False)
        return jsonify({"error": exc.message}), exc.status_code
    except Exception:
        job_manager.set_regenerating(job_id, False)
        return jsonify({"error": "Failed to regenerate summary. Your previous summary was preserved."}), 500
