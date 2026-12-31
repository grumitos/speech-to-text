"""TinyASR local. Solo la preparación de archivos ausentes requiere red."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen

from .audio import check_ffmpeg
from .config import DEFAULT_LANGUAGE, LOCAL_MODEL
from .models import TranscriptionResult
from .providers import TranscriptionProvider
from .ui import print_state

MANIFEST = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
LANGUAGES = MANIFEST["languages"]
CACHE = Path(__file__).resolve().parent.parent / ".tinyasr"
BASE_URL = f"https://raw.githubusercontent.com/dkaraush/tinyasr/{MANIFEST['revision']}"


def download_asset(target: Path, spec: dict) -> None:
    """Valida el archivo antes de ponerlo a disposición del motor."""
    folder = "web" if target.suffix == ".wasm" else "models"
    url = f"{BASE_URL}/{folder}/{target.name}"
    digest = hashlib.sha256()
    stream = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream, urlopen(url, timeout=120) as response:
            while chunk := response.read(1024 * 1024):
                stream.write(chunk)
                digest.update(chunk)
        if temporary.stat().st_size != spec["size"] or digest.hexdigest() != spec["sha256"]:
            raise ValueError(f"Descarga incompleta o dañada: {target.name}.")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def prepare_assets(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    files = MANIFEST["files"]
    missing = [
        (directory / name, spec) for name, spec in files.items()
        if not (directory / name).is_file() or (directory / name).stat().st_size != spec["size"]
    ]
    if missing:
        mb = sum(spec["size"] for _, spec in missing) / 1_000_000
        print_state("info", f"Descarga inicial de TinyASR desde GitHub ({mb:.1f} MB).")
    for i, (target, spec) in enumerate(missing, 1):
        print_state("loading", f"Descargando {i}/{len(missing)} · {target.name}")
        download_asset(target, spec)


class TinyASRProvider(TranscriptionProvider):
    name = LOCAL_MODEL
    decodes_original = True

    def __init__(self, language: str = DEFAULT_LANGUAGE):
        if language != "auto" and language not in LANGUAGES:
            raise ValueError(f"Idioma no disponible en TinyASR: {language}")
        self.language = language
        self.process: subprocess.Popen | None = None

    def available_models(self) -> list[str]:
        return [LOCAL_MODEL]

    def current_model(self) -> str:
        return f"TinyASR local · {self.language}"

    def max_file_size_mb(self) -> float:
        return float("inf")

    def initialize(self) -> None:
        if not check_ffmpeg():
            raise ValueError("TinyASR requiere ffmpeg y ffprobe en el PATH.")
        bun = shutil.which("bun")
        if not bun:
            raise ValueError("TinyASR requiere Bun en el PATH.")
        prepare_assets(CACHE)
        environment = {k: v for k, v in os.environ.items() if k not in {"GOOGLE_API_KEY", "GEMINI_API_KEY"}}
        self.process = subprocess.Popen(
            [bun, "--no-env-file", "--no-install", str(Path(__file__).with_suffix(".mjs")),
             str(CACHE), self.language],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8", env=environment,
        )
        if not self._receive().get("ready"):
            raise ValueError("No se pudo inicializar TinyASR.")

    def _receive(self) -> dict:
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("Se cerró el motor de TinyASR. Comprueba la instalación de Bun.")
        message = json.loads(line)
        if message.get("error"):
            raise ValueError(message["error"])
        return message

    def transcribe(self, audio_path: Path, original_filename: str, prompt: str = "") -> TranscriptionResult:
        if self.process is None:
            raise RuntimeError("TinyASR no inicializado.")
        if prompt:
            raise ValueError("TinyASR no admite --prompt.")
        result = TranscriptionResult(
            file_name=original_filename, date=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            transcription_text="", model_name=self.current_model(), provider_name=self.name,
        )
        start = time.monotonic()
        try:
            message = json.dumps({"path": str(audio_path.absolute())})
            self.process.stdin.write(message + "\n")
            self.process.stdin.flush()
            reply = self._receive()
            result.transcription_text = reply["text"].strip()
            if not result.transcription_text:
                raise ValueError("TinyASR no detectó voz reconocible.")
            result.model_name = f"{reply['model']} · {reply['language']}"
            if reply.get("fallback"):
                result.model_name += " (reintento)"
        except (OSError, RuntimeError, ValueError, KeyError) as error:
            result.error = str(error)
        result.transcription_time = time.monotonic() - start
        return result

    def close(self) -> None:
        process, self.process = self.process, None
        if process is None:
            return
        with process:
            try:
                process.stdin.close()
                process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
