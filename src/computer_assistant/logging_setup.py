"""Logging that is safe by default: scrubbed, and no tracebacks unless debugging."""

import logging
import sys
from typing import TextIO

from computer_assistant.security.scrub import scrub

_MARK = "_computer_assistant_safe_handler"
_WITHHELD = "[log entry withheld: it could not be cleaned safely]"


class SafeFormatter(logging.Formatter):
    def __init__(self, *, debug: bool = False) -> None:
        super().__init__("%(levelname)s %(name)s: %(message)s")
        self._debug = debug

    def formatException(self, ei):  # the method name comes from the logging module
        if self._debug:
            return super().formatException(ei)
        return ei[0].__name__ if ei[0] else "error"

    def format(self, record: logging.LogRecord) -> str:
        cached = record.exc_text
        record.exc_text = None  # never reuse a traceback that another handler cached
        try:
            return scrub(super().format(record))
        except Exception:  # noqa: BLE001 - fail closed: any failure withholds the entry
            return _WITHHELD
        finally:
            record.exc_text = cached


def configure_logging(*, debug: bool = False, stream: TextIO | None = None) -> None:
    """Send all logs, ours and other libraries', through the safe formatter."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _MARK, False):
            root.removeHandler(handler)
    handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    handler.setFormatter(SafeFormatter(debug=debug))
    setattr(handler, _MARK, True)
    root.addHandler(handler)
    root.setLevel(logging.WARNING)
    logging.getLogger("computer_assistant").setLevel(
        logging.DEBUG if debug else logging.WARNING
    )
