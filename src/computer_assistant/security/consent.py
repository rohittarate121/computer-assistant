"""Consent: what the user has agreed to. Missing, old or unreadable means "no"."""

import logging
import os
from contextlib import suppress
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal, Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from computer_assistant.paths import app_dir

log = logging.getLogger(__name__)

# Bump this whenever what we collect or send changes. Old consent then stops
# working, and the user is asked again.
POLICY_VERSION = 2

_MAX_FILE_BYTES = 65_536
_NAME = r"^[A-Za-z0-9._:/-]{1,100}$"

Key = tuple[str, str | None, str | None]


class Scope(StrEnum):
    COMPUTER_DATA = "computer_data"  # read facts about this computer with local tools
    CLOUD_AI = "cloud_ai"  # send messages and approved facts to one provider and model


class ConsentError(Exception):
    """The consent file could not be saved."""


class ConsentChecker(Protocol):
    def allows(
        self, scope: Scope, *, provider: str | None = None, model: str | None = None
    ) -> bool: ...


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    scope: Scope
    policy_version: int = Field(ge=1)
    granted_at: datetime
    provider: str | None = Field(default=None, pattern=_NAME)
    model: str | None = Field(default=None, pattern=_NAME)

    @model_validator(mode="after")
    def _check_scope(self) -> Self:
        if self.scope is Scope.CLOUD_AI:
            if self.provider is None or self.model is None:
                raise ValueError("cloud consent must name the provider and the model")
        elif self.provider is not None or self.model is not None:
            raise ValueError("only cloud consent names a provider and a model")
        return self

    def key(self) -> Key:
        return (self.scope, self.provider, self.model)


class _ConsentFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    grants: list[Grant] = Field(default_factory=list, max_length=50)


def default_consent_path() -> Path:
    return app_dir() / "consent.json"


class ConsentStore:
    """Consent kept in a small file. It is read on every check and never cached,
    so a revocation takes effect immediately."""

    def __init__(self, path: Path, policy_version: int = POLICY_VERSION) -> None:
        self._path = path
        self._policy_version = policy_version
        self._revoked: set[Key] = set()

    def allows(
        self, scope: Scope, *, provider: str | None = None, model: str | None = None
    ) -> bool:
        """True only for a valid, current grant. Never raises: any problem means no."""
        try:
            key = (scope, provider, model)
            if key in self._revoked:
                return False
            return any(
                grant.key() == key and grant.policy_version == self._policy_version
                for grant in self._load()
            )
        except Exception:
            log.exception("consent could not be checked; treating it as not given")
            return False

    def grant(
        self, scope: Scope, *, provider: str | None = None, model: str | None = None
    ) -> None:
        new = Grant(
            scope=scope,
            policy_version=self._policy_version,
            granted_at=datetime.now(UTC),
            provider=provider,
            model=model,
        )
        kept = [g for g in self._grants_for_update() if g.key() != new.key()]
        self._write([*kept, new])
        self._revoked.discard(new.key())

    def revoke(
        self, scope: Scope, *, provider: str | None = None, model: str | None = None
    ) -> None:
        self._revoke_keys({(scope, provider, model)})

    def revoke_all(self) -> None:
        self._revoke_keys({g.key() for g in self._grants_for_update()})

    def _revoke_keys(self, keys: set[Key]) -> None:
        self._revoked |= keys  # block at once, even if saving fails
        remaining = [g for g in self._grants_for_update() if g.key() not in keys]
        self._write(remaining)
        self._revoked -= keys  # saved, so the file is the truth again

    def _load(self) -> list[Grant]:
        if not self._path.exists():
            return []
        if self._path.stat().st_size > _MAX_FILE_BYTES:
            raise ValueError("the consent file is too large")
        return _ConsentFile.model_validate_json(self._path.read_bytes()).grants

    def _grants_for_update(self) -> list[Grant]:
        try:
            return self._load()
        except Exception:
            log.exception("the consent file was unreadable and will be replaced")
            return []

    def _write(self, grants: list[Grant]) -> None:
        text = _ConsentFile(grants=grants).model_dump_json(indent=2)
        temp = self._path.with_name(self._path.name + ".tmp")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp.write_text(text, encoding="utf-8")
            if os.name == "posix":
                os.chmod(temp, 0o600)
            os.replace(temp, self._path)
        except OSError as exc:
            with suppress(OSError):
                temp.unlink()
            raise ConsentError("the consent file could not be saved") from exc
