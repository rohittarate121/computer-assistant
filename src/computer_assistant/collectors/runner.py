"""A safe way to run one fixed command: no shell, a time limit and a size limit.

Callers pass a fixed list of strings. Nothing from the AI or the user may ever be
placed inside that list.
"""

import subprocess
import threading
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass
from typing import IO

import psutil

from computer_assistant.tools.registry import (
    ToolFailure,
    ToolPermissionDenied,
    ToolTimeout,
    ToolUnavailable,
)

_JOIN_SECONDS = 2.0


@dataclass(frozen=True)
class CommandOutput:
    stdout: str
    stderr: str
    returncode: int
    truncated: bool


def _kill_tree(proc: subprocess.Popen[bytes]) -> None:
    """Stop the command and everything it started, so no pipe is left open."""
    children = []
    with suppress(psutil.Error):
        children = psutil.Process(proc.pid).children(recursive=True)
    for child in children:
        with suppress(psutil.Error):
            child.kill()
    proc.kill()


def _drain(
    stream: IO[bytes],
    buffer: bytearray,
    limit: int,
    proc: subprocess.Popen[bytes],
    overflow: threading.Event,
) -> None:
    """Copy output into a buffer, but never keep more than the limit."""
    try:
        while chunk := stream.read1(8192):
            room = limit - len(buffer)
            buffer += chunk[:room]
            if len(chunk) > room:
                overflow.set()
                _kill_tree(proc)
                return
    except (OSError, ValueError):
        return  # the pipe was closed under us, so there is nothing more to read


def run_command(
    argv: Sequence[str],
    *,
    timeout_s: float = 10.0,
    max_output_bytes: int = 65_536,
    max_error_bytes: int = 4_096,
) -> CommandOutput:
    """Run one fixed command and return what it printed. Never uses a shell."""
    if isinstance(argv, str):
        raise TypeError("argv must be a list of strings, not one string")
    if not argv or not argv[0] or not all(isinstance(part, str) for part in argv):
        raise ValueError("argv must be a non-empty list of strings")
    try:
        proc = subprocess.Popen(
            list(argv),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
        )
    except FileNotFoundError as exc:
        raise ToolUnavailable("the command is not installed") from exc
    except PermissionError as exc:
        raise ToolPermissionDenied("permission was denied to run the command") from exc
    except OSError as exc:
        raise ToolFailure("the command could not be started") from exc

    out, err = bytearray(), bytearray()
    overflow = threading.Event()
    readers = [
        threading.Thread(
            target=_drain,
            args=(proc.stdout, out, max_output_bytes, proc, overflow),
            daemon=True,
        ),
        threading.Thread(
            target=_drain,
            args=(proc.stderr, err, max_error_bytes, proc, overflow),
            daemon=True,
        ),
    ]
    timed_out = False
    with proc:
        for reader in readers:
            reader.start()
        try:
            proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_tree(proc)
        for reader in readers:
            reader.join(timeout=_JOIN_SECONDS)
    if timed_out:
        raise ToolTimeout("the command took too long")
    return CommandOutput(
        stdout=bytes(out).decode("utf-8", errors="replace"),
        stderr=bytes(err).decode("utf-8", errors="replace"),
        returncode=proc.returncode,
        truncated=overflow.is_set(),
    )
