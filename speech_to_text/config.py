from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class GeminiModel:
    """Capacidades de un modelo Gemini para transcribir audio."""

    id: str
    dedicated_transcriber: bool
    max_file_size_mb: float
    max_duration_sec: Optional[float] = None

    @property
    def accepts_prompt(self) -> bool:
        return not self.dedicated_transcriber


GEMINI_FILES_API_LIMIT_MB = 2048
GEMINI_MAX_DURATION_SEC = 30 * 60

LOCAL_MODEL = "tinyasr"
DEFAULT_LANGUAGE = "auto"

GEMINI_MODELS = {
    model.id: model
    for model in (
        GeminiModel(
            id="gemini-3.5-transcribe",
            dedicated_transcriber=True,
            max_file_size_mb=GEMINI_FILES_API_LIMIT_MB,
            max_duration_sec=GEMINI_MAX_DURATION_SEC,
        ),
        GeminiModel(
            id="gemini-3.8-flash",
            dedicated_transcriber=False,
            max_file_size_mb=GEMINI_FILES_API_LIMIT_MB,
            max_duration_sec=GEMINI_MAX_DURATION_SEC,
        ),
        GeminiModel(
            id="gemini-3.5-flash-lite",
            dedicated_transcriber=False,
            max_file_size_mb=GEMINI_FILES_API_LIMIT_MB,
            max_duration_sec=GEMINI_MAX_DURATION_SEC,
        ),
    )
}
DEFAULT_GEMINI_MODEL = "gemini-3.5-transcribe"
AVAILABLE_GEMINI_MODELS = list(GEMINI_MODELS)

NATIVE_AUDIO_MIME_TYPES = {
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".webm": "audio/webm",
    ".wav": "audio/wav",
    ".flac": "audio/flac",
    ".aiff": "audio/aiff",
    ".aif": "audio/aiff",
}
PASSTHROUGH_CODECS = {
    ".mp3": {"mp3"},
    ".m4a": {"aac"},
    ".aac": {"aac"},
    ".ogg": {"vorbis", "opus"},
    ".opus": {"opus"},
    ".webm": {"vorbis", "opus"},
}

TARGET_FORMAT = ".mp3"
TARGET_SAMPLE_RATE = 16000
TARGET_BITRATE = "48k"
SEGMENT_DURATION_MARGIN = 0.9
SILENCE_THRESHOLD_DB = -35
SILENCE_MIN_DURATION_SEC = 0.3

MIN_AUDIO_DURATION_SEC = 1.0
FFMPEG_TIMEOUT_SEC = 1800
FFPROBE_TIMEOUT_SEC = 60
MAX_CONVERSION_WORKERS = 8
REQUEST_TIMEOUT_SEC = 15 * 60
FILE_PROCESSING_TIMEOUT_SEC = 10 * 60
FILE_POLL_INTERVAL_SEC = 2
MAX_RETRIES = 5
RETRY_BASE_DELAY = 5
RETRYABLE_STATUS_CODES = [408, 500, 502, 503, 504]
RATE_LIMIT_RETRIES = 3
RATE_LIMIT_MAX_WAIT_SEC = 120

DEFAULT_INPUT_DIR = Path("entrada")
DEFAULT_OUTPUT_DIR = Path("salida")

AUDIO_EXTENSIONS = set(NATIVE_AUDIO_MIME_TYPES)
