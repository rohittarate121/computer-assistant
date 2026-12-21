from computer_assistant.models import Status
from computer_assistant.security.consent import ConsentStore, Scope
from computer_assistant.security.policy import DEFAULT_ALLOWED_TOOLS, Policy
from computer_assistant.tools.executor import ToolExecutor


class NeverConsent:
    def allows(self, scope, *, provider=None, model=None):
        return False


class BrokenConsent:
    def allows(self, scope, *, provider=None, model=None):
        raise RuntimeError("boom")


class TruthyConsent:
    def allows(self, scope, *, provider=None, model=None):
        return "yes"


def make(registry, consent):
    return ToolExecutor(registry, Policy(DEFAULT_ALLOWED_TOOLS), consent)


def test_without_consent_nothing_runs(registry, calls):
    result = make(registry, NeverConsent()).execute("get_cpu_info")
    assert result.status is Status.BLOCKED
    assert result.source == "consent"
    assert calls == []


def test_a_crashing_consent_check_blocks(registry, calls):
    assert (
        make(registry, BrokenConsent()).execute("get_cpu_info").status is Status.BLOCKED
    )
    assert calls == []


def test_a_merely_truthy_answer_does_not_count(registry, calls):
    assert (
        make(registry, TruthyConsent()).execute("get_cpu_info").status is Status.BLOCKED
    )
    assert calls == []


def test_revoking_blocks_the_next_call_at_once(registry, calls, tmp_path):
    store = ConsentStore(tmp_path / "consent.json")
    store.grant(Scope.COMPUTER_DATA)
    executor = make(registry, store)
    assert executor.execute("get_cpu_info").status is Status.OK
    store.revoke(Scope.COMPUTER_DATA)
    assert executor.execute("get_cpu_info").status is Status.BLOCKED
    assert calls == ["get_cpu_info"]


def test_cloud_consent_alone_does_not_allow_tools(registry, calls, tmp_path):
    store = ConsentStore(tmp_path / "consent.json")
    store.grant(Scope.CLOUD_AI, provider="google", model="gemini-flash")
    assert make(registry, store).execute("get_cpu_info").status is Status.BLOCKED
    assert calls == []
