import gc
import logging
from pathlib import Path
from typing import Tuple

from services.exceptions import DependencyError, ProcessingError
from services.video_service import find_ffmpeg_binaries

logger = logging.getLogger(__name__)


def ensure_whisper_ready() -> None:
    """Verify that the Whisper package is installed."""
    try:
        import whisper  # noqa: F401
    except ImportError as exc:
        raise DependencyError(
            "OpenAI Whisper is not installed in the Python environment. "
            "Run 'pip install openai-whisper' and try again."
        ) from exc



def transcribe_audio_file(
    wav_path: Path,
    model_name: str = "base",
    device: str = "cpu",
    language: str = None,
) -> Tuple[str, str]:
    """
    Transcribe a 16 kHz WAV file using Whisper.

    Automatically detects the spoken language by default.
    An optional language code can be supplied when automatic
    detection is incorrect.

    Returns (transcript_text, detected_language).
    """
    ensure_whisper_ready()
    find_ffmpeg_binaries()

    if not wav_path.exists() or wav_path.stat().st_size == 0:
        raise ProcessingError(
            "Extracted audio file is missing or empty.",
            retryable=True,
        )

    import whisper

    model = None

    try:
        try:
            model = whisper.load_model(model_name, device=device)
        except Exception as exc:
            logger.warning("Whisper model loading failed: %s", exc)
            raise DependencyError(
                f"Whisper model '{model_name}' could not be loaded. "
                "Check your Whisper installation and model setup."
            ) from exc

        try:
            options = {
                "task": "transcribe",
                "fp16": (device != "cpu"),
                "temperature": 0,
                "condition_on_previous_text": False,
                "verbose": False,
            }

            # None means automatic language detection.
            if language and language.lower() != "auto":
                options["language"] = language

            result = model.transcribe(str(wav_path), **options)

        except Exception as exc:
            logger.exception("Whisper transcription failed")
            raise ProcessingError(
                "Speech-to-text transcription failed while processing the audio.",
                retryable=True,
            ) from exc

        text = (result.get("text") or "").strip()
        detected_lang = (result.get("language") or "unknown").strip()

        if not text or len(text) < 5:
            raise ProcessingError(
                "No clear spoken content was detected in the video audio. "
                "Please try a video with audible speech.",
                status_code=422,
                retryable=False,
            )

        logger.info(
            "Whisper transcription completed. Language: %s, Characters: %d",
            detected_lang,
            len(text),
        )

        return text, detected_lang

    finally:
        if model is not None:
            del model

        gc.collect()
