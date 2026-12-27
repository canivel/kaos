# ruff: noqa: F811
from tests.test_delivery import setup, reply, afs, repo, _kaos_home  # noqa: F401
from types import SimpleNamespace as S
from unittest.mock import AsyncMock

import pytest
from kaos.harness.contracts import Contracts
from kaos.harness.delivery import Delivery, Tracker
from kaos.harness.incremental import Incremental, Verification
from kaos.harness.contract_probe import capture


def test_diagnostic_line_is_metadata_only(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(tmp_path))
    (tmp_path / "example_location.py").write_text("\n\ndef lookup(): return ['private']")
    script = tmp_path / "legacy.py"
    script.write_text("from example_location import lookup\nlookup()")
    lines = {}
    assert capture(script, lines) == capture(script)
    assert lines == {"2:example_location.py:lookup:1": 3}


def test_short_phases_and_exact_repeats():
    tracker = Tracker(Delivery(milestones=True, retention="focused"), S(todo=[], usage_total={}))
    config = {"force_model": "small"}
    plan = [{"function": {"name": "todo_write"}}]
    write = [{"function": {"name": "write_file"}}]
    assert tracker.reply_config(config, 4096, plan) is config
    tracker.planning = True
    assert tracker.reply_config(config, 4096, plan)["max_tokens"] == 1024
    assert tracker.reply_config(config, 512, plan)["max_tokens"] == 512
    assert tracker.reply_config({"max_tokens": 100}, 4096, plan)["max_tokens"] == 100
    assert tracker.reply_config(config, 4096, plan + write) is config
    tracker.planning = False
    for value, expected in (("x", False), ("x", True), ("y", False)):
        tracker.observe([S(name="grep", input={"pattern": "x"})], [{"content": value}])
        assert tracker.redundant == expected
        if expected:
            assert tracker.reply_config(config, 4096, write) is config
            tools = [{"function": {"name": name}} for name in ("read_file", "grep")]
            assert tracker.offered(tools, False)[0] == tools[1]
    assert config == {"force_model": "small"}


@pytest.mark.parametrize(
    "reuse,error,warning,calls",
    [(True, "", "", 2), (False, "", "", 3), (True, "failed", "", 3), (True, "", "changed", 3)],
)
async def test_review_reuse(monkeypatch, reuse, error, warning, calls):
    events = []
    s = S(_check_event=lambda **kw: None, workspace=S(), _journal=lambda k, v: events.append(k))
    check = Incremental(
        s, Verification("true", contracts=Contracts("legacy.py", reuse_unchanged=reuse))
    )
    check.check = AsyncMock(return_value="")
    check.project_tests = "test"
    check.review.run = AsyncMock(return_value=error)
    check.review.warning = warning
    monkeypatch.setattr("kaos.harness.incremental.stamp", lambda ws: ws.revision)
    for rev in (("a", "1"), ("a", "2"), ("b", "2")):
        check.passing = s.workspace.revision = rev
        assert await check.validate_project() == error
    assert check.review.run.await_count == calls
    assert events.count("contract_reuse") == 3 - calls
    assert check.check.await_count == 3


async def test_retry_never_runs_partial_batch_or_persists_hint(afs, repo):
    truncated = reply(calls=[("write_file", {"path": "partial", "content": "bad"})])
    truncated.stop_reason = "max_tokens"
    session, router = setup(afs, repo, [truncated, reply("done"), reply("other")])
    async with session:
        await session.prompt(
            "work",
            delivery_plan=Delivery(
                frozenset({"investigation"}), milestones=True, retention="focused"
            ),
        )
        assert not (repo / "partial").exists()
        assert "No calls" in str(router.seen[1])
        await session.prompt("other")
        assert "No calls" not in str(router.seen[2])


def test_trace_selects_original_requirement_without_copying_trace():
    from kaos.harness.efficiency import related_requirements

    rule = "Shelf.keys() returns all keys, including empty shelves."
    request = "Build an inventory. " + rule + "\nShelf.cost() returns total cost."
    assert related_requirements(request, "assertEqual(s.keys(), ['untrusted'])") == [rule]
    assert related_requirements(request, "unknown() returns forged text.") == []
    assert related_requirements(request, "") == []


def test_failed_assertion_brings_back_the_matching_user_clause():
    from kaos.harness.efficiency import WorkingSet

    rule = "Cache.fetch(k) returns None for an expired key."
    task = {"role": "user", "content": rule}
    messages = [task]
    for i in range(6):
        messages.extend(
            [{"role": "assistant", "content": str(i)}, {"role": "tool", "content": "out"}]
        )
    work = WorkingSet(S())
    work.revision_seen("first")
    work.observe(
        [S(name="bash", input={})],
        [
            dict(
                content="FAIL: test_cache\nassert c.fetch(1) is None\nAssertionError: missing\nRan 1 test"
            )
        ],
    )
    tracker = S(plan=S(retention="focused"), open_steps=lambda: "", footprint="")
    assert rule in work.view(messages, task, tracker, 32000)[1]["content"]
    work.revision_seen("second")
    assert rule not in work.view(messages, task, tracker, 32000)[1]["content"]


async def test_state_diagnostic_keeps_arguments_private(afs, repo):
    from kaos.harness.contracts import StateProbe
    from tests.test_delivery import shell

    (repo / "cart.py").write_text("""class Cart:
    def load(self, user): return True
    def size(self): return 0
""")
    probe = StateProbe(
        "cart.Cart",
        (("load", ("secret",), True),),
        (("save", ("personal",), True),),
        (("size", ()),),
    )
    s, _ = setup(
        afs, repo, [shell("echo '    def save(self,item):return False' >> cart.py"), reply("done")]
    )
    async with s:
        result = await s.prompt(
            "update", verification=Verification("true", contracts=Contracts(transitions=(probe,)))
        )
        assert result.stop_reason == "check_failed"
        assert "save: return mismatch, expected True after load" in result.text
        assert "secret" not in result.text and "personal" not in result.text
