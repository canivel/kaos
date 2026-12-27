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


# ── an order of models: the next one takes over ──────────────────────


def _chain(tmp_path, monkeypatch, names=("a", "b", "c")):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path))
    models = {n: ModelConfig(name=n, provider="local",
                             vllm_endpoint="http://localhost:1/v1", timeout=5.0) for n in names}
    r = GEPARouter(models=models, max_retries=1, heal_budget=60.0)
    r.order = list(names)
    r.retry_backoff = 0.0
    slept = []

    async def fake_sleep(s):
        slept.append(s)
    monkeypatch.setattr("kaos.router.gepa.asyncio.sleep", fake_sleep)
    return r, slept


def _route(r, **config):
    return asyncio.run(r.route("agent", [{"role": "user", "content": "hi"}], [], config))


def test_order_uses_the_first_model_while_it_works(tmp_path, monkeypatch):
    r, slept = _chain(tmp_path, monkeypatch)
    for n in r.order:
        r.clients[n] = Flaky()
    assert _route(r).model == "a" and _route(r).model == "a"
    assert r.clients["b"].calls == 0 and slept == []


def test_a_limit_moves_to_the_next_model_without_waiting(tmp_path, monkeypatch):
    r, slept = _chain(tmp_path, monkeypatch)
    r.clients["a"] = Flaky(RuntimeError("usage limit reached, try again in 2 hours"))
    r.clients["b"], r.clients["c"] = Flaky(), Flaky()
    seen = []
    r.on_retry = seen.append
    assert _route(r).model == "b"
    assert slept == []                                  # no waiting out the limit
    assert seen[0]["kind"] == "switch" and seen[0]["to"] == "b"
    assert "continuing with b" in resilience.retry_note(seen[0])
    # The first model rests: the next call goes straight to the second.
    assert _route(r).model == "b" and r.clients["a"].calls == 1
    assert r.health.cooldown("a") > 3600


def test_the_first_model_is_used_again_when_its_limit_resets(tmp_path, monkeypatch):
    r, _ = _chain(tmp_path, monkeypatch)
    r.clients["a"] = Flaky(RuntimeError("429 rate limit, retry after 30s"))
    r.clients["b"], r.clients["c"] = Flaky(), Flaky()
    assert _route(r).model == "b"
    data = r.health._load()
    data["a"]["cooldown_until"] = 0                     # time passes
    r.health._save(data)
    assert _route(r).model == "a"


def test_a_blip_gets_one_short_retry_before_moving_on(tmp_path, monkeypatch):
    r, slept = _chain(tmp_path, monkeypatch)
    r.clients["a"] = Flaky(RuntimeError("529 overloaded"))
    r.clients["b"] = Flaky()
    assert _route(r).model == "a" and len(slept) == 1 and slept[0] < 10
    r.clients["a"] = Flaky(RuntimeError("529 overloaded"), RuntimeError("529 overloaded"))
    assert _route(r).model == "b"


def test_failures_walk_the_whole_order(tmp_path, monkeypatch):
    r, _ = _chain(tmp_path, monkeypatch)
    r.clients["a"] = Flaky(RuntimeError("401 unauthorized"))
    r.clients["b"] = Flaky(RuntimeError("usage limit reached"))
    r.clients["c"] = Flaky()
    seen = []
    r.on_retry = seen.append
    assert _route(r).model == "c"
    assert [(e["model"], e["to"], e["why"]) for e in seen] \
        == [("a", "b", "auth"), ("b", "c", "rate_limit")]
    assert "sign-in was refused · continuing with b" in resilience.retry_note(seen[0])
    # a refused sign-in or a wrong model id is not tried again on every step
    assert _route(r).model == "c" and r.clients["a"].calls == 1


def test_a_model_that_keeps_failing_is_rested_and_the_person_is_told(tmp_path, monkeypatch):
    r, _ = _chain(tmp_path, monkeypatch, names=("a", "b"))
    r.clients["a"] = Flaky(RuntimeError("boom"), RuntimeError("404 model not found"))
    r.clients["b"] = Flaky()
    seen = []
    r.on_retry = seen.append
    assert _route(r).model == "b" and seen[0]["why"] == "unknown"
    assert _route(r).model == "b" and r.clients["a"].calls == 1


