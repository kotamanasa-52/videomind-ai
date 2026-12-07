import io
from pathlib import Path
from unittest.mock import patch

import pytest

from app import create_app
from config import Config
from services.exceptions import ProcessingError


class AppTestConfig(Config):
    def __init__(self, temp_dir: Path):
        self.SECRET_KEY = "test-secret-key"
        self.TEMP_DIR = temp_dir
        self.MAX_CONTENT_LENGTH_MB = 20
        self.MAX_CONTENT_LENGTH = 20 * 1024 * 1024
        self.MAX_VIDEO_DURATION_SECONDS = 600
        self.JOB_TTL_SECONDS = 3600


@pytest.fixture
def client(tmp_path):
    app = create_app(AppTestConfig(tmp_path / "temp"))
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def test_landing_and_workspace_pages_render(client):
    res_home = client.get("/")
    assert res_home.status_code == 200
    assert b"Less Watching. More Understanding." in res_home.data
    assert b"Get Started" in res_home.data

    res_ws = client.get("/workspace")
    assert res_ws.status_code == 200
    assert b"Turn Your Video Into Knowledge" in res_ws.data
    assert b"Generate Summary" in res_ws.data


def test_upload_rejects_unsupported_extension(client):
    data = {"video": (io.BytesIO(b"hello"), "document.txt")}
    res = client.post("/api/upload", data=data, content_type="multipart/form-data")
    assert res.status_code == 400
    assert "Unsupported file format" in res.get_json()["error"]


def test_youtube_rejects_invalid_url(client):
    res = client.post("/api/youtube", json={"url": "https://example.com/video"})
    assert res.status_code == 400
    assert "YouTube" in res.get_json()["error"]


def test_upload_creates_job_and_completes_results_downloads_and_cleanup(client):
    with patch("routes.video_routes.start_pipeline_thread") as mock_thread:
        data = {"video": (io.BytesIO(b"\x00\x00\x00\x18ftypmp42"), "lecture.mp4")}
        res = client.post("/api/upload", data=data, content_type="multipart/form-data")
        assert res.status_code == 202
        payload = res.get_json()
        job_id = payload["job_id"]
        assert mock_thread.called

    # Simulate completed pipeline result on job_manager
    jm = client.application.config["JOB_MANAGER"]
    summary_obj = {
        "sections": [
            {"title": "Video Overview", "content": "Overview of linear algebra."},
            {"title": "Detailed Summary", "content": "Vectors and matrices explained."},
            {"title": "Main Topics", "content": "- Vectors\n- Matrices"},
            {"title": "Key Concepts", "content": "- Dot product"},
            {"title": "Key Takeaways", "content": "- Linear maps preserve origin."},
            {"title": "Conclusion", "content": "Foundational concepts covered."},
        ],
        "full_text": "## Video Overview\nOverview of linear algebra.",
        "model": "llama3.2:3b",
    }
    jm.mark_completed(job_id, transcript="Vectors and matrices transcript.", summary=summary_obj)

    status_res = client.get(f"/api/status/{job_id}")
    assert status_res.status_code == 200
    assert status_res.get_json()["status"] == "completed"

    result_page = client.get(f"/results/{job_id}")
    assert result_page.status_code == 200
    assert b"Your Video Summary" in result_page.data

    pdf_res = client.get(f"/api/download/{job_id}/pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.data.startswith(b"%PDF")

    txt_res = client.get(f"/api/download/{job_id}/txt")
    assert txt_res.status_code == 200
    assert b"VIDEOMIND AI" in txt_res.data

    # Regenerate preserves old summary if Ollama fails
    with patch(
        "routes.summary_routes.generate_summary_from_transcript",
        side_effect=ProcessingError("Ollama timed out."),
    ):
        regen_fail = client.post(f"/api/regenerate/{job_id}")
        assert regen_fail.status_code == 500
        assert client.get(f"/api/result/{job_id}").get_json()["summary"]["sections"][0]["content"] == "Overview of linear algebra."

    # Regenerate updates summary on success
    new_summary = {
        "sections": [{"title": "Video Overview", "content": "Fresh overview."}],
        "full_text": "## Video Overview\nFresh overview.",
        "model": "llama3.2:3b",
    }
    with patch("routes.summary_routes.generate_summary_from_transcript", return_value=new_summary):
        regen_ok = client.post(f"/api/regenerate/{job_id}")
        assert regen_ok.status_code == 200
        assert regen_ok.get_json()["summary"]["sections"][0]["content"] == "Fresh overview."

    # Delete job cleans temporary files
    job_dir = jm._jobs[job_id].job_dir
    assert job_dir.exists()
    del_res = client.delete(f"/api/job/{job_id}")
    assert del_res.status_code == 200
    assert not job_dir.exists()


def test_retry_failed_job_and_session_isolation(client):
    with patch("routes.video_routes.start_pipeline_thread"):
        res = client.post("/api/youtube", json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"})
        assert res.status_code == 202
        job_id = res.get_json()["job_id"]

    jm = client.application.config["JOB_MANAGER"]
    jm.mark_failed(job_id, "Temporary network error.", retryable=True)

    with patch("routes.video_routes.start_pipeline_thread") as mock_retry:
        retry_res = client.post(f"/api/retry/{job_id}")
        assert retry_res.status_code == 202
        assert mock_retry.called

    # Separate client session cannot access another session's job
    other_client = client.application.test_client()
    assert other_client.get(f"/api/status/{job_id}").status_code == 404
    assert other_client.get(f"/api/download/{job_id}/txt").status_code == 404
