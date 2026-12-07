"""Custom domain exceptions for user-safe error reporting."""


class VideoMindError(Exception):
    """Base exception carrying a safe, user-facing error message."""

    def __init__(self, message: str, status_code: int = 400, retryable: bool = False):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.retryable = retryable


class ValidationError(VideoMindError):
    """Raised when user input (file, URL, duration, format) fails validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message, status_code=status_code, retryable=False)


class DependencyError(VideoMindError):
    """Raised when a required local dependency (FFmpeg, Whisper, Ollama) is unavailable."""

    def __init__(self, message: str, status_code: int = 503, retryable: bool = True):
        super().__init__(message, status_code=status_code, retryable=retryable)


class ProcessingError(VideoMindError):
    """Raised when media extraction, transcription, or summarization fails."""

    def __init__(self, message: str, status_code: int = 500, retryable: bool = True):
        super().__init__(message, status_code=status_code, retryable=retryable)


class ConcurrencyLimitError(VideoMindError):
    """Raised when another heavy processing job is already active."""

    def __init__(
        self,
        message: str = (
            "Another video is currently being processed. "
            "To protect system memory, only one video can be processed at a time."
        ),
    ):
        super().__init__(message, status_code=429, retryable=True)
