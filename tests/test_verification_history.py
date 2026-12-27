# ruff: noqa: F811, F401
from types import SimpleNamespace as S
from dataclasses import replace
import pytest
from tests.test_verification_receipts import plan, TASK, SUITE
from tests.test_delivery_evidence import (
    setup,
    shell,
    reply,
    _kaos_home,
    afs,
    repo,
    note,
    EDIT,
    COMMIT,
)
from kaos.harness.verification_history import VerificationHistory
from kaos.harness.efficiency import WorkingSet

GUIDANCE = "Same command, same successful result"


@pytest.mark.parametrize("mode", ["off", "observe", "guide"])
async def test_no_skipped_calls_or_changed_permissions(afs, repo, monkeypatch, mode):
    s, r = setup(afs, repo, [shell(EDIT), shell(SUITE), shell(SUITE), shell(COMMIT), reply("done")])
    real = s.workspace.run
    calls = []

    def run(cmd, **kw):
        if cmd == SUITE:
            calls.append(kw.get("pipefail", False))
        return real(cmd, **kw)

    monkeypatch.setattr(s.workspace, "run", run)
    async with s:
        result = await s.prompt(TASK, verification=plan(evidence_mode=mode))
        assert result.stop_reason == "end_turn"
        assert calls == [True, True, False, False, True]
        assert (GUIDANCE in note(r.seen[2])) == (mode == "guide")
        assert GUIDANCE not in note(r.seen[3])
        assert GUIDANCE not in str(s.backend.conversation)


@pytest.mark.parametrize(
    "second",
    [
        "true",
        "false",
        "echo hello",
        "echo different > a.txt",
        "printf '[exit code 0, no output]';exit 1",
    ],
)
async def test_distinct_or_failed_command_never_marked_repeated(afs, repo, second):
    s, r = setup(
        afs, repo, [shell(EDIT), shell("test -f a.txt"), shell(second), shell(COMMIT), reply("ok")]
    )
    async with s:
        await s.prompt(TASK, verification=plan(evidence_mode="guide"))
        assert GUIDANCE not in str(r.seen)


def test_classification_no_raw_output_and_change_invalidates():
    history = VerificationHistory(True)
    events = []
    s = S(_journal=lambda _, payload: events.append(payload))
    tool = S(input=dict(command="confidential arguments"))

    def add(text, timeout=False):
        history.capture(tool, S(output=text, returncode=0, interrupted=False, timed_out=timeout))
        history.finish_batch([tool])
        return history.consume(s)

    assert not add("private data")
    assert not add("private data 2")
    assert GUIDANCE in add("private data 2")
    assert not add("private data 2")
    assert not add("private data 2", True)
    assert not add("private data 2")
    assert [e["result"] for e in events] == ["new", "changed", "repeat", "repeat", "new"]
    assert all(
        needle not in str(events) + repr(history.outputs) for needle in ("private", "confidential")
    )


async def test_changed_revision_and_independent_failure_preserved(afs, repo):
    s, r = setup(afs, repo, [shell(EDIT), shell(SUITE), shell(COMMIT), reply("ok")])
    async with s:
        result = await s.prompt(
            TASK, verification=plan(evidence_mode="guide", project_tests="echo FAILED_GATE;exit 1")
        )
        assert result.stop_reason == "check_failed"
        assert GUIDANCE not in str(r.seen) and "FAILED_GATE" in str(r.seen)


def test_small_prefix_preserved_without_order_change():
    w = WorkingSet(S(_incremental=S(policy=plan(reuse_prefix=True))))
    t = S(plan=S(retention="guided"), open_steps=lambda: "", footprint="")
    task = dict(role="user", content="start")
    m = [task] + [dict(role="assistant", content=str(i) * 1200) for i in range(7)]
    assert w.view(m, task, t, 32768) is m and not w.stable_prefix
    m.extend([dict(role="assistant", content="x" * 1600) for i in range(4)])
    assert len(w.view(m, task, t, 32768)) < len(m)
    m.append(dict(role="user", content="changed request"))
    assert w.view(m, task, t, 32768) is m


@pytest.mark.parametrize("guide", [False, True])
def test_repeat_failure_is_advisory_only(guide):
    history = VerificationHistory(guide)
    journal = []
    session = S(_journal=lambda _, v: journal.append(v))

    def sample(code, diagnostic="private output", command="first"):
        tool = S(input=dict(command=command))
        history.capture(
            tool, S(returncode=code, output=diagnostic, timed_out=False, interrupted=False)
        )
        history.finish_batch([tool])
        return history.consume(session)

    assert not sample(1)
    assert not sample(2)
    assert bool(sample(2, command="different")) == guide
    assert not sample(2)
    assert not sample(2, "another error")
    history.reset()
    assert not sample(2, "another error")
    assert "private output" not in repr(journal)
    assert not history.outputs
