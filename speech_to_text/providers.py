from abc import ABC, abstractmethod
from pathlib import Path
from typing import List, Optional

from .config import DEFAULT_LANGUAGE, GEMINI_MODELS, LOCAL_MODEL
from .models import TranscriptionResult


class TranscriptionProvider(ABC):
    name: str
    decodes_original = False

    def close(self) -> None:
        """Libera los recursos compartidos del lote, si los hay."""

    @abstractmethod
    def initialize(self) -> None: ...

    @abstractmethod
    def transcribe(
        self,
        audio_path: Path,
        original_filename: str,
        prompt: str = "",
    ) -> TranscriptionResult: ...

    @abstractmethod
    def available_models(self) -> List[str]: ...

    @abstractmethod
    def max_file_size_mb(self) -> float: ...

    @abstractmethod
    def current_model(self) -> str: ...

    def max_duration_sec(self) -> Optional[float]:
        """Duración máxima por archivo, o None si el proveedor no la limita."""
        return None


def get_provider(model: str | None = None, language: str | None = None) -> TranscriptionProvider:
    """Solo importa las dependencias del motor elegido."""
    if model is None or model == LOCAL_MODEL:
        from .tinyasr import TinyASRProvider

        return TinyASRProvider(language or DEFAULT_LANGUAGE)

    if model not in GEMINI_MODELS:
        raise ValueError(f"Modelo desconocido: {model}")
    from .gemini import GeminiProvider

    return GeminiProvider(model=model)
