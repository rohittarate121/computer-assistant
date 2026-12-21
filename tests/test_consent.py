import json
import os

import pytest
from pydantic import ValidationError

from computer_assistant.security.consent import ConsentError, ConsentStore, Grant, Scope

CLOUD = {"provider": "google", "model": "gemini-flash"}


@pytest.fixture
def path(tmp_path):
    return tmp_path / "consent.json"


@pytest.fixture
def store(path):
    return ConsentStore(path)


def test_no_file_means_no_consent(store):
    assert store.allows(Scope.COMPUTER_DATA) is False
    assert store.allows(Scope.CLOUD_AI, **CLOUD) is False


def test_the_two_scopes_are_separate(store):
    store.grant(Scope.COMPUTER_DATA)
    assert store.allows(Scope.COMPUTER_DATA) is True
    assert store.allows(Scope.CLOUD_AI, **CLOUD) is False
    store.grant(Scope.CLOUD_AI, **CLOUD)
    store.revoke(Scope.COMPUTER_DATA)
    assert store.allows(Scope.COMPUTER_DATA) is False
    assert store.allows(Scope.CLOUD_AI, **CLOUD) is True


def test_cloud_consent_is_for_one_provider_and_model(store):
    store.grant(Scope.CLOUD_AI, **CLOUD)
    assert store.allows(Scope.CLOUD_AI, provider="google", model="other-model") is False
    assert store.allows(Scope.CLOUD_AI, provider="other", model="gemini-flash") is False
    assert store.allows(Scope.CLOUD_AI) is False


def test_revoking_takes_effect_at_once_and_for_other_readers(store, path):
    store.grant(Scope.COMPUTER_DATA)
    other = ConsentStore(path)
    assert other.allows(Scope.COMPUTER_DATA) is True
    store.revoke(Scope.COMPUTER_DATA)
    assert store.allows(Scope.COMPUTER_DATA) is False
    assert other.allows(Scope.COMPUTER_DATA) is False


def test_revoke_all_removes_everything(store):
    store.grant(Scope.COMPUTER_DATA)
    store.grant(Scope.CLOUD_AI, **CLOUD)
    store.revoke_all()
    assert store.allows(Scope.COMPUTER_DATA) is False
    assert store.allows(Scope.CLOUD_AI, **CLOUD) is False


def test_consent_for_an_old_policy_version_is_not_valid(path):
    ConsentStore(path, policy_version=1).grant(Scope.COMPUTER_DATA)
    newer = ConsentStore(path, policy_version=2)
    assert newer.allows(Scope.COMPUTER_DATA) is False
    newer.grant(Scope.COMPUTER_DATA)
    assert newer.allows(Scope.COMPUTER_DATA) is True


BAD_SCOPE = (
    '{"version": 1, "grants": [{"scope": "root_access", "policy_version": 1, '
    '"granted_at": "2026-01-01T00:00:00Z"}]}'
)


@pytest.mark.parametrize(
    "content",
    [
        "not json at all",
        "[]",
        '{"version": 2, "grants": []}',
        '{"version": 1, "grants": [], "extra": true}',
        '{"version": 1, "grants": [{"scope": "computer_data"}]}',
        BAD_SCOPE,
        "x" * 70_000,
    ],
)
def test_an_unreadable_or_invalid_file_means_no_consent(path, content):
    path.write_text(content, encoding="utf-8")
    assert ConsentStore(path).allows(Scope.COMPUTER_DATA) is False


def test_a_folder_in_place_of_the_file_means_no_consent(path):
    path.mkdir()
    assert ConsentStore(path).allows(Scope.COMPUTER_DATA) is False


def test_granting_replaces_an_unreadable_file(path, store):
    path.write_text("garbage", encoding="utf-8")
    store.grant(Scope.COMPUTER_DATA)
    assert store.allows(Scope.COMPUTER_DATA) is True


def test_a_failed_save_still_blocks_after_revoking(store, monkeypatch):
    store.grant(Scope.COMPUTER_DATA)

    def broken(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", broken)
    with pytest.raises(ConsentError):
        store.revoke(Scope.COMPUTER_DATA)
    assert store.allows(Scope.COMPUTER_DATA) is False


def test_a_cloud_grant_needs_provider_and_model():
    with pytest.raises(ValidationError):
        Grant(scope=Scope.CLOUD_AI, policy_version=1, granted_at="2026-01-01T00:00:00Z")


def test_a_computer_grant_must_not_name_a_provider():
    with pytest.raises(ValidationError):
        Grant(
            scope=Scope.COMPUTER_DATA,
            policy_version=1,
            granted_at="2026-01-01T00:00:00Z",
            provider="google",
        )


@pytest.mark.parametrize(
    "name", ["", "has space", "semi;colon", "x" * 101, "new\nline", "abc\n"]
)
def test_odd_provider_names_are_rejected(store, name):
    with pytest.raises(ValidationError):
        store.grant(Scope.CLOUD_AI, provider=name, model="m")


def test_the_file_holds_only_the_grants(store, path):
    store.grant(Scope.COMPUTER_DATA)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) == {"version", "grants"}
    assert set(data["grants"][0]) == {
        "scope",
        "policy_version",
        "granted_at",
        "provider",
        "model",
    }


@pytest.mark.skipif(
    os.name != "posix", reason="file permissions work differently on Windows"
)
def test_the_file_is_private_to_the_user(store, path):
    store.grant(Scope.COMPUTER_DATA)
    assert path.stat().st_mode & 0o777 == 0o600
