"""Where the assistant keeps its small private files (consent, audit log)."""

import os
from pathlib import Path


def app_dir() -> Path:
    """The per-user folder for our files. COMPUTER_ASSISTANT_HOME overrides it."""
    override = os.environ.get("COMPUTER_ASSISTANT_HOME")
    if override:
        return Path(override)
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "computer-assistant"


def ensure_app_dir() -> Path:
    """Create the folder if needed. On Linux it is made private to the user."""
    path = app_dir()
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        os.chmod(path, 0o700)
    return path
