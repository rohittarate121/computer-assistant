import hashlib
import json

from computer_assistant.security.consent import POLICY_VERSION
from computer_assistant.security.field_rules import SAFE_FIELDS

# If this test fails, you changed what the AI is allowed to see. Then:
#   1. Raise POLICY_VERSION in security/consent.py, so users are asked again.
#   2. Update the two values below.
EXPECTED_POLICY_VERSION = 4
EXPECTED_FIELDS_FINGERPRINT = "fdb3211d0cfdf6c1"


def fingerprint(rules) -> str:
    text = json.dumps(rules, sort_keys=True, default=dict)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def test_the_policy_version_follows_the_gate_2_rules():
    assert (POLICY_VERSION, fingerprint(SAFE_FIELDS)) == (
        EXPECTED_POLICY_VERSION,
        EXPECTED_FIELDS_FINGERPRINT,
    ), "The Gate 2 rules changed. Raise POLICY_VERSION and update this test."


def test_the_fingerprint_changes_when_the_rules_change():
    changed = {"get_os_info": {"system": True, "serial": True}}
    assert fingerprint(changed) != EXPECTED_FIELDS_FINGERPRINT
