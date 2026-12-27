# ruff: noqa: F401, F811
import json
from types import SimpleNamespace as S
import pytest
from tests.test_verification_receipts import (
    afs,
    repo,
    _kaos_home,
    setup,
    shell,
    reply,
    EDIT,
    COMMIT,
    plan,
    SUITE,
)
from kaos.harness.delivery import Delivery
from kaos.harness.delivery_window import Window
from kaos.harness.verification_history import VerificationHistory


@pytest.mark.parametrize("milestones", [True, False])
@pytest.mark.parametrize("resume", [True, False])
async def test_decision_is_optional_and_resumable(afs, repo, resume, milestones):
    steps = [shell(EDIT), shell(COMMIT)]
    if resume:
        steps += [
            reply(calls=[("kaos_continue_work", dict(reason="Verify another case"))]),
            shell(SUITE),
        ]
    steps.append(reply("delivered"))
    s, r = setup(afs, repo, steps)
    async with s:
        result = await s.prompt(
            "Fix a.txt and commit the changes. Verify a second case if needed.",
            delivery_plan=Delivery(milestones=milestones, track_head=True, retention="guided"),
            verification=plan(delivery_decision=True, stable_batches=True),
        )
        assert result.stop_reason == "end_turn" and s._incremental.ok
        assert r.offers[2] == {"kaos_continue_work"}
        if resume:
            assert "bash" in r.offers[3] and "kaos_continue_work" not in r.offers[4]
            assert "Verify another case" in str(r.seen[3])
        assert "kaos_continue_work" not in str(s.backend.conversation)


@pytest.mark.parametrize("milestones", [True, False])
@pytest.mark.parametrize("cached", [True, False])
async def test_failing_independent_gate_blocks_closeout(afs, repo, milestones, cached):
    s, r = setup(afs, repo, [shell(EDIT), shell(COMMIT), reply("done")])
    async with s:
        result = await s.prompt(
            "Fix and commit the changes.",
            delivery_plan=Delivery(milestones=milestones, track_head=True, retention="guided"),
            verification=plan(
                delivery_decision=True, project_tests="false", cache_exchanges=cached
            ),
        )
        assert result.stop_reason == "check_failed"
        assert not any("kaos_continue_work" in x for x in r.offers)
        assert not any("decision does not run" in str(msg) for msg in r.seen)


def test_window_keeps_pairs_live_and_rolls_in_chunks():
    w = Window()
    history = [dict(role="user", content="requirements")]
    starts = []

    def append(i):
        starts.append(len(history))
        history.extend(
            [
                dict(role="assistant", tool_calls=[dict(id=str(i))]),
                dict(role="tool", tool_call_id=str(i), content="x" * 1400),
            ]
        )
        return w.view(history, 0, starts, 10000)

    for i in range(9):
        view = append(i)
    assert view[0] is history[0] and len(view) < len(history)
    newer = append(10)
    assert newer[:-2] == view
    assert [m["tool_call_id"] for m in newer[3::2]] == [
        m["tool_calls"][0]["id"] for m in newer[2::2]
    ]
    history[-1]["content"] = "new data"
    assert w.view(history, 0, starts, 10000)[-1]["content"] == "new data"
    assert w.view(history, 0, starts, 2000) is None


def test_growing_command_advice_requires_unchanged_results():
    history = VerificationHistory(True)
    session = S(_journal=lambda *args: None)

    def send(length, text=""):
        tool = S(input={"command": "a" * length})
        history.capture(tool, S(returncode=0, output=text, timed_out=False, interrupted=False))
        history.finish_batch([tool])
        return history.consume(session)

    assert not send(1000) and not send(1300)
    assert not send(1500, "different") and not send(1700, "different")
    assert "growing" in send(2000, "different")
    history.reset()
    assert not send(2500, "different")


@pytest.mark.parametrize("inspect_more", [True, False])
@pytest.mark.parametrize("cached", [True, False])
async def test_warned_loop_offers_report_without_resetting_guard(afs, repo, inspect_more, cached):
    resume = reply(calls=[("kaos_continue_work", dict(reason="Check an edge case"))])
    if cached:
        resume = shell("touch not_run")
    steps = [shell(EDIT), shell(COMMIT), resume, *[shell("echo inspect") for _ in range(3)]]
    if inspect_more:
        steps += [
            shell("touch not_run")
            if cached
            else reply(calls=[("kaos_continue_work", dict(reason="Still investigating"))]),
            shell("echo inspect"),
        ]
    else:
        steps += [reply("Verified, one limitation remains.")]
    s, r = setup(afs, repo, steps)
    async with s:
        result = await s.prompt(
            "Fix a.txt and commit the changes.",
            delivery_plan=Delivery(milestones=True, track_head=True, retention="guided"),
            verification=plan(delivery_decision=True, stable_batches=True, cache_exchanges=cached),
        )
        if cached:
            assert r.offers[2] == r.offers[1]
        assert r.offers[6] == (r.offers[5] if cached else {"kaos_continue_work"})
        assert not (repo / "not_run").exists()
        assert "last result for failures" in str(r.seen[6])
        assert result.stop_reason == ("tool_loop" if inspect_more else "end_turn")
        assert "last result for failures" not in str(s.backend.conversation)


@pytest.mark.parametrize("cached", [True, False])
async def test_warning_does_not_offer_closeout_after_changed_tree(afs, repo, cached):
    steps = [
        shell(EDIT),
        shell(COMMIT),
        shell("touch not_run")
        if cached
        else reply(calls=[("kaos_continue_work", dict(reason="Check"))]),
        shell("python -c \"open('a.txt', 'w').close()\""),
        *[shell("echo issue") for _ in range(3)],
        reply("Unresolved"),
    ]
    s, r = setup(afs, repo, steps)
    async with s:
        result = await s.prompt(
            "Fix a.txt and commit the changes.",
            delivery_plan=Delivery(milestones=True, track_head=True, retention="guided"),
            verification=plan(delivery_decision=True, stable_batches=True, cache_exchanges=cached),
        )
        assert result.stop_reason == "check_failed"
        if cached:
            assert sum("decision does not run" in str(msg) for msg in r.seen) == 1
            assert not (repo / "not_run").exists()
        else:
            assert sum("kaos_continue_work" in tools for tools in r.offers) == 1


@pytest.mark.parametrize("resume", [False, True])
async def test_cached_decision_keeps_tools_and_never_executes_intent(afs, repo, resume):
    steps = [shell(EDIT), shell(COMMIT)]
    if resume:
        steps += [shell("touch accidental"), shell(SUITE)]
    steps.append(reply("delivered"))
    s, r = setup(afs, repo, steps)
    # Name sets cannot detect schema and ordering changes in cached prefixes.
    serialized = []
    route = r.route

    async def capture(agent_id, messages, tools, config):
        serialized.append(json.dumps(tools))
        return await route(agent_id, messages, tools, config)

    r.route = capture
    async with s:
        result = await s.prompt(
            "Fix a.txt and commit the changes.",
            delivery_plan=Delivery(track_head=True, retention="guided"),
            verification=plan(delivery_decision=True, stable_batches=True, cache_exchanges=True),
        )
        assert result.stop_reason == "end_turn" and s._incremental.ok
        assert serialized[1] == serialized[2]
        assert "decision does not run" in str(r.seen[2])
        assert "decision does not run" not in str(s.backend.conversation)
        assert not (repo / "accidental").exists()
        if resume:
            assert "Work resumed" in str(r.seen[3])
