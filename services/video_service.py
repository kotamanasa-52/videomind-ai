import json
import logging
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional, Set, Tuple
from urllib.parse import parse_qs, urlparse

import yt_dlp
from werkzeug.utils import secure_filename

from services.exceptions import DependencyError, ProcessingError, ValidationError

logger = logging.getLogger(__name__)

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "music.youtube.com",
}
YOUTUBE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")

# Lightweight container header checks before invoking ffprobe
MAGIC_SIGNATURES = {
    "webm": (b"\x1a\x45\xdf\xa3",),
    "mkv": (b"\x1a\x45\xdf\xa3",),
    "avi": (b"RIFF",),
}


def find_ffmpeg_binaries() -> Tuple[str, str]:
    """Locate ffmpeg and ffprobe on PATH or raise a clear DependencyError."""
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise DependencyError(
            "FFmpeg is not installed or not available in your system PATH. "
            "Please install FFmpeg (including ffprobe) and restart the server."
        )
    return ffmpeg, ffprobe


def validate_upload_filename(filename: str, allowed_extensions: Set[str]) -> Tuple[str, str]:
    """Validate and sanitize an uploaded video filename and return (safe_name, extension)."""
    if not filename or not filename.strip():
        raise ValidationError("Please select a video file to upload.")

    safe_name = secure_filename(filename)
    if not safe_name or "." not in safe_name:
        raise ValidationError(
            "Invalid filename. Please upload a valid MP4, MOV, MKV, WEBM, or AVI file."
        )

    ext = safe_name.rsplit(".", 1)[1].lower()
    if ext not in allowed_extensions:
        supported = ", ".join(sorted(e.upper() for e in allowed_extensions))
        raise ValidationError(
            f"Unsupported file format '.{ext}'. Supported formats: {supported}."
        )
    return safe_name, ext


def _quick_container_check(file_path: Path, ext: str) -> None:
    """Perform a fast magic-byte sanity check for known container signatures."""
    try:
        with file_path.open("rb") as fh:
            header = fh.read(16)
    except OSError as exc:
        raise ValidationError("Unable to read the uploaded file.") from exc

    if len(header) < 8:
        raise ValidationError("The uploaded file is empty or too small to be a valid video.")

    if ext in MAGIC_SIGNATURES:
        if not any(header.startswith(sig) for sig in MAGIC_SIGNATURES[ext]):
            raise ValidationError(
                f"The file contents do not match a valid .{ext.upper()} video container."
            )
    elif ext in ("mp4", "mov"):
        # ISO Base Media File Format typically contains 'ftyp' at offset 4 (or early atoms like moov/mdat/wide)
        if header[4:8] not in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip"):
            # Allow ffprobe to be the final authority if non-standard atom order, but reject plain text/HTML
            if header.lstrip().startswith((b"<", b"{", b"%PDF", b"PK\x03\x04", b"\x89PNG", b"\xff\xd8\xff")):
                raise ValidationError(
                    f"The uploaded file is not a valid .{ext.upper()} video."
                )


