"""Best-effort removal of private details from text that is about to be logged.

This is a second line of defence. The first is never to log private data at all.
"""

import getpass
import platform
import re
from pathlib import Path

_USER = "<user>"
_HOST = "<host>"
_SECRET = "<redacted>"

_WIN_USER_DIR = re.compile(r"(?i)\b([A-Z]:[\\/]Users[\\/])[^\\/\s'\"]+")
_NIX_USER_DIR = re.compile(r"(/home/|/Users/)[^/\s'\"]+")
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}")
_KEY_VALUE = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key)(\s*[:=]\s*)[^\s,;]+"
)
_LONG_TOKEN = re.compile(r"\b[A-Za-z0-9_-]{32,}\b")


def _identity() -> tuple[str, str, str]:
    try:
        home = str(Path.home())
    except (RuntimeError, OSError):
        home = ""
    try:
        user = getpass.getuser()
    except (OSError, KeyError, ImportError):
        user = ""
    return home, user, platform.node()


def scrub(
    text: str,
    *,
    home: str | None = None,
    user: str | None = None,
    host: str | None = None,
) -> str:
    """Replace the user's folder, name, computer name and secret-looking strings."""
    own_home, own_user, own_host = _identity()
    home = own_home if home is None else home
    user = own_user if user is None else user
    host = own_host if host is None else host

    if len(home) > 3:
        text = text.replace(home, "~")
    text = _WIN_USER_DIR.sub(rf"\1{_USER}", text)
    text = _NIX_USER_DIR.sub(rf"\1{_USER}", text)
    for name, placeholder in ((user, _USER), (host, _HOST)):
        if len(name) >= 3:
            text = re.sub(rf"(?i)\b{re.escape(name)}\b", placeholder, text)
    text = _BEARER.sub(f"Bearer {_SECRET}", text)
    text = _KEY_VALUE.sub(rf"\1\2{_SECRET}", text)
    return _LONG_TOKEN.sub(_SECRET, text)
