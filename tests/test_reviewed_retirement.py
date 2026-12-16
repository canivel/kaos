"""Exercise shared checks in local Git clones with different project histories."""

import json

import pytest

from kaos.harness import checks, mcp_tools, shared
from tests.test_harness_shared import git, share_check, team as team


def publish(person, peer, *, fetch_only=False):
    person.commit()
    git(person.root, "push", "-q")
    git(peer.root, "fetch" if fetch_only else "pull", "-q")


def retire(person, eid):
    return shared.forget(person.bank, person.scope, person.root, eid)["path"]


@pytest.mark.parametrize("first", ["off", "other_folder", "review"])
def test_withdrawn_check_never_enters_another_project_or_review_queue(team, first):
    alice, bob = team
    eid, _ = share_check(alice)
    retire(alice, eid)
    publish(alice, bob)
    if first == "other_folder":
        shared.sync(bob.bank, str(bob.root / "sub"), bob.root)
    else:
        shared.sync(bob.bank, bob.scope, bob.root, check_mode=first)
    assert not bob.sync()["imported"]
    assert bob.bank.get(eid) is None
    assert not list(checks.entries(bob.bank, bob.scope))
    assert not bob.bank.replay(bob.scope)


@pytest.mark.parametrize("fold", [False, True])
@pytest.mark.parametrize("mode", ["auto", "review"])
def test_fetched_withdrawal_reaches_an_older_checkout_without_switching_branches(team, fold, mode):
    alice, bob = team
    eid, _ = share_check(alice)
    publish(alice, bob)
    shared.sync(bob.bank, bob.scope, bob.root, check_mode=mode)
    assert bob.bank.get(eid)["status"] == ("active" if mode == "auto" else "pending")
    git(bob.root, "checkout", "-qb", "work")
    start = git(bob.root, "rev-parse", "HEAD")
    retire(alice, eid)
    replacement, _ = share_check(alice, target="modern", replacement="latest")
    publish(alice, bob, fetch_only=True)
    if fold:
        assert shared.fold(alice.root)["kept"] == 1
        publish(alice, bob, fetch_only=True)
    assert bob.sync()["removed"] == 1
    assert bob.sync()["removed"] == 0
    assert bob.bank.get(eid)["status"] == "deleted"
    assert bob.bank.get(replacement) is None  # do not import unseen definitions
    assert not bob.bank.replay(bob.scope)
    assert git(bob.root, "rev-parse", "HEAD") == start
    assert not git(bob.root, "status", "--porcelain")
    view = json.loads(mcp_tools.dispatch(bob.afs, "harness_team", {"cwd": str(bob.root)}))
    assert view["summary"]["checks"] == 0 and view["entries"] == []
    git(bob.root, "merge", "--ff-only", "origin/main")
    assert bob.sync()["imported"] == 1
    assert [e["entry_id"] for _, e in checks.entries(bob.bank, bob.scope)] == [replacement]


def test_only_reviewed_removals_apply_even_when_the_worktree_has_different_bytes(team):
    alice, bob = team
    old, _ = share_check(alice)
    keep, _ = share_check(alice, target="keep")
    publish(alice, bob)
    assert bob.sync()["imported"] == 2
    rel = retire(alice, old)
    alice.commit()
    git(alice.root, "push", "-q", "origin", "HEAD:proposal")
    git(bob.root, "fetch", "-q")
    git(bob.root, "checkout", "-q", "proposal")
    assert not bob.sync()["removed"]
    path = bob.root / rel
    path.write_text(path.read_text().replace(old, keep))
    git(alice.root, "push", "-q")
    git(bob.root, "fetch", "-q")
    assert bob.sync()["removed"] == 1
    assert bob.bank.get(keep)["status"] == "active"
    assert bob.bank.get(old)["status"] == "deleted"


def test_a_previously_missed_removal_is_repaired_once_and_keeps_history(team):
    alice, bob = team
    eid, _ = share_check(alice)
    publish(alice, bob)
    rel = retire(alice, eid)
    # Earlier versions recorded a rejected deletion before the check arrived.
    op_id = (alice.root / rel).stem
    assert not bob.bank.apply(bob.scope, dict(operation="STATUS", target=eid, status="deleted"),
                              _op_id=op_id).accepted
    assert bob.sync()["imported"] == 1
    publish(alice, bob)
    assert bob.sync()["removed"] == 1
    assert bob.bank.get(eid)["status"] == "deleted"
    assert bob.sync()["removed"] == 0
    assert [r[0] for r in bob.bank.conn.execute(
        "SELECT accepted FROM memory_bank_ops WHERE target_entry=? ORDER BY op_seq", (eid,)
    )] == [0, 1]


