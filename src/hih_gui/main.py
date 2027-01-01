"""Command line `hih-gui`, also reached as `hih gui`."""

from __future__ import annotations

import argparse
import getpass
import os
import subprocess
import sys
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

from hih_core.store import find_root

from . import __version__, auth
from .server import Server
from .service import Service

PORT = 8790
LOOPBACK = ("127.0.0.1", "localhost")


def user_name(root: Path) -> str:
    """Name written into HIHs as the deciding human: Git user, else the login name."""
    try:
        proc = subprocess.run(["git", "-C", str(root), "config", "user.name"], capture_output=True, text=True)
        name = proc.stdout.strip()
    except OSError:
        name = ""
    return name or getpass.getuser()


def _fail(message: str) -> int:
    print(f"hih gui: {message}", file=sys.stderr)
    return 3


def _ask_password() -> int:
    if not sys.stdin.isatty():
        return _fail("--set-password needs a terminal")
    first = getpass.getpass("New password (empty: none, the link is enough): ")
    if first != getpass.getpass("Repeat: "):
        return _fail("The entries differ.")
    auth.set_password(first)
    print("Password saved." if first else "No password needed any more, the link is enough.")
    print("If hih gui is already running, restart it.")
    return 0


def _origin(url: str) -> str:
    """The address as browsers send it in Origin: no path, lower case, no default port."""
    parts = urlsplit(url)
    port = parts.port  # ValueError if it is not a number
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None:
        raise ValueError
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise ValueError
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    default = {"http": 80, "https": 443}[parts.scheme]
    return f"{parts.scheme}://{host}" + (f":{port}" if port and port != default else "")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="hih gui", description="Browser interface for HIHs and ADRs.")
    p.add_argument("projects", nargs="*", type=Path, help="project directories (default: the current one)")
    p.add_argument("--port", type=int, help=f"default {PORT}, or the next free one")
    p.add_argument("--host", default=LOOPBACK[0], help="address, default 127.0.0.1 (this machine only)")
    p.add_argument("--public-url", help="address behind a reverse proxy, such as https://hih.example.com")
    p.add_argument("--user", help="name written into approvals (default: Git user)")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser")
    p.add_argument("--set-password", action="store_true", help="set, change or (empty) remove the password, then exit")
    p.add_argument("--version", action="version", version=f"hih-gui {__version__}")
    args = p.parse_args(argv)
    if args.set_password:
        return _ask_password()

    roots: list[Path] = []
    for path in args.projects or [Path.cwd()]:
        root = find_root(path) if path.is_dir() else None
        if root is None:
            return _fail(f"{path} is not a HIH project (directory .hih/ is missing)")
        if root not in roots:
            roots.append(root)
    public = None
    if args.public_url is not None:
        try:
            public = _origin(args.public_url)
        except ValueError:
            return _fail("--public-url needs an address without a path, such as https://hih.example.com")

    service = Service(roots, args.user or user_name(roots[0]))
    server = None
    for port in [args.port] if args.port is not None else range(PORT, PORT + 20):
        try:
            server = Server((args.host, port), service, public)
            break
        except OSError as e:
            error = e
    if server is None:
        return _fail(f"Port not available: {error}")

    port = server.server_address[1]
    # after "#" the token is never sent to a server or written to a proxy log
    path = "/" if auth.has_password() else f"/#token={server.sessions.token}"
    url = (public or f"http://{args.host}:{port}") + path
    print(f"HIH interface: {url}")
    print("Projects: " + ", ".join(str(r) for r in roots))
    remote = os.environ.get("SSH_CONNECTION", "").split()
    if public:
        pass  # served by a proxy, usually for another machine
    elif len(remote) == 4 and args.host in LOOPBACK:
        print(f"From your own machine: ssh -L {port}:127.0.0.1:{port} {getpass.getuser()}@{remote[2]}")
        print(f"  then open http://localhost:{port}{path}")
    elif not args.no_browser:
        webbrowser.open(url)
    if auth.has_password():
        print("Sign in with your password.")
    else:
        print("The link signs you in and is valid until you stop hih gui. It is only for the human who decides.")
    print("Stop with Ctrl+C", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