def probe_video_file(file_path: Path, ext: str, max_duration_seconds: int) -> Dict[str, Any]:
    """Verify container integrity, audio stream presence, and duration via ffprobe."""
    if not file_path.exists() or file_path.stat().st_size == 0:
        raise ValidationError("The uploaded video file is empty.")

    _quick_container_check(file_path, ext)
    _, ffprobe = find_ffmpeg_binaries()

    cmd = [
        ffprobe,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValidationError("Timed out while inspecting the uploaded video file.") from exc
    except OSError as exc:
        raise DependencyError("Could not execute ffprobe to inspect the video.") from exc

    if proc.returncode != 0 or not proc.stdout.strip():
        raise ValidationError(
            "The uploaded file appears to be corrupted or is not a supported video format."
        )

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ValidationError("Could not parse video metadata. The file may be corrupted.") from exc

    streams = data.get("streams") or []
    fmt = data.get("format") or {}

    has_video = any(s.get("codec_type") == "video" for s in streams)
    has_audio = any(s.get("codec_type") == "audio" for s in streams)

    if not has_video:
        raise ValidationError("No video stream was found in the uploaded file.")
    if not has_audio:
        raise ValidationError(
            "This video does not contain an audio track to transcribe."
        )

    duration_raw = fmt.get("duration")
    if duration_raw is None:
        for stream in streams:
            if stream.get("duration") is not None:
                duration_raw = stream.get("duration")
                break

    try:
        duration = float(duration_raw) if duration_raw is not None else 0.0
    except (TypeError, ValueError):
        duration = 0.0

    if duration <= 0:
        raise ValidationError("Could not determine video duration. The file may be incomplete or corrupt.")

    if duration > max_duration_seconds:
        minutes = max_duration_seconds // 60
        raise ValidationError(
            f"Video duration ({int(round(duration))}s) exceeds the maximum allowed limit of {minutes} minutes."
        )

    return {
        "duration_seconds": round(duration, 2),
        "format_name": fmt.get("format_name", ext),
        "size_bytes": file_path.stat().st_size,
        "has_audio": True,
        "has_video": True,
    }


def extract_youtube_video_id(url: str) -> str:
    """Strictly validate a YouTube URL and return its 11-character video ID."""
    if not url or not isinstance(url, str):
        raise ValidationError("Please enter a YouTube video URL.")

    trimmed = url.strip()
    if len(trimmed) > 512:
        raise ValidationError("The provided URL is too long.")

    parsed = urlparse(trimmed)
    if parsed.scheme not in ("http", "https"):
        raise ValidationError("URL must start with http:// or https://.")

    host = (parsed.hostname or "").lower()
    if host not in YOUTUBE_HOSTS:
        raise ValidationError(
            "Only valid YouTube video URLs (youtube.com or youtu.be) are supported."
        )

    video_id: Optional[str] = None
    path = parsed.path or ""

    if host == "youtu.be":
        segment = path.lstrip("/").split("/")[0]
        video_id = segment
    else:
        if path in ("/watch", "/watch/"):
            qs = parse_qs(parsed.query)
            vals = qs.get("v")
            if vals:
                video_id = vals[0]
        elif path.startswith(("/shorts/", "/embed/", "/live/")):
            parts = [p for p in path.split("/") if p]
            if len(parts) >= 2:
                video_id = parts[1]

    if not video_id or not YOUTUBE_ID_PATTERN.match(video_id):
        raise ValidationError(
            "Please provide a valid YouTube video link (for example: https://www.youtube.com/watch?v=...)."
        )

    return video_id


def _map_ytdlp_error(exc: Exception) -> ProcessingError:
    """Translate yt-dlp exceptions into safe, user-friendly error messages."""
    raw = str(exc).lower()
    if "private video" in raw or "this video is private" in raw:
        return ValidationError("This YouTube video is private and cannot be accessed.")
    if "members-only" in raw or "join this channel" in raw:
        return ValidationError("This YouTube video is members-only and cannot be accessed.")
    if "sign in" in raw or "age" in raw or "confirm your age" in raw or "cookies" in raw:
        return ValidationError(
            "This YouTube video requires sign-in or age verification, which VideoMind AI does not bypass."
        )
    if "drm" in raw or "protected" in raw:
        return ValidationError("This video is DRM-protected and cannot be processed.")
    if "video unavailable" in raw or "removed" in raw or "not available" in raw:
        return ValidationError("This YouTube video is unavailable or has been removed.")
    if "timed out" in raw or "network" in raw or "connection" in raw or "getaddrinfo" in raw:
        return ProcessingError(
            "A network interruption occurred while contacting YouTube. Please check your connection and retry.",
            status_code=502,
            retryable=True,
        )
    return ProcessingError(
        "Unable to retrieve this YouTube video. Please verify the link is public and accessible.",
        status_code=400,
        retryable=True,
    )


def fetch_youtube_metadata(youtube_url: str, max_duration_seconds: int) -> Dict[str, Any]:
    """Fetch public YouTube metadata without bypassing restrictions and enforce duration limit."""
    video_id = extract_youtube_video_id(youtube_url)
    canonical_url = f"https://www.youtube.com/watch?v={video_id}"

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": 20,
        "retries": 1,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(canonical_url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        raise _map_ytdlp_error(exc) from exc
    except Exception as exc:
        logger.warning("Unexpected YouTube metadata failure for %s: %s", video_id, exc)
        raise ProcessingError(
            "Could not retrieve metadata for this YouTube video.",
            status_code=502,
            retryable=True,
        ) from exc

    if not info:
        raise ValidationError("Could not retrieve information for this YouTube video.")

    if info.get("is_live"):
        raise ValidationError(
            "Ongoing YouTube live streams cannot be processed. Please use a recorded video under 10 minutes."
        )

    duration = info.get("duration")
    if duration is None or duration <= 0:
        raise ValidationError(
            "Could not verify the duration of this YouTube video."
        )

    if duration > max_duration_seconds:
        minutes = max_duration_seconds // 60
        raise ValidationError(
            f"This YouTube video is {int(round(duration))} seconds long, exceeding the {minutes}-minute maximum limit."
        )

    playable_in_embed = info.get("playable_in_embed")
    if playable_in_embed is None:
        playable_in_embed = True

    return {
        "video_id": video_id,
        "canonical_url": canonical_url,
        "title": info.get("title") or f"YouTube Video ({video_id})",
        "duration_seconds": round(float(duration), 2),
        "uploader": info.get("uploader") or info.get("channel") or "YouTube",
        "thumbnail": info.get("thumbnail"),
        "playable_in_embed": bool(playable_in_embed),
    }


def download_youtube_audio(canonical_url: str, job_dir: Path, timeout_seconds: int = 300) -> Path:
    """Download public YouTube audio stream into job_dir via yt-dlp."""
    find_ffmpeg_binaries()
    output_template = str(job_dir / "yt_source.%(ext)s")

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best",
        "outtmpl": output_template,
        "socket_timeout": 30,
        "retries": 2,
        "noprogress": True,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(canonical_url, download=True)
            downloaded_path = Path(ydl.prepare_filename(info))
    except yt_dlp.utils.DownloadError as exc:
        raise _map_ytdlp_error(exc) from exc
    except Exception as exc:
        logger.warning("YouTube download error: %s", exc)
        raise ProcessingError(
            "Failed to download audio from YouTube. Please retry.",
            status_code=502,
            retryable=True,
        ) from exc

    if not downloaded_path.exists() or downloaded_path.stat().st_size == 0:
        # Fallback scan in job_dir in case extension differed
        candidates = [p for p in job_dir.iterdir() if p.is_file() and p.name.startswith("yt_source.")]
        if not candidates:
            raise ProcessingError("Downloaded YouTube media file was not found.", retryable=True)
        downloaded_path = candidates[0]

    return downloaded_path

