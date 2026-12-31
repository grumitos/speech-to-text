"""Recursos efímeros para recorridos E2E. Nunca se usan las carpetas del usuario."""

import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from speech_to_text.tinyasr import CACHE, MANIFEST

ROOT = Path(__file__).resolve().parents[1]


class Scenario(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory(prefix="stt-e2e-")
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)

    def serve(self, server):
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}"

    def ffmpeg(self, *args):
        if not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")):
            self.skipTest("Se requieren FFmpeg y ffprobe")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", *args], cwd=self.root,
                       check=True, timeout=60)

    def speech(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("Se requiere FFmpeg")
        filters = subprocess.check_output(["ffmpeg", "-hide_banner", "-filters"], timeout=10)
        if b" flite " not in filters:
            self.skipTest("Se requiere FFmpeg con el filtro flite")
        voice = self.root / "reunión viernes.wav"
        phrase = ("Hello and welcome to the meeting. Today is Friday and the weather is wonderful. "
                  "This is a test of the audio system.")
        self.ffmpeg("-f", "lavfi", "-i", f"flite=text='{phrase}':voice=slt",
                    "-ar", "48000", "-ac", "1", voice)
        return voice

    def require_models(self):
        for name, spec in MANIFEST["files"].items():
            path = CACHE / name
            if not path.is_file() or path.stat().st_size != spec["size"]:
                self.skipTest("Faltan modelos en .tinyasr. No se descargan durante las pruebas")

    def environment(self):
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(("GOOGLE_", "GEMINI_"))}
        for scheme in ("http", "https", "all"):
            env[scheme + "_proxy"] = env[scheme.upper() + "_PROXY"] = "http://127.0.0.1:1"
        env.update(PYTHONPATH=str(ROOT), PYTHONUTF8="1", NO_PROXY="127.0.0.1", no_proxy="127.0.0.1",
                   PYTHON_DOTENV_DISABLED="1", COLUMNS="160")
        return env
