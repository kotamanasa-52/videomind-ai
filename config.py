import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    """Application configuration optimized for local 8 GB RAM execution."""

    SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    PORT = int(os.environ.get("PORT", 5000))

    # Upload and video limits
    MAX_CONTENT_LENGTH_MB = int(os.environ.get("MAX_CONTENT_LENGTH_MB", 250))
    MAX_CONTENT_LENGTH = MAX_CONTENT_LENGTH_MB * 1024 * 1024
    MAX_VIDEO_DURATION_SECONDS = int(os.environ.get("MAX_VIDEO_DURATION_SECONDS", 600))
    ALLOWED_EXTENSIONS = {"mp4", "mov", "mkv", "webm", "avi"}

    # Whisper speech-to-text settings
    WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "base")
    WHISPER_DEVICE = os.environ.get("WHISPER_DEVICE", "cpu")

    # Ollama local LLM settings
    OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2:3b")
    OLLAMA_TIMEOUT_SECONDS = int(os.environ.get("OLLAMA_TIMEOUT_SECONDS", 180))

    # Processing & resource optimization
    TRANSCRIPT_CHUNK_CHARS = int(os.environ.get("TRANSCRIPT_CHUNK_CHARS", 3800))
    JOB_TTL_SECONDS = int(os.environ.get("JOB_TTL_SECONDS", 3600))
    TEMP_DIR = Path(os.environ.get("TEMP_DIR", BASE_DIR / "temp")).resolve()
    FFMPEG_TIMEOUT_SECONDS = int(os.environ.get("FFMPEG_TIMEOUT_SECONDS", 300))
    YTDLP_TIMEOUT_SECONDS = int(os.environ.get("YTDLP_TIMEOUT_SECONDS", 300))

    # Session cookie hardening
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
