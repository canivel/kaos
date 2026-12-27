"""Verify delivery evidence with native dispatch and real shell exits."""

# ruff: noqa: F811, F401
import pytest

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
from kaos.harness.incremental import Verification

SUITE = "test -s a.txt"
TASK = f"Fix, run {SUITE} and commit."


def plan(**options):
    return Verification(
        SUITE,
        attempts=10,
        require_commit=True,
        concise_delivery=True,
        verification_receipts=True,
        **options,
    )


async def test_explicit_rechecks_still_run_and_commit_is_checked_again(afs, repo, monkeypatch):
    s, r = setup(afs, repo, [shell(EDIT), shell(SUITE), shell(SUITE), shell(COMMIT), reply("ok")])
    runs = []
    real = s.workspace.run

    def run(cmd, **kw):
        if cmd == SUITE:
            runs.append(bool(kw.get("pipefail")))
        return real(cmd, **kw)

    monkeypatch.setattr(s.workspace, "run", run)
    async with s:
        res = await s.prompt(TASK, verification=plan())
        assert res.stop_reason == "end_turn" and s._incremental.ok
        assert runs == [True, True, False, False, True]
        assert "Kaos ran" in note(r.seen[1])
        assert "already passed" in note(r.seen[2])
        assert "already passed" not in note(r.seen[3])
        assert "Kaos ran" not in str(s.backend.conversation)
        assert "git_commit" in r.offers[2] and "bash" in r.offers[2]


@pytest.mark.parametrize(
    "cmd",
    [": > a.txt", "false", "echo details", "echo '[exit code 0, no output]'; exit 1", "cat a.txt"],
)
async def test_no_stale_receipt_after_changes_or_diagnostics(afs, repo, cmd):
    s, r = setup(afs, repo, [shell(EDIT), shell(cmd), reply("done")])
    async with s:
        res = await s.prompt(TASK, verification=plan())
        assert res.stop_reason == "check_failed"
        assert "Kaos ran" in note(r.seen[1])
        assert "already passed" not in note(r.seen[2])


@pytest.mark.parametrize("task", ["fix things", TASK.replace("txt", "txt.bak")])
async def test_only_disclose_request_command(afs, repo, task):
    s, r = setup(afs, repo, [shell(EDIT), reply("ok")])
    async with s:
        await s.prompt(task, verification=plan())
        assert "Kaos ran" not in note(r.seen[1])


async def test_project_failure_has_priority(afs, repo):
    s, r = setup(afs, repo, [shell(EDIT), shell(COMMIT), reply("done")])
    async with s:
        res = await s.prompt(
            TASK, verification=plan(project_tests="echo INDEPENDENT_FAILURE;exit 1")
        )
        assert res.stop_reason == "check_failed"
        assert "INDEPENDENT_FAILURE" in str(r.seen[-1])
        assert "Kaos ran" not in str(r.seen)


async def test_one_failed_tool_in_a_batch_cancels_silent_reminder(afs, repo):
    batch = reply(calls=[("bash", {"command": "false"}), ("bash", {"command": "true"})])
    s, r = setup(afs, repo, [shell(EDIT), batch, reply("done")])
    async with s:
        await s.prompt(TASK, verification=plan())
        assert "Kaos ran" in note(r.seen[1])
        assert "already passed" not in note(r.seen[2])


async def test_index_changes_after_commit_still_block_delivery(afs, repo):
    s, r = setup(
        afs, repo, [shell(EDIT), shell(COMMIT), shell("git rm --cached a.txt"), reply("done")]
    )
    async with s:
        result = await s.prompt(TASK, verification=plan())
        assert result.stop_reason == "check_failed"
        assert "a.txt" in result.text
        assert "already passed" not in note(r.seen[-1])


async def test_silent_change_requires_new_check_and_new_receipt(afs, repo):
    s, r = setup(afs, repo, [shell(EDIT), shell("echo three > a.txt"), shell(COMMIT), reply("ok")])
    async with s:
        res = await s.prompt(TASK, verification=plan())
        assert res.stop_reason == "end_turn"
        assert all("Kaos ran" in note(r.seen[i]) for i in [1, 2])
        assert s._incremental.remaining == 6
