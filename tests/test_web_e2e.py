"""Servidor real en loopback y Chromium sin interfaz, perfil ni micrófono del usuario."""

import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from contextlib import ExitStack
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from speech_to_text import tinyasr, web
from tests.support import Scenario


def find_browser():
    if os.getenv("CHROME_BIN"):
        return os.environ["CHROME_BIN"]
    for name in ("chromium", "chromium-browser", "google-chrome", "chrome", "msedge"):
        if path := shutil.which(name):
            return path
    if sys.platform == "win32":
        import winreg
        for app in ("chrome.exe", "msedge.exe"):
            try:
                key = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{app}"
                return winreg.QueryValue(winreg.HKEY_LOCAL_MACHINE, key)
            except OSError:
                continue


def wait_for(check, description, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := check():
            return result
        time.sleep(0.1)
    raise AssertionError(f"Tiempo agotado esperando {description}")


class Web(Scenario):
    def setUp(self):
        super().setUp()
        self.server = web.create_server(0)
        self.url = self.serve(self.server)

    def request(self, path, method="GET", **headers):
        conn = HTTPConnection(web.HOST, self.server.server_port, timeout=5)
        try:
            conn.request(method, path, headers=headers)
            with conn.getresponse() as response:
                return response.status, response.headers, response.read()
        finally:
            conn.close()

    def test_local_server_boundaries(self):
        self.assertTrue(web.already_running(self.server.server_port))
        for path in (*web.STATIC, "/config.js"):
            status, headers, data = self.request(path)
            self.assertEqual(status, 200, path)
            self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
            self.assertEqual(headers["Cross-Origin-Resource-Policy"], "same-origin")
            self.assertTrue(data)
        for path in ("/.env", "/.git/config", "/entrada/file.wav", "/salida/msg/file.txt",
                     "/models/../.env", "/models/unknown.gz"):
            self.assertEqual(self.request(path)[0], 404, path)
        self.assertEqual(self.request("/", method="POST")[0], 501)
        self.assertEqual(self.request("/", Host="other.invalid")[0], 403)
        self.assertEqual(self.request("/config.js", **{"Sec-Fetch-Site": "cross-site"})[0], 403)

    def test_interrupted_install_recovery_offline_use_and_corruption(self):
        class ModelSource(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.server.requests.append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(self.server.data)

        source = ThreadingHTTPServer(("127.0.0.1", 0), ModelSource)
        source.requests = []
        url = self.serve(source)
        body = gzip.compress(b"model")
        pack = self.root / "test.gz"
        pack.write_bytes(b"old")
        spec = {"files": {pack.name: {"sha256": hashlib.sha256(body).hexdigest(), "size": len(body)}}}
        with (patch.object(web, "CACHE", self.root), patch.object(web, "MANIFEST", spec),
              patch.object(tinyasr, "MANIFEST", spec), patch.object(tinyasr, "BASE_URL", url)):
            source.data = bytes(len(body))
            with self.assertRaises(ValueError):
                tinyasr.prepare_assets(self.root)
            self.assertEqual(list(self.root.iterdir()), [pack])
            self.assertEqual(pack.read_bytes(), b"old")
            source.data = body
            tinyasr.prepare_assets(self.root)
            tinyasr.prepare_assets(self.root)
            self.assertEqual(source.requests, ["/models/test.gz", "/models/test.gz"])
            status, headers, payload = self.request("/models/test.gz")
            self.assertEqual(status, 200)
            self.assertEqual(headers["Content-Encoding"], "gzip")
            self.assertEqual(gzip.decompress(payload), b"model")
            pack.write_bytes(bytes(len(body)))
            self.assertEqual(self.request("/models/test.gz")[0], 500)

    def launch(self, voice):
        try:
            from websockets.sync.client import connect
        except ImportError:
            self.skipTest("Se requiere websockets de requirements.txt")
        browser = find_browser()
        if not browser:
            self.skipTest("Se requiere Chromium, Chrome o Edge. Se puede indicar con CHROME_BIN")
        profile = self.root / "profile"
        process = subprocess.Popen([
            browser, "--headless", "--no-first-run", "--no-default-browser-check",
            "--disable-background-networking", "--disable-extensions", "--mute-audio",
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-audio-capture={voice}", f"--user-data-dir={profile}",
            "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1",
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1", "about:blank",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.stop_process, process)
        port_file = profile / "DevToolsActivePort"
        wait_for(port_file.exists, "el navegador de prueba")
        port = int(port_file.read_text().splitlines()[0])
        http = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            http.request("GET", "/json/list")
            pages = json.load(http.getresponse())
        finally:
            http.close()
        page = next(item for item in pages if item["type"] == "page")
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.socket = stack.enter_context(connect(page["webSocketDebuggerUrl"], close_timeout=2))
        self.serial = 0
        self.addCleanup(self.call, "Browser.close")
        self.call("Browser.setDownloadBehavior", behavior="allow", downloadPath=str(self.root))
        self.call("Page.navigate", url=self.url)
        self.until("document.getElementById('file')?.disabled === false")

    def stop_process(self, process):
        if process.poll() is None:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

    def call(self, method, **params):
        self.serial += 1
        self.socket.send(json.dumps(dict(id=self.serial, method=method, params=params)))
        while True:
            message = json.loads(self.socket.recv(timeout=15))
            if message.get("id") == self.serial:
                self.assertNotIn("error", message, method)
                return message["result"]

    def js(self, expression):
        result = self.call("Runtime.evaluate", expression=expression, returnByValue=True,
                           userGesture=True)
        self.assertNotIn("exceptionDetails", result, expression)
        return result["result"].get("value")

    def until(self, expression):
        wait_for(lambda: self.js(expression), expression)

    def test_browser_batch_exports_and_microphone(self):
        self.require_models()
        voice = self.speech()
        broken = self.root / "roto.wav"
        broken.write_bytes(b"invalid")
        self.launch(voice)
        self.assertEqual(self.js("document.querySelector('#lang').options.length"), len(web.LANGUAGES) + 1)
        self.assertTrue(self.js("document.querySelector('#batch').hidden"))
        root = self.call("DOM.getDocument")["root"]
        node = self.call("DOM.querySelector", nodeId=root["nodeId"], selector="#file")
        self.call("DOM.setFileInputFiles", nodeId=node["nodeId"], files=[str(broken), str(voice)])
        self.until("document.querySelector('#statusText').textContent === '1 de 2 con texto'")
        text = self.js("document.querySelector('#transcript').textContent")
        self.assertIn("Friday", text)
        self.js("document.querySelector('[data-view=words]').click()")
        self.assertTrue(self.js("document.querySelectorAll('#wordlist time').length > 5"))
        for button, name in [("txtBtn", voice.name + ".txt"), ("srtBtn", voice.name + ".srt"),
                             ("batchSave", "Transcripciones.txt")]:
            self.js(f"document.getElementById('{button}').click()")
            target = self.root / name
            wait_for(target.is_file, name)
            result = target.read_text("utf-8")
            self.assertIn("Friday", result)
            if button == "srtBtn":
                self.assertRegex(result, r"\d\d:\d\d:\d\d,\d{3} --> \d\d:\d\d:\d\d,\d{3}")
            if button == "batchSave":
                self.assertIn(broken.name, result)
                self.assertIn(voice.name, result)

        self.js("""window.originalMic = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
                   navigator.mediaDevices.getUserMedia = async () => {throw new DOMException('', 'NotAllowedError')};
                   document.querySelector('#recBtn').click()""")
        self.until("document.querySelector('#statusText').textContent.includes('bloqueó')")
        self.js("""navigator.mediaDevices.getUserMedia = () => new Promise(() => {});
                   document.querySelector('#recBtn').click()""")
        self.until("document.querySelector('#recLabel').textContent === 'Cancelar'")
        self.js("document.querySelector('#recBtn').click()")
        self.assertEqual(self.js("document.querySelector('#transcript').textContent"), text)
        self.assertFalse(self.js("document.querySelector('#batchSave').disabled"))

        self.js("""navigator.mediaDevices.getUserMedia = window.originalMic;
                   document.querySelector('#lang').value = 'en';
                   document.querySelector('#recBtn').click()""")
        self.until("document.querySelector('#recLabel').textContent.startsWith('Parar')")
        self.until("document.querySelector('#transcript').textContent.includes('Friday')")
        self.js("document.querySelector('#recBtn').click()")
        self.until("document.querySelector('#statusText').textContent === 'Listo'")
        self.assertIn("Friday", self.js("document.querySelector('#transcript').textContent"))
        self.assertTrue(self.js("document.querySelector('#batch').hidden"))
