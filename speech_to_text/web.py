"""Interfaz local de transcripción. Solo sirve archivos de lectura autorizados."""

import argparse
import hashlib
import json
import shutil
import sys
import webbrowser
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .tinyasr import CACHE, LANGUAGES, MANIFEST, prepare_assets

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
HOST = "127.0.0.1"
PORT = 8791
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/LICENSE": ("LICENSE", "text/plain; charset=utf-8"),
    "/NOTICE.md": ("NOTICE.md", "text/plain; charset=utf-8"),
    **{f"/{name}.js": (f"{name}.js", "text/javascript; charset=utf-8")
       for name in ("app", "models", "mic", "worker")},
}


class WebHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def headers_for(self, kind: str, size: int, *, gzip: bool = False):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(size))
        if gzip:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; "
                         "img-src 'self' data:; media-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'")
        self.end_headers()

    def do_GET(self):
        if self.headers.get("Host") != f"{HOST}:{self.server.server_port}":
            self.send_error(403)
            return
        if (self.headers.get("Sec-Fetch-Site", "none") not in {"none", "same-origin"}
                and not (self.path == "/" and self.headers.get("Sec-Fetch-Mode") == "navigate")):
            self.send_error(403)
            return
        try:
            self.serve(urlsplit(self.path).path)
        except (ConnectionError, TimeoutError):
            pass
        except (FileNotFoundError, PermissionError):
            self.send_error(404)

    def serve(self, route: str):
        if route == "/config.js":
            config = {"languages": LANGUAGES}
            data = ("const LOCAL = " + json.dumps(config) + ";").encode()
            self.headers_for("text/javascript; charset=utf-8", len(data))
            self.wfile.write(data)
            return

        model = None
        if route in STATIC:
            name, kind = STATIC[route]
            path = WEB / name
        elif route.startswith("/models/") and route[8:] in MANIFEST["files"]:
            model = route[8:]
            path = CACHE / model
            kind = "application/wasm" if model.endswith(".wasm") else "application/octet-stream"
        else:
            self.send_error(404)
            return
        if path.is_symlink() or not path.is_file():
            self.send_error(404)
            return

        with path.open("rb") as stream:
            if model:
                sha = hashlib.sha256()
                while chunk := stream.read(1024 * 1024):
                    sha.update(chunk)
                if sha.hexdigest() != MANIFEST["files"][model]["sha256"]:
                    self.send_error(500, "Modelo local danado")
                    return
                stream.seek(0)
            self.headers_for(kind, path.stat().st_size, gzip=bool(model and model.endswith(".gz")))
            shutil.copyfileobj(stream, self.wfile)


class LocalServer(ThreadingHTTPServer):
    allow_reuse_address = sys.platform != "win32"


def create_server(port: int = PORT) -> LocalServer:
    return LocalServer((HOST, port), WebHandler)


def already_running(port: int) -> bool:
    connection = HTTPConnection(HOST, port, timeout=2)
    try:
        connection.request("GET", "/")
        with connection.getresponse() as response:
            marker = '<meta name="application-name" content="Transcripción de audio">'.encode("utf-8")
            return response.status == 200 and marker in response.read(1024)
    except (OSError, HTTPException):
        return False
    finally:
        connection.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Transcripción local de audio en el navegador")
    parser.add_argument("--no-browser", action="store_true", help="Solo iniciar el servidor local")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("El puerto debe estar entre 1 y 65535.")
    url = f"http://{HOST}:{args.port}/"
    try:
        server = create_server(args.port)
    except OSError:
        if already_running(args.port):
            print(f"La interfaz ya está disponible en {url}")
            if not args.no_browser:
                webbrowser.open(url)
            return 0
        print("El puerto está ocupado. Prueba con web.bat --port 8792.")
        return 1

    with server:
        prepare_assets(CACHE)
        print(f"Interfaz de transcripción disponible en {url} · Ctrl+C para cerrar", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
