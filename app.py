import logging
from flask import Flask, jsonify, redirect, render_template, request, url_for
from werkzeug.exceptions import RequestEntityTooLarge

from config import Config
from routes import get_or_create_session_id
from routes.download_routes import download_bp
from routes.summary_routes import summary_bp
from routes.video_routes import video_bp
from services.cleanup_service import cleanup_stale_temp_entries, ensure_temp_dir
from services.job_manager import JobManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def create_app(config_override=None) -> Flask:
    """Application factory for VideoMind AI."""
    app = Flask(__name__)
    cfg = config_override or Config()

    app.config["SECRET_KEY"] = cfg.SECRET_KEY
    app.config["MAX_CONTENT_LENGTH"] = cfg.MAX_CONTENT_LENGTH
    app.config["SESSION_COOKIE_HTTPONLY"] = cfg.SESSION_COOKIE_HTTPONLY
    app.config["SESSION_COOKIE_SAMESITE"] = cfg.SESSION_COOKIE_SAMESITE
    app.config["VIDEOMIND_CONFIG"] = cfg

    ensure_temp_dir(cfg.TEMP_DIR)
    cleanup_stale_temp_entries(cfg.TEMP_DIR, cfg.JOB_TTL_SECONDS)
    app.config["JOB_MANAGER"] = JobManager(cfg.TEMP_DIR, ttl_seconds=cfg.JOB_TTL_SECONDS)

    app.register_blueprint(video_bp)
    app.register_blueprint(summary_bp)
    app.register_blueprint(download_bp)

    @app.get("/")
    def landing_page():
        return render_template("index.html")

    @app.get("/workspace")
    def workspace_page():
        get_or_create_session_id()
        initial_job_id = request.args.get("job_id", "").strip()
        return render_template(
            "workspace.html",
            max_duration_minutes=cfg.MAX_VIDEO_DURATION_SECONDS // 60,
            max_size_mb=cfg.MAX_CONTENT_LENGTH_MB,
            allowed_extensions=sorted(e.upper() for e in cfg.ALLOWED_EXTENSIONS),
            initial_job_id=initial_job_id,
        )

    @app.get("/results/<job_id>")
    def results_page(job_id: str):
        sid = get_or_create_session_id()
        job_manager = app.config["JOB_MANAGER"]
        job = job_manager.get_job(job_id, sid)
        if not job:
            return render_template("results.html", expired=True, job=None, job_id=job_id), 404
        if job.status in ("queued", "processing"):
            return redirect(url_for("workspace_page", job_id=job_id))
        if job.status == "failed":
            return redirect(url_for("workspace_page", job_id=job_id))
        return render_template(
            "results.html",
            expired=False,
            job=job.to_result_dict(),
            job_id=job_id,
        )

    @app.errorhandler(RequestEntityTooLarge)
    def handle_file_too_large(_exc):
        message = (
            f"The uploaded video exceeds the maximum allowed size of {cfg.MAX_CONTENT_LENGTH_MB} MB."
        )
        if request.path.startswith("/api/"):
            return jsonify({"error": message}), 413
        return render_template("workspace.html", error_banner=message), 413

    @app.errorhandler(404)
    def handle_not_found(_exc):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Endpoint or resource not found."}), 404
        return render_template("index.html"), 404

    return app


app = create_app()

if __name__ == "__main__":
    cfg = app.config["VIDEOMIND_CONFIG"]
    app.run(host="127.0.0.1", port=cfg.PORT, debug=False, threaded=True)
