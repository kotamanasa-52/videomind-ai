import io
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from services.exceptions import DependencyError, ValidationError
from services.video_service import (
    extract_youtube_video_id,
    probe_video_file,
    validate_upload_filename,
)


def test_validate_upload_filename_accepts_supported_extensions():
    allowed = {"mp4", "mov", "mkv", "webm", "avi"}
    for ext in allowed:
        safe, parsed_ext = validate_upload_filename(f"My Video (1).{ext}", allowed)
        assert parsed_ext == ext
        assert safe.endswith(f".{ext}")


def test_validate_upload_filename_rejects_unsupported_and_empty():
    allowed = {"mp4", "mov", "mkv", "webm", "avi"}
    with pytest.raises(ValidationError):
        validate_upload_filename("", allowed)
    with pytest.raises(ValidationError):
        validate_upload_filename("notes.pdf", allowed)
    with pytest.raises(ValidationError):
        validate_upload_filename("script.exe", allowed)


def test_extract_youtube_video_id_accepts_valid_links():
    assert extract_youtube_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_video_id("https://youtu.be/dQw4w9WgXcQ?t=12") == "dQw4w9WgXcQ"
    assert extract_youtube_video_id("https://www.youtube.com/shorts/abcDEF12345") == "abcDEF12345"
    assert extract_youtube_video_id("https://m.youtube.com/live/xyz98765432") == "xyz98765432"


def test_extract_youtube_video_id_rejects_unrelated_and_malformed_urls():
    invalid_urls = [
        "",
        "not a url",
        "https://vimeo.com/123456",
        "https://example.com/watch?v=dQw4w9WgXcQ",
        "ftp://youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/watch?v=short",
        "https://www.youtube.com/playlist?list=PL123456",
    ]
    for url in invalid_urls:
        with pytest.raises(ValidationError):
            extract_youtube_video_id(url)


def test_probe_video_file_rejects_over_10_minutes(tmp_path):
    dummy_mp4 = tmp_path / "long_clip.mp4"
    dummy_mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00")

    mock_ffprobe_json = json.dumps(
        {
            "streams": [
                {"codec_type": "video"},
                {"codec_type": "audio"},
            ],
            "format": {"duration": "645.0", "format_name": "mov,mp4,m4a,3gp,3g2,mj2"},
        }
    )

    class Proc:
        returncode = 0
        stdout = mock_ffprobe_json
        stderr = ""

    with patch("services.video_service.find_ffmpeg_binaries", return_value=("ffmpeg", "ffprobe")):
        with patch("services.video_service.subprocess.run", return_value=Proc()):
            with pytest.raises(ValidationError) as exc_info:
                probe_video_file(dummy_mp4, ext="mp4", max_duration_seconds=600)
            assert "10 minutes" in exc_info.value.message


def test_probe_video_file_accepts_valid_duration(tmp_path):
    dummy_mp4 = tmp_path / "valid_clip.mp4"
    dummy_mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00")

    mock_ffprobe_json = json.dumps(
        {
            "streams": [
                {"codec_type": "video"},
                {"codec_type": "audio"},
            ],
            "format": {"duration": "125.5", "format_name": "mp4"},
        }
    )

    class Proc:
        returncode = 0
        stdout = mock_ffprobe_json
        stderr = ""

    with patch("services.video_service.find_ffmpeg_binaries", return_value=("ffmpeg", "ffprobe")):
        with patch("services.video_service.subprocess.run", return_value=Proc()):
            result = probe_video_file(dummy_mp4, ext="mp4", max_duration_seconds=600)
            assert result["duration_seconds"] == 125.5
            assert result["has_audio"] is True
            assert result["has_video"] is True


def test_probe_video_file_rejects_corrupt_header(tmp_path):
    bad_webm = tmp_path / "fake.webm"
    bad_webm.write_bytes(b"<html>not a video</html>")
    with pytest.raises(ValidationError):
        probe_video_file(bad_webm, ext="webm", max_duration_seconds=600)


def test_probe_video_file_reports_missing_ffmpeg(tmp_path):
    dummy_mp4 = tmp_path / "clip.mp4"
    dummy_mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00")
    with patch("services.video_service.shutil.which", return_value=None):
        with pytest.raises(DependencyError):
            probe_video_file(dummy_mp4, ext="mp4", max_duration_seconds=600)
