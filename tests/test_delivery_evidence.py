"""Real native tool dispatch with controlled responses and original verification gates."""

# ruff: noqa: F811, F401
import pytest
from tests.test_delivery import setup, shell, reply, _kaos_home, afs, repo
from kaos.harness.incremental import Verification

PASSED = "Configured suite passed on this edit."
SAME = "Same tested edit."
EDIT = "echo two > a.txt"
COMMIT = "git -c user.name=dev -c user.email=d@example.invalid commit -qam test"


def verification(**opts):
    return Verification(
        "grep -q two a.txt || { echo FAILED; exit 1; }", attempts=10, require_commit=True, **opts
    )


def note(turn):
    return turn[-1].get("content", "") if turn[-1]["role"] == "user" else ""


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("tool", ["git_status", "todo_write"])
async def test_one_ephemeral_reminder_and_final_recheck(afs, repo, enabled, tool):
    def meta():
        return reply(calls=[(tool, {} if tool == "git_status" else {"items": ["Inspect"]})])

    s, r = setup(afs, repo, [shell(EDIT), meta(), meta(), shell(COMMIT), reply("ok")])
    async with s:
        res = await s.prompt("Fix and commit", verification=verification(concise_delivery=enabled))
        assert res.stop_reason == "end_turn" and s._incremental.ok
        assert s._incremental.remaining == 7
        assert (PASSED in note(r.seen[1])) == enabled
        assert (SAME in note(r.seen[2])) == enabled
        assert SAME not in note(r.seen[3]) and SAME not in note(r.seen[4])
        assert all(cue not in str(s.backend.conversation) for cue in (PASSED, SAME))
        assert {"bash", "git_diff", "git_commit", "todo_write"} <= r.offers[2]


@pytest.mark.parametrize(
    "second", ["echo broken > a.txt", "false", "echo unexpected; exit 3", "cat a.txt"]
)
async def test_no_reassurance_after_new_evidence(afs, repo, second):
    s, r = setup(
        afs, repo, [shell(EDIT), shell(second), reply(calls=[("git_status", {})]), reply("done")]
    )
    async with s:
        result = await s.prompt("Fix and commit", verification=verification(concise_delivery=True))
        assert result.stop_reason == "check_failed"
        assert PASSED in note(r.seen[1])
        assert not any(cue in note(turn) for turn in r.seen[2:] for cue in (PASSED, SAME))
        if "broken" in second:
            assert "FAILED" in result.text


async def test_independent_gate_keeps_authority(afs, repo):
    s, r = setup(afs, repo, [shell(EDIT), shell(COMMIT), reply("done")])
    async with s:
        res = await s.prompt(
            "Fix and commit",
            verification=verification(
                concise_delivery=True, project_tests="echo PROJECT_FAILED;exit 1"
            ),
        )
        assert res.stop_reason == "check_failed"
        assert "PROJECT_FAILED" in str(r.seen[-1])
        assert PASSED not in str(r.seen)
        assert s._incremental.initial[1] == s._incremental.checked[1]


async def test_new_behavioral_failure_after_green_suite_can_be_repaired(afs, repo):
    s, r = setup(
        afs,
        repo,
        [
            shell(EDIT),
            shell("grep -q boundary a.txt || { echo BAD_BOUNDARY; exit 1; }"),
            shell("echo 'two boundary' > a.txt"),
            shell("grep -q boundary a.txt"),
            shell(COMMIT),
            reply("ok"),
        ],
    )
    async with s:
        res = await s.prompt("Fix and commit", verification=verification(concise_delivery=True))
        assert res.stop_reason == "end_turn"
        assert (repo / "a.txt").read_text().strip() == "two boundary"
        assert "BAD_BOUNDARY" in str(r.seen[2])
        assert [i for i, x in enumerate(r.seen) if PASSED in note(x)] == [1, 3]


async def test_no_commit_requested(afs, repo):
    s, r = setup(afs, repo, [shell(EDIT), reply("done")])
    async with s:
        res = await s.prompt(
            "Just edit", verification=Verification("test -s a.txt", concise_delivery=True)
        )
        assert res.stop_reason == "end_turn"
        assert PASSED not in str(r.seen) and "git_commit" not in note(r.seen[-1])


@pytest.mark.parametrize("enabled", [False, True])
def test_distinct_quiet_commands_are_not_repeated_repairs(enabled):
    from types import SimpleNamespace as S
    from kaos.harness.efficiency import WorkingSet

    w = WorkingSet(S(_incremental=S(policy=verification(concise_delivery=enabled))))
    w.revision_seen("first")

    def observe(name):
        w.observe(
            [S(name="bash", input={"command": "python3 " + name})],
            [{"content": "[exit code 0, no output]"}],
        )
        w.revision_seen("first")

    for name in ("edge.py", "roundtrip.py", "outside.py"):
        observe(name)
    assert w.pressure != enabled
    assert "outside.py" not in repr(w.seen)
    if enabled:
        for i in range(3):
            observe("outside.py")
        assert w.pressure
        w.revision_seen("changed")
        assert not w.pressure and not w.seen


def test_changing_command_does_not_hide_repeating_failures():
    from types import SimpleNamespace as S
    from kaos.harness.efficiency import WorkingSet

    w = WorkingSet(S(_incremental=S(policy=verification(concise_delivery=True))))
    w.revision_seen("first")
    for i in range(4):
        w.observe(
            [S(name="bash", input={"command": f"./check --attempt={i}"})],
            [{"content": "BAD_RESULT\n[exit code 1]"}],
        )
        w.revision_seen("first")
    assert w.pressure
