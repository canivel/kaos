"""Model-call failures: classification, healing waits and the health ledger."""

import asyncio

import pytest

from kaos.router import resilience
from kaos.router.gepa import GEPARouter, ModelConfig
from kaos.router.resilience import Failure, Health, ModelCallError, classify


class Flaky:
    """Fails with the given errors in order, then answers."""

    def __init__(self, *errors):
        self.errors = list(errors)
        self.calls = 0

    async def chat(self, **kw):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        from tests.test_v010_router_reliability import _ok_response
        return _ok_response("ok")


def _router(tmp_path, monkeypatch, *, budget=60.0, retries=1, backup=False):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path))
    models = {"m": ModelConfig(name="m", provider="local",
                               vllm_endpoint="http://localhost:1/v1", timeout=5.0)}
    if backup:
        models["b"] = ModelConfig(name="b", provider="local",
                                  vllm_endpoint="http://localhost:2/v1", timeout=5.0)
    r = GEPARouter(models=models, fallback_model="b" if backup else "m",
                   max_retries=retries, heal_budget=budget)
    r.retry_backoff = 0.0
    slept = []

    async def fake_sleep(s):
        slept.append(s)
    monkeypatch.setattr("kaos.router.gepa.asyncio.sleep", fake_sleep)
    return r, slept


@pytest.mark.parametrize("text,kind", [
    ("429 Too Many Requests", "rate_limit"),
    ("Claude AI usage limit reached|1765300000", "rate_limit"),
    ("API Error: 529 Overloaded", "overloaded"),
    ("connection refused", "network"),
    ("401 Unauthorized: invalid api key", "auth"),
    ("prompt is too long: 250000 tokens", "context"),
    ("boom", "unknown"),
    ("API Error: Sonnet 5.5's safeguards flagged this message "
     "(https://www.anthropic.com/legal/aup). Details: `[bio]`", "refused"),
    # A sign-in reminder on stderr is not an auth failure, and digits inside
    # a longer number are not a status code.
    ("claude --print failed (rc=1): Warning: this sign-in ends between "
     "2026-12-09 and 2026-12-12. Run claude auth login before then", "unknown"),
    ("request id 14290071 failed", "unknown"),
])
def test_classify(text, kind):
    assert classify(RuntimeError(text)).kind == kind


def test_retry_after_is_read():
    assert classify(RuntimeError("rate limit, retry after 30s")).retry_after == 30
    f = classify(RuntimeError("usage limit reached|1765300000"), now=1765299900)
    assert f.retry_after == 100


def test_rate_limit_heals_without_spending_a_retry(tmp_path, monkeypatch):
    r, slept = _router(tmp_path, monkeypatch, retries=1)
    c = Flaky(RuntimeError("429 Too Many Requests"), RuntimeError("529 overloaded"))
    r.clients["m"] = c
    seen = []
    r.on_retry = seen.append
    resp = asyncio.run(r._call_model(c, "m", [], [], {}))
    assert resp.content == "ok" and c.calls == 3
    assert len(slept) == 2 and [e["kind"] for e in seen] == ["rate_limit", "overloaded"]
    rec = Health().get("m")
    assert rec["kinds"]["rate_limit"]["count"] == 1
    assert rec["kinds"]["overloaded"]["learned_wait"] > 0
    assert rec["cooldown_until"] == 0


def test_learned_wait_is_the_next_first_wait(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path))
    h = Health()
    h.healed("m", "rate_limit", 20.0)
    wait = h.next_wait("m", Failure("rate_limit"), 0)
    assert 16 <= wait <= 24
    assert h.next_wait("x", Failure("rate_limit"), 0) < 3


def test_budget_exhausted_gives_a_typed_error(tmp_path, monkeypatch):
    r, slept = _router(tmp_path, monkeypatch, budget=5.0)
    c = Flaky(*[RuntimeError("429 Too Many Requests")] * 20)
    r.clients["m"] = c
    with pytest.raises(ModelCallError) as e:
        asyncio.run(r._call_model(c, "m", [], [], {}))
    assert e.value.kind == "rate_limit" and e.value.waited <= 5.0
    assert "usage or rate limit" in str(e.value)
    assert sum(slept) <= 5.0


def test_long_reset_is_not_waited_for(tmp_path, monkeypatch):
    r, slept = _router(tmp_path, monkeypatch, budget=60.0)
    c = Flaky(RuntimeError("usage limit reached, retry after 2 hours"))
    r.clients["m"] = c
    with pytest.raises(ModelCallError) as e:
        asyncio.run(r._call_model(c, "m", [], [], {}))
    assert slept == [] and c.calls == 1 and e.value.retry_after == 7200
    # Other sessions learn the model is cooling down.
    assert Health().cooldown("m") > 7000


def test_cooled_down_model_falls_back(tmp_path, monkeypatch):
    r, slept = _router(tmp_path, monkeypatch, budget=60.0, backup=True)
    Health().failed("m", Failure("rate_limit", 7200), wait=7200)
    m, b = Flaky(), Flaky()
    r.clients["m"], r.clients["b"] = m, b
    resp = asyncio.run(r._call_model(m, "m", [], [], {}))
    assert resp.content == "ok" and m.calls == 0 and b.calls == 1 and slept == []


def test_auth_and_context_are_not_retried(tmp_path, monkeypatch):
    for text, kind in (("401 Unauthorized", "auth"), ("prompt is too long", "context"),
                       ("safeguards flagged this message", "refused")):
        r, slept = _router(tmp_path, monkeypatch, retries=3)
        c = Flaky(*[RuntimeError(text)] * 5)
        r.clients["m"] = c
        with pytest.raises(ModelCallError) as e:
            asyncio.run(r._call_model(c, "m", [], [], {}))
        assert c.calls == 1 and slept == [] and e.value.kind == kind


def test_healing_off_writes_no_ledger(tmp_path, monkeypatch):
    r, _ = _router(tmp_path, monkeypatch, budget=0.0)
    c = Flaky(RuntimeError("429 Too Many Requests"))
    r.clients["m"] = c
    with pytest.raises(RuntimeError):
        asyncio.run(r._call_model(c, "m", [], [], {}))
    assert not (tmp_path / "model_health.json").exists()


def test_retry_note():
    assert resilience.retry_note({"kind": "rate_limit", "wait": 19.6}) == \
        "the model hit its usage limit · retrying in 20s"
