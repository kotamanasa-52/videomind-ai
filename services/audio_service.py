import logging
import subprocess
from pathlib import Path

from services.exceptions import DependencyError, ProcessingError
from services.video_service import find_ffmpeg_binaries

logger = logging.getLogger(__name__)


def extract_audio_to_wav(
    input_media_path: Path,
    output_wav_path: Path,
    timeout_seconds: int = 300,
) -> Path:
    """Extract mono 16 kHz PCM WAV audio suitable for Whisper using FFmpeg."""
    ffmpeg_bin, _ = find_ffmpeg_binaries()

    if not input_media_path.exists():
        raise ProcessingError("Source media file could not be found for audio extraction.", retryable=False)

    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(input_media_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(output_wav_path),
    ]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ProcessingError(
            "Audio extraction timed out. Please try a shorter video.",
            status_code=504,
            retryable=True,
        ) from exc
    except OSError as exc:
        raise DependencyError("Could not run FFmpeg to extract audio.") from exc

    if proc.returncode != 0 or not output_wav_path.exists() or output_wav_path.stat().st_size == 0:
        logger.warning("FFmpeg audio extraction failed (rc=%s): %s", proc.returncode, proc.stderr[-400:])
        raise ProcessingError(
            "Failed to extract audio from the video. Ensure the file has a valid audio track.",
            status_code=422,
            retryable=False,
        )

    return output_wav_path
