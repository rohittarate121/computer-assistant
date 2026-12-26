"""Where Windows PowerShell lives. Shared by the collectors that query Windows."""

import os
from pathlib import PureWindowsPath


def powershell_path() -> str:
    """The full path, so a powershell.exe in the current folder is never run."""
    root = PureWindowsPath(os.environ.get("SystemRoot") or r"C:\Windows")
    return str(root / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")
