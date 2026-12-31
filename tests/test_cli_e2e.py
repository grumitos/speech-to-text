"""De los argumentos de la consola a los TXT y al archivo de los originales."""

import json
import shutil
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from speech_to_text.tinyasr import LANGUAGES
from tests.support import Scenario


class Console(Scenario):
    def setUp(self):
        super().setUp()
        self.source = self.root / "entrada"
        self.source.mkdir()
        self.text = self.root / "salida" / "msg"
        self.archive = self.root / "salida" / "audio"

    def cli(self, *args, code=0, **variables):
        run = subprocess.run([sys.executable, "-m", "speech_to_text", *args],
                             cwd=self.root, env=self.environment() | variables,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             encoding="utf-8", timeout=120)
        self.assertEqual(run.returncode, code, run.stdout)
        return run.stdout

    def test_catalog_and_invalid_options_leave_the_queue_untouched(self):
        pending = self.source / "pendiente.wav"
        pending.write_bytes(b"pending")
        catalog = self.cli("--list-languages")
        codes = catalog.split("|", 1)[1].replace("\n", "").replace(" ", "").split(",")
        self.assertCountEqual(codes, ["auto", *LANGUAGES])
        for args in [("--language", "xx"), ("--prompt", "hola"),
                     ("--provider", "gemini", "--language", "es"),
                     ("--provider", "tinyasr", "--model", "gemini-3.8-flash")]:
            with self.subTest(args=args):
                self.assertIn("error:", self.cli(*args, code=2))
        self.assertEqual(pending.read_bytes(), b"pending")
        self.assertFalse(self.text.parent.exists())

    def local_voice(self):
        self.require_models()
        if not shutil.which("bun"):
            self.skipTest("Se requiere Bun")
        return self.speech()

    def test_mixed_batch_retry_and_duplicate_names(self):
        voice = self.local_voice()
        first = self.source / "01 reunión.ogg"
        silent = self.source / "02 silencio.wav"
        last = self.source / voice.name
        self.ffmpeg("-i", voice, "-c:a", "libopus", first)
        self.ffmpeg("-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "2", silent)
        shutil.copyfile(voice, last)
        shutil.copyfile(voice, self.source / ".privado.wav")
        (self.source / "nota.txt").write_bytes(b"not audio")
        original = {p.name: p.read_bytes() for p in self.source.iterdir()}

        self.cli(code=1)
        for p in (first, last):
            self.assertFalse(p.exists())
            self.assertEqual((self.archive / p.name).read_bytes(), original[p.name])
            result = (self.text / (p.name + ".txt")).read_text("utf-8")
            self.assertIn("en (tinyasr)", result)
            self.assertIn("Friday", result)
        self.assertEqual({p.name for p in self.source.iterdir()},
                         {silent.name, ".privado.wav", "nota.txt"})
        self.assertEqual(silent.read_bytes(), original[silent.name])
        report = self.text / (silent.name + ".txt")
        self.assertIn("ERROR DE TRANSCRIPCIÓN", report.read_text("utf-8"))
        previous = self.text / (last.name + ".txt")
        snapshot = previous.read_bytes()

        shutil.copyfile(voice, silent)
        self.ffmpeg("-i", voice, "-ar", "16000", last)
        replacement = last.read_bytes()
        self.cli("--language", "en")
        self.assertIn("Friday", report.read_text("utf-8"))
        self.assertEqual(previous.read_bytes(), snapshot)
        self.assertIn("Friday", (self.text / (last.name + ".1.txt")).read_text("utf-8"))
        self.assertEqual((self.archive / last.name).read_bytes(), original[last.name])
        self.assertEqual((self.archive / (last.stem + ".1.wav")).read_bytes(), replacement)
        self.assertEqual(len(list(self.text.iterdir())), 4)

    def test_storage_failure_then_archive_failure_then_recovery(self):
        voice = self.local_voice()
        pending = self.source / voice.name
        shutil.copyfile(voice, pending)
        self.text.parent.mkdir()
        self.text.write_bytes(b"occupied")
        self.assertIn("No se pudo guardar", self.cli(code=1))
        self.assertEqual(self.text.read_bytes(), b"occupied")
        self.assertFalse(self.archive.exists())
        self.assertEqual(pending.read_bytes(), voice.read_bytes())

        self.text.unlink()
        self.archive.write_bytes(b"occupied")
        self.cli(code=1)
        saved = self.text / (voice.name + ".txt")
        warning = saved.read_text("utf-8")
        self.assertIn("Friday", warning)
        self.assertIn("ADVERTENCIA", warning)
        self.assertEqual(pending.read_bytes(), voice.read_bytes())

        self.archive.unlink()
        self.cli()
        self.assertFalse(pending.exists())
        self.assertEqual((self.archive / voice.name).read_bytes(), voice.read_bytes())
        self.assertEqual(saved.read_text("utf-8"), warning)
        self.assertNotIn("ADVERTENCIA", (self.text / (voice.name + ".1.txt")).read_text("utf-8"))

    def test_gemini_segment_failure_retry_and_flash(self):
        try:
            from google import genai  # noqa: F401
        except ImportError:
            self.skipTest("Gemini requiere requirements.txt")
        api = ThreadingHTTPServer(("127.0.0.1", 0), GeminiService)
        api.uploads, api.requests, api.deleted = [], [], []
        api.url = self.serve(api)
        settings = dict(GOOGLE_GEMINI_BASE_URL=api.url, GOOGLE_API_KEY="test-only")
        audio = self.source / "sesión.wav"
        self.ffmpeg("-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono", "-t", "1802",
                    "-c:a", "pcm_u8", audio)
        report = self.text / (audio.name + ".txt")

        self.cli("--provider", "gemini", code=1, **settings)
        self.assertTrue(audio.exists())
        self.assertFalse(self.archive.exists())
        failure = report.read_text("utf-8")
        self.assertIn("Tramo 2/2", failure)
        self.assertIn("MAX_TOKENS", failure)
        self.assertNotIn("primera parte", failure)
        self.assertCountEqual(api.deleted, ["files/1", "files/2"])

        self.cli("--provider", "gemini", **settings)
        self.assertIn("primera parte\nsegunda parte", report.read_text("utf-8"))
        self.assertFalse(audio.exists())
        self.assertEqual(len(api.uploads), 4)
        self.assertTrue(all(4_000_000 < size < 6_000_000 for size in api.uploads))
        self.assertEqual(api.requests[0], api.requests[1])
        for request in api.requests:
            self.assertEqual(request["generationConfig"]["audioTranscriptionConfig"]["mode"],
                             "VERBATIM")
        clip = self.source / "número dos.mp3"
        self.ffmpeg("-i", self.archive / audio.name, "-t", "3", clip)
        self.cli("--model", "gemini-3.8-flash", "--prompt", "Con puntuación", **settings)
        self.assertIn("Con puntuación", json.dumps(api.requests[-1], ensure_ascii=False))
        self.assertIn("Resultado Flash.", (self.text / (clip.name + ".txt")).read_text("utf-8"))
        self.assertFalse(clip.exists())
        self.assertCountEqual(api.deleted, [f"files/{i}" for i in range(1, 6)])


class GeminiService(BaseHTTPRequestHandler):
    """Solo simula el servidor externo. La consola usa el SDK real por HTTP local."""

    def log_message(self, *args):
        pass

    def reply(self, body, status=200, **headers):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.reply({"name": urlsplit(self.path).path.split("/", 2)[-1]})

    def do_DELETE(self):
        self.server.deleted.append(urlsplit(self.path).path.split("/", 2)[-1])
        self.reply({})

    def do_POST(self):
        api = self.server
        body = self.rfile.read(int(self.headers["Content-Length"]))
        path = urlsplit(self.path).path
        if path.endswith("/files"):
            return self.reply({}, **{"X-Goog-Upload-URL": api.url + "/upload"})
        if path == "/upload":
            api.uploads.append(len(body))
            name = f"files/{len(api.uploads)}"
            file = dict(name=name, uri=f"{api.url}/{name}", mimeType="audio/mpeg", state="ACTIVE")
            return self.reply({"file": file}, **{"X-Goog-Upload-Status": "final"})
        if not path.endswith(":generateContent"):
            return self.send_error(404)
        api.requests.append(json.loads(body))
        if len(api.requests) == 1:
            details = [{"violations": [{"quotaId": "RequestsPerMinute"}]}, {"retryDelay": "0s"}]
            return self.reply({"error": {"code": 429, "message": "quota", "details": details}}, 429)
        if "flash" in path:
            part = {"text": "Resultado Flash."}
        else:
            text = "primera parte" if len(api.uploads) % 2 else "segunda parte"
            part = {"audioTranscription": {"text": text}}
        reason = "MAX_TOKENS" if len(api.uploads) == 2 else "STOP"
        self.reply({"candidates": [{"finishReason": reason, "content": {"parts": [part]}}]})
