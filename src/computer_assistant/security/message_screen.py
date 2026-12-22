"""Screens a user's message for obvious secrets before it may go to a cloud AI.

This is a safety net, not a guarantee: it catches common formats, not every secret.
It never repeats the text it matched, and it fails closed.
"""

import logging
import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum

log = logging.getLogger(__name__)

MAX_CHARS = 4_000


class Finding(StrEnum):
    PRIVATE_KEY = "private_key"
    API_KEY = "api_key"
    PASSWORD = "password"
    CREDENTIAL_URL = "credential_url"
    CARD_NUMBER = "card_number"
    LONG_CODE = "long_code"
    TOO_LONG = "too_long"
    CHECK_FAILED = "check_failed"


_LABELS = {
    Finding.PRIVATE_KEY: "a private key",
    Finding.API_KEY: "an API key or access token",
    Finding.PASSWORD: "a password or secret",
    Finding.CREDENTIAL_URL: "a link with a username and password in it",
    Finding.CARD_NUMBER: "a payment card number",
    Finding.LONG_CODE: "a long random-looking code",
}

_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
_API_KEY = re.compile(
    r"\bsk-[A-Za-z0-9_-]{20,}"
    r"|\bAIza[0-9A-Za-z_-]{35}\b"
    r"|\bgh[pousr]_[A-Za-z0-9]{36,}"
    r"|\bgithub_pat_[A-Za-z0-9_]{22,}"
    r"|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
    r"|\bxox[abprs]-[A-Za-z0-9-]{10,}"
    r"|\b[sr]k_live_[A-Za-z0-9]{16,}"
    r"|\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
    r"|\bBearer\s+[A-Za-z0-9._~+/=-]{16,}"
)
_PASSWORD = re.compile(
    r"(?i)\b(?:password|passcode|passwd|pwd|secret|api[ _-]?key|token|pin)\b\s*(?:is|=|:)\s*\S+"
)
_CREDENTIAL_URL = re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@")
_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
_LONG_CODE = re.compile(r"\b[A-Za-z0-9_-]{32,}\b")


@dataclass(frozen=True)
class ScreenResult:
    allowed: bool
    findings: tuple[Finding, ...] = ()

    def user_message(self) -> str:
        """Fixed wording for the user. It never repeats what was found."""
        if self.allowed:
            return ""
        if Finding.CHECK_FAILED in self.findings:
            return "I could not check your message safely, so I did not send it."
        if Finding.TOO_LONG in self.findings:
            return "Your message is too long to send to a cloud AI. Please shorten it."
        labels = ", ".join(_LABELS[f] for f in self.findings)
        return (
            f"Your message looks like it contains {labels}. "
            "I did not send it. Please remove it and try again."
        )


def _blocked(*findings: Finding) -> ScreenResult:
    return ScreenResult(allowed=False, findings=findings)


def _normalize(text: str) -> str:
    """Fold look-alike characters and drop invisible ones, so tricks don't hide a secret."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def _luhn_ok(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        number = int(char)
        if index % 2 == 1:
            number = number * 2 - 9 if number > 4 else number * 2
        total += number
    return total % 10 == 0


def _has_card_number(text: str) -> bool:
    for match in _CARD.finditer(text):
        digits = re.sub(r"\D", "", match.group())
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            return True
    return False


def _has_long_code(text: str) -> bool:
    return any(
        any(c.isalpha() for c in m.group()) and any(c.isdigit() for c in m.group())
        for m in _LONG_CODE.finditer(text)
    )


def _find(text: str) -> tuple[Finding, ...]:
    checks = (
        (Finding.PRIVATE_KEY, bool(_PRIVATE_KEY.search(text))),
        (Finding.API_KEY, bool(_API_KEY.search(text))),
        (Finding.PASSWORD, bool(_PASSWORD.search(text))),
        (Finding.CREDENTIAL_URL, bool(_CREDENTIAL_URL.search(text))),
        (Finding.CARD_NUMBER, _has_card_number(text)),
        (Finding.LONG_CODE, _has_long_code(text)),
    )
    return tuple(finding for finding, hit in checks if hit)


def screen_message(text: object) -> ScreenResult:
    """Check a message before it goes to a cloud AI. Never raises: doubt means block."""
    try:
        if not isinstance(text, str):
            return _blocked(Finding.CHECK_FAILED)
        if len(text) > MAX_CHARS:
            return _blocked(Finding.TOO_LONG)
        found = _find(_normalize(text))
        return _blocked(*found) if found else ScreenResult(allowed=True)
    except Exception:
        log.exception("the message screen failed; blocking the message")
        return _blocked(Finding.CHECK_FAILED)
