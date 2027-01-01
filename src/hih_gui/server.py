"""Small HTTP server: static files and a JSON API. Standard library only."""

from __future__ import annotations

import json
import re
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from hih_core.docs import page
from hih_core.store import RuleError, StoreError

from . import __version__, auth
from .service import Service, ServiceError

STATIC = Path(__file__).resolve().parent / "static"
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".woff2": "font/woff2",
    ".webp": "image/webp",
    ".png": "image/png",
    ".txt": "text/plain; charset=utf-8",
}
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
MAX_BODY = 2 * 1024 * 1024
ITEM = re.compile(r"^/api/(hih|adr)/(\d{1,4})/([A-Za-z0-9-]{1,40})$")

DOCS = re.compile(r"^/docs/(\d{1,4})$")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], service: Service, public_url: str | None = None):
        super().__init__(address, Handler)
        self.service = service
        self.sessions = auth.Sessions()
        self.login_lock = threading.Lock()
        # names under which a browser may reach the interface (DNS rebinding)
        self.hosts = {"localhost", "127.0.0.1", address[0]}
        self.public_url = public_url
        if public_url:
            self.hosts.add(urlsplit(public_url).hostname)

    @property
    def cookie(self) -> str:
        return f"hih_gui_{self.server_address[1]}"  # cookies are shared between ports


class Handler(BaseHTTPRequestHandler):
    server: Server
    server_version = f"hih-gui/{__version__}"
    sys_version = ""
    timeout = 30

    def log_message(self, format: str, *args) -> None:
        pass

    # -- plumbing -----------------------------------------------------------------

    def _send(self, status: int, body: bytes, content_type: str, headers: dict | None = None) -> None:
        self.send_response(status)
        base = {
            "Content-Type": content_type,
            "Content-Length": str(len(body)),
            "Content-Security-Policy": CSP,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
        }
        for k, v in {**base, **(headers or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data, status: int = 200, headers: dict | None = None) -> None:
        body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8", headers)

    def _sid(self) -> str | None:
        try:
            morsel = SimpleCookie(self.headers.get("Cookie", "")).get(self.server.cookie)
        except CookieError:
            return None
        return morsel.value if morsel else None

    def _guarded(self, fn) -> None:
        host = self.headers.get("Host", "")
        if (urlsplit(f"//{host}").hostname or "") not in self.server.hosts:
            self._json({"error": "Unknown host name in the address"}, 403)
            return
        origin = self.headers.get("Origin")
        own = origin == self.server.public_url or urlsplit(origin or "").netloc == host
        if self.command == "POST" and origin and not own:
            self._json({"error": "Request from a foreign page"}, 403)
            return
        try:
            fn()
        except ServiceError as e:
            self._json({"error": str(e)}, e.status)
        except (StoreError, RuleError) as e:
            self._json({"error": str(e)}, 400)
        except (yaml.YAMLError, OSError) as e:
            self._json({"error": f"File cannot be read: {e}"}, 500)

    # -- routes -------------------------------------------------------------------

    def do_GET(self) -> None:
        self._guarded(self._get)

    do_HEAD = do_GET

    def do_POST(self) -> None:
        self._guarded(self._post)

    def _get(self) -> None:
        path = urlsplit(self.path).path
        if m := DOCS.match(path):
            self._docs(int(m[1]))
            return
        if not path.startswith("/api/"):
            self._static(path)
            return
        signed_in = self.server.sessions.valid(self._sid())
        if path == "/api/session":
            self._json({"signed_in": signed_in, "has_password": auth.has_password(), "version": __version__})
            return
        if not signed_in:
            raise ServiceError("Please sign in", 401)
        if path == "/api/state":
            self._json(self.server.service.state())
        elif m := ITEM.match(path):
            load = self.server.service.hih if m[1] == "hih" else self.server.service.adr
            self._json(load(int(m[2]), m[3]))
        else:
            raise ServiceError("Not found", 404)

    def _docs(self, index: int) -> None:
        """The specification of a project, built from its current files."""
        if not self.server.sessions.valid(self._sid()):
            self._send(303, b"", TYPES[".html"], {"Location": "/"})
            return
        body = self.server.service.docs(index).encode("utf-8")
        # the page brings its own style and script; this policy allows exactly those two
        self._send(200, body, TYPES[".html"], {"Content-Security-Policy": f"{page.CSP}; frame-ancestors 'none'"})

    def _static(self, path: str) -> None:
        file = (STATIC / (path.lstrip("/") or "index.html")).resolve()
        if not file.is_relative_to(STATIC) or not file.is_file():
            raise ServiceError("Not found", 404)
        self._send(200, file.read_bytes(), TYPES.get(file.suffix, "application/octet-stream"))

    def _body(self) -> dict:
        # a JSON content type forces a CORS preflight, so foreign pages cannot post
        if self.headers.get("Content-Type", "").partition(";")[0].strip() != "application/json":
            raise ServiceError("JSON expected", 415)
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            self.close_connection = True
            raise ServiceError("Input too large", 413)
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise ServiceError("Not a valid JSON object")
        return data

    def _post(self) -> None:
        path = urlsplit(self.path).path
        data = self._body()
        if path == "/api/login":
            self._login(data)
            return
        if not self.server.sessions.valid(self._sid()):
            raise ServiceError("Please sign in", 401)
        if path == "/api/logout":
            self.server.sessions.drop(self._sid())
            self._json({"ok": True})
        elif path.startswith("/api/do/"):
            self._json(self.server.service.act(path.removeprefix("/api/do/"), data))
        else:
            raise ServiceError("Not found", 404)

    def _login(self, data: dict) -> None:
        with self.server.login_lock:  # one attempt at a time, each failure costs a second
            if auth.has_password():
                ok, error = auth.check_password(str(data.get("password") or "")), "The password is wrong."
            else:
                ok, error = (
                    self.server.sessions.check_token(str(data.get("token") or "")),
                    "This link is no longer valid.",
                )
            if not ok:
                time.sleep(1)
                raise ServiceError(error, 403)
        cookie = f"{self.server.cookie}={self.server.sessions.new()}; HttpOnly; SameSite=Strict; Path=/"
        if (self.server.public_url or "").startswith("https:"):
            cookie += "; Secure"
        self._json({"ok": True}, headers={"Set-Cookie": cookie})
