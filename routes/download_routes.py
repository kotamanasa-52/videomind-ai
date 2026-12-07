import io
from flask import Blueprint, current_app, jsonify, send_file

from routes import get_or_create_session_id
from services.exceptions import VideoMindError
from services.export_service import (
    build_safe_download_basename,
    generate_pdf_bytes,
    generate_txt_bytes,
)

download_bp = Blueprint("download_routes", __name__)


@download_bp.get("/api/download/<job_id>/pdf")
def download_pdf(job_id: str):
    """Generate and stream a formatted PDF summary."""
    job_manager = current_app.config["JOB_MANAGER"]
    sid = get_or_create_session_id()
    job = job_manager.get_job(job_id, sid)
    if not job or job.status != "completed" or not job.summary:
        return jsonify({"error": "Completed summary not found or has expired."}), 404

    try:
        pdf_bytes = generate_pdf_bytes(job.video_meta, job.summary)
    except VideoMindError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    stem = build_safe_download_basename(
        job.video_meta.get("title") or job.video_meta.get("filename") or "videomind_summary"
    )
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{stem}_summary.pdf",
    )


@download_bp.get("/api/download/<job_id>/txt")
def download_txt(job_id: str):
    """Generate and stream a plain-text summary."""
    job_manager = current_app.config["JOB_MANAGER"]
    sid = get_or_create_session_id()
    job = job_manager.get_job(job_id, sid)
    if not job or job.status != "completed" or not job.summary:
        return jsonify({"error": "Completed summary not found or has expired."}), 404

    try:
        txt_bytes = generate_txt_bytes(job.video_meta, job.summary)
    except VideoMindError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    stem = build_safe_download_basename(
        job.video_meta.get("title") or job.video_meta.get("filename") or "videomind_summary"
    )
    return send_file(
        io.BytesIO(txt_bytes),
        mimetype="text/plain; charset=utf-8",
        as_attachment=True,
        download_name=f"{stem}_summary.txt",
    )
