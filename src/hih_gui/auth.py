"""Sign-in by the link printed at start, or by an optional password, plus sessions in memory.

Whoever starts the interface sees the link, an agent too. That agents do not use it is a rule, not a
technical barrier. A password, once set, replaces the link and adds that barrier.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path

SCRYPT = {"n": 2**14, "r": 8, "p": 1}


def password_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "hih" / "gui.json"


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, **SCRYPT)


def has_password() -> bool:
    return password_path().is_file()


def set_password(password: str) -> None:
    """An empty password removes it: the link alone is enough again."""
    if not password:
        password_path().unlink(missing_ok=True)
        return
    salt = secrets.token_bytes(16)
    path = password_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        json.dump({"salt": salt.hex(), "hash": _hash(password, salt).hex()}, f)
    tmp.replace(path)


def check_password(password: str) -> bool:
    try:
        data = json.loads(password_path().read_text(encoding="utf-8"))
        return hmac.compare_digest(_hash(password, bytes.fromhex(data["salt"])), bytes.fromhex(data["hash"]))
    except (OSError, ValueError, KeyError, TypeError):
        return False


class Sessions:
    def __init__(self) -> None:
        self.token = secrets.token_urlsafe(32)  # part of the link, valid until the server stops
        self._ids: set[str] = set()

    def new(self) -> str:
        sid = secrets.token_urlsafe(32)
        self._ids.add(sid)
        return sid

    def check_token(self, token: str) -> bool:
        return hmac.compare_digest(token.encode("utf-8"), self.token.encode("utf-8"))

    def valid(self, sid: str | None) -> bool:
        return sid is not None and sid in self._ids

    def drop(self, sid: str | None) -> None:
        self._ids.discard(sid or "")
