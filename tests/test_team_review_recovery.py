"""An incomplete Git review must not change the project's saved checks."""

import json
import subprocess

import pytest

from kaos.harness import checks, inflight, mcp_tools, shared, teamspace
from tests.test_harness_shared import git, share_check, team as team
from tests.test_shared_check_sources import concurrent, push, remove


def break_read(monkeypatch, mode):
    original = subprocess.run

    def run(argv, *args, **kwargs):
        if isinstance(argv, list) and "ls-tree" in argv and mode == "listing":
            return subprocess.CompletedProcess(argv, 1, "", "")
        if isinstance(argv, list) and "--batch" in argv and "cat-file" in argv:
            if mode == "timeout":
                raise subprocess.TimeoutExpired(argv, 10)
            result = original(argv, *args, **kwargs)
            if mode == "truncated":
                result.stdout = result.stdout[:-4]
            if mode == "mismatch":
                result.stdout = result.stdout.replace(b'"operation"', b'"OPERation"', 1)
            return result
        return original(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)


@pytest.mark.parametrize("mode", ["listing", "timeout", "truncated", "mismatch"])
def test_stale_branch_waits_then_recovers_without_importing_removed_rule(team, monkeypatch, mode):
    alice, bob = team
    old, _ = share_check(alice)
    push(alice)
    git(bob.root, "pull", "-q")
    remove(alice, old)
    git(bob.root, "fetch", "-q")
    with monkeypatch.context() as mp:
        break_read(mp, mode)
        got = bob.sync()
        assert not list(checks.entries(bob.bank, bob.scope))
        assert got.get("review_incomplete") and not got["imported"]
    assert not any(bob.sync().values())
    assert not list(checks.entries(bob.bank, bob.scope))


def test_incomplete_listing_does_not_delete_local_copy_on_forget(team, monkeypatch):
    alice, _ = team
    first, second = concurrent(team)
    with monkeypatch.context() as mp:
        break_read(mp, "listing")
        result = shared.forget(alice.bank, alice.scope, alice.root, first)
        assert alice.bank.get(first)["status"] == "active"
        assert result["review_incomplete"]
    push(alice)
    alice.sync()
    assert alice.bank.get(first)["status"] == "active"
    remove(alice, second)
    assert alice.sync()["removed"] == 1


def test_incomplete_snapshot_visible_to_team_clients(team, monkeypatch):
    from kaos.ui import desk

    monkeypatch.setattr(teamspace, "github_login", lambda: None)
    monkeypatch.setattr(teamspace, "owners", lambda: [])
    alice, bob = team
    first, _ = share_check(alice)
    push(alice)
    git(bob.root, "pull", "-q")
    bob.sync()
    remove(alice, first)
    git(bob.root, "fetch", "-q")
    cwd = str(bob.root)
    with monkeypatch.context() as mp:
        break_read(mp, "timeout")
        view = desk._team_view(bob.afs.db_path, cwd)
        assert view.get("review_incomplete")
        assert view["entries"][0]["status"] == "active"
        mcp = json.loads(mcp_tools.dispatch(bob.afs, "harness_team", {"cwd": cwd}))
        assert mcp["review_incomplete"]
        assert any("incomplete" in text.lower() for _, text in inflight.report(bob.root))
    assert bob.sync()["removed"] == 1
    assert not desk._team_view(bob.afs.db_path, cwd).get("review_incomplete")


def test_cli_reports_one_consistent_read_and_can_resume(team, monkeypatch, tmp_path):
    from click.testing import CliRunner
    from kaos.cli.main import cli

    alice, bob = team
    first, _ = share_check(alice)
    push(alice)
    git(bob.root, "pull", "-q")
    command = ["team", "--db", str(tmp_path / "status.db"), "--cwd", str(bob.root), "status"]
    runner = CliRunner()
    remove(alice, first)
    git(bob.root, "fetch", "-q")
    with monkeypatch.context() as mp:
        break_read(mp, "timeout")
        data = json.loads(runner.invoke(cli, command, catch_exceptions=False).output)
        assert data["review_incomplete"] and data["summary"]["checks"] == 1
    data = json.loads(runner.invoke(cli, command, catch_exceptions=False).output)
    assert not data["review_incomplete"] and data["summary"]["checks"] == 0


def test_folding_does_not_republish_a_retired_source_during_an_outage(team, monkeypatch):
    alice, _ = team
    first, _ = concurrent(team)
    remove(alice, first)
    shared.fold(alice.root)
    push(alice)
    assert alice.bank.get(first)["status"] == "active"
    other = alice.learn(json.dumps(dict(kind="literal", directory=".", suffix=".md",
                                       target="formerly", replacement="now")), kind="check")
    with monkeypatch.context() as mp:
        break_read(mp, "listing")
        available = shared.shareable(alice.bank, alice.scope, alice.root)
        assert [e["entry_id"] for e in available] == [other]
        assert not shared.share(alice.bank, alice.scope, alice.root, [first])["shared"]