def test_a_refusal_is_not_taken_to_another_model(tmp_path, monkeypatch):
    r, _ = _chain(tmp_path, monkeypatch, names=("a", "b"))
    r.clients["a"] = Flaky(RuntimeError("safeguards flagged this message"))
    r.clients["b"] = Flaky()
    with pytest.raises(ModelCallError) as e:
        _route(r)
    assert e.value.kind == "refused" and r.clients["b"].calls == 0


def test_every_model_resting_says_when_to_come_back(tmp_path, monkeypatch):
    r, _ = _chain(tmp_path, monkeypatch, names=("a", "b"))
    r.heal_budget = 5.0
    r.clients["a"] = Flaky(RuntimeError("usage limit reached, retry after 600s"))
    r.clients["b"] = Flaky(RuntimeError("usage limit reached, retry after 900s"))
    with pytest.raises(ModelCallError) as e:
        _route(r)
    assert e.value.kind == "rate_limit"
    # Both are resting. One real attempt is made on the first choice: a rest
    # is an estimate and must never lock a person out on a guess.
    r.clients["a"], r.clients["b"] = Flaky(RuntimeError("usage limit reached")), Flaky()
    with pytest.raises(ModelCallError) as e:
        _route(r)
    assert "resting" in str(e.value) and e.value.kind == "rate_limit"
    assert r.clients["b"].calls == 0
    assert _route(r).model == "a"                       # the limit had reset early
    assert r.health.cooldown("a") == 0


def test_a_chosen_model_still_falls_back_along_the_order(tmp_path, monkeypatch):
    r, _ = _chain(tmp_path, monkeypatch)
    r.clients["c"] = Flaky(RuntimeError("usage limit reached"))
    r.clients["a"], r.clients["b"] = Flaky(), Flaky()
    assert _route(r, force_model="c").model == "a"


def test_a_failed_cli_call_keeps_its_reason_not_only_the_end_of_its_output():
    """Two trials of the 2026-12-10 comparison ended on `claude --print`
    exiting 255. The error kept the last 600 characters, a block of usage
    figures, so the cause could not be read. The fields that carry the reason
    now come first."""
    from kaos.router.providers import _cli_failure_text
    usage = '"model_usage_since_last_result":{"claude-sonnet-5-5":{"inputTokens":4,' \
            '"outputTokens":422,"costUSD":0.0261}},' + '"padding":"' + "x" * 900 + '"'
    out = ('{"type":"result","subtype":"error_during_execution","is_error":true,'
           '"api_error_status":529,"result":"API Error: Overloaded. Try again in a moment.",'
           + usage + "}")
    said = _cli_failure_text(out)
    assert said.startswith("subtype=error_during_execution; api_error_status=529; "
                           "result=API Error: Overloaded. Try again in a moment.")
    assert len(said) <= 620 and said.endswith('x"}')
    # nothing recognisable: the end of the output, as before
    assert _cli_failure_text("plain text " * 100) == " ".join(("plain text " * 100).split())[-600:]
    assert _cli_failure_text("") == ""


@pytest.mark.parametrize("reason,expected", [
    ({"type": "exceed_context_size"}, "context"),
    ({"message": "request (47570 tokens) exceeds the available context size (32768 tokens)"}, "context"),
    ({"code": "context_length_exceeded"}, "context"),
    ({"message": "model does not exist"}, "bad_request"),
])
def test_context_failure_from_response_body(reason, expected):
    import httpx

    response = httpx.Response(400, request=httpx.Request("POST", "http://localhost/v1"),
                              json={"error": {**reason, "private": "DO_NOT_LOG"}})
    with pytest.raises(httpx.HTTPStatusError) as exc:
        response.raise_for_status()
    failure = classify(exc.value)
    assert failure.kind == expected
    assert "DO_NOT_LOG" not in str(failure)