def test_another_person_can_retire_my_shared_rule_after_folding(team):
    alice, bob = team
    eid, _ = share_check(alice)
    publish(alice, bob)
    bob.sync()
    retire(bob, eid)
    publish(bob, alice, fetch_only=True)
    assert shared.fold(bob.root)["kept"] == 0
    publish(bob, alice)
    assert alice.sync()["removed"] == 1
    assert alice.bank.get(eid)["status"] == "deleted"


def test_a_private_check_cannot_be_removed_by_reusing_its_id(team):
    alice, bob = team
    private = bob.learn(json.dumps(dict(kind="call", directory=".", target="print")), kind="check")
    eid, result = share_check(alice)
    paths = [result["paths"][0], retire(alice, eid)]
    for path in paths:
        f = alice.root / path
        f.write_text(f.read_text().replace(eid, private))
    publish(alice, bob)
    assert bob.sync()["removed"] == 0
    assert bob.bank.get(private)["status"] == "active"


def test_clock_skew_cannot_resurrect_a_check_during_a_fold(team):
    alice, bob = team
    eid, _ = share_check(alice)
    file = alice.root / retire(alice, eid)
    early = "0" * 26
    file.write_text(file.read_text().replace(file.stem, early))
    file.rename(file.with_name(early + ".json"))
    publish(alice, bob)
    assert not shared.live(shared.ops(bob.root))
    assert shared.fold(alice.root)["kept"] == 0
    publish(alice, bob)
    assert not bob.sync()["imported"]


def test_different_team_cannot_withdraw_a_previous_teams_rule(team):
    alice, bob = team
    eid, _ = share_check(alice)
    publish(alice, bob)
    assert bob.sync()["imported"] == 1
    team_file = alice.root / shared.TEAM_DIR / "team.json"
    team_file.write_text(team_file.read_text().replace(shared.load(alice.root)["project_id"],
                                                      shared.new_ulid()))
    retire(alice, eid)
    publish(alice, bob)
    assert not bob.sync()["removed"]
    assert bob.bank.get(eid)["status"] == "active"


def test_an_unreviewed_local_removal_is_not_reported_as_reviewed(team):
    alice, bob = team
    eid, _ = share_check(alice)
    publish(alice, bob)
    assert bob.sync()["imported"] == 1
    retire(alice, eid)
    alice.commit()
    git(alice.root, "push", "-q", "origin", "HEAD:pending")
    git(bob.root, "fetch", "-q")
    git(bob.root, "checkout", "-q", "pending")
    assert not bob.sync()["removed"]
    assert bob.bank.get(eid)["status"] == "active"
    assert shared.summary(bob.root)["checks"] == 1


@pytest.mark.parametrize("misplaced", [False, True])
def test_loose_removal_needs_a_reviewed_definition_in_this_folder(team, misplaced):
    alice, bob = team
    eid, result = share_check(alice)
    publish(alice, bob)
    assert bob.sync()["imported"] == 1
    retire(alice, eid)
    original = alice.root / result["paths"][0]
    if misplaced:
        original.write_text(original.read_text().replace('"folder": "."', '"folder": "other"'))
        assert json.loads(original.read_text())["folder"] == "other"
    else:
        original.unlink()
    publish(alice, bob, fetch_only=True)
    assert not bob.sync()["removed"]
    assert bob.bank.get(eid)["status"] == "active"


def test_cli_status_on_an_older_branch_omits_the_withdrawn_check(team, tmp_path):
    from click.testing import CliRunner
    from kaos.cli.main import cli

    alice, bob = team
    eid, _ = share_check(alice)
    publish(alice, bob)
    git(bob.root, "checkout", "-qb", "local")
    cmd = ["team", "--db", str(tmp_path / "cli.db"), "--cwd", str(bob.root), "status"]
    initial = json.loads(CliRunner().invoke(cli, cmd).output)
    assert initial["summary"]["checks"] == 1
    retire(alice, eid)
    publish(alice, bob, fetch_only=True)
    after = json.loads(CliRunner().invoke(cli, cmd).output)
    assert not after["summary"]["checks"] and after["entries"] == []


def test_missing_review_data_is_retried_without_changing_the_checkout(team, monkeypatch):
    alice, bob = team
    eid, _ = share_check(alice)
    publish(alice, bob)
    assert bob.sync()["imported"] == 1
    retire(alice, eid)
    publish(alice, bob, fetch_only=True)
    original = shared.subprocess.run
    reads = []

    def unavailable(args, **kw):
        if "cat-file" in args:
            assert kw["env"]["GIT_NO_LAZY_FETCH"] == "1"
            reads.append(True)
            raise OSError("missing local object")
        return original(args, **kw)

    with monkeypatch.context() as patch:
        patch.setattr(shared.subprocess, "run", unavailable)
        assert not bob.sync()["removed"]
        assert bob.bank.get(eid)["status"] == "active"
    assert reads == [True]
    assert bob.sync()["removed"] == 1
    assert bob.bank.get(eid)["status"] == "deleted"
    assert not git(bob.root, "status", "--porcelain")
