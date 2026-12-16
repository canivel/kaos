"""Equivalent team checks run once and keep their local evidence until the last source leaves."""

import json

import pytest

from kaos.harness import checks, shared
from tests.test_harness_shared import Person, git, share_check, team as team


def push(author):
    author.commit()
    git(author.root, "push", "-q")


def remove(author, key):
    shared.forget(author.bank, author.scope, author.root, key)
    push(author)


def concurrent(team, **fields):
    alice, bob = team
    first, _ = share_check(alice)
    second, _ = share_check(bob, **fields)
    push(alice)
    bob.commit()
    git(bob.root, "pull", "-q", "--no-rebase", "--no-edit")
    git(bob.root, "push", "-q")
    git(alice.root, "pull", "-q")
    return first, second


@pytest.mark.parametrize("history", ["pulled", "older", "fold", "review", "retired"])
def test_withdrawing_one_source_preserves_the_local_decision_and_history(team, history):
    alice, _ = team
    first, second = concurrent(team, directory="./")
    reader = Person(alice.root.parent, "reader", alice.root.parent / "origin.git")
    try:
        mode = "review" if history == "review" else "auto"
        shared.sync(reader.bank, reader.scope, reader.root, check_mode=mode)
        item, = reader.bank.entries(reader.scope, kind="check", status=None)
        original = item["entry_id"]
        survivor = first if original == second else second
        status = "pending" if mode == "review" else "active"
        if history == "retired":
            reader.bank.set_status(reader.scope, original, "rejected")
            status = "rejected"
        if status == "active":
            sid = reader.afs.spawn("measured")
            reader.afs.conn.execute(
                "INSERT INTO harness_sessions (session_id,scope,backend) VALUES (?,?,?)",
                (sid, reader.scope, "scripted"))
            reader.afs.conn.commit()
            assert reader.bank.apply(reader.scope, dict(operation="EVALUATE", target=original,
                before_pass=False, after_pass=True), sid).accepted
        remove(alice, original)
        if history == "fold":
            assert shared.fold(alice.root)["kept"] == 1
            push(alice)
        git(reader.root, "fetch" if history == "older" else "pull", "-q")
        assert not reader.sync()["removed"]
        assert not any(reader.sync().values())
        same, = reader.bank.entries(reader.scope, kind="check", status=None)
        assert same["entry_id"] == original and same["status"] == status
        assert same["credit_n"] == int(status == "active")
        assert len(list(checks.entries(reader.bank, reader.scope))) == int(status == "active")
        assert not shared.shareable(reader.bank, reader.scope, reader.root)
        assert [x["entry_id"] for x in shared.current(reader.root)] == [survivor]
        remove(alice, survivor)
        git(reader.root, "fetch", "-q")
        assert reader.sync()["removed"] == int(status != "rejected")
        assert reader.bank.get(original)["status"] == ("rejected" if status == "rejected" else "deleted")
        assert not reader.bank.replay(reader.scope)
        assert not list(checks.entries(reader.bank, reader.scope))
    finally:
        reader.afs.close()


@pytest.mark.parametrize("change", ["different", "other_folder", "unmerged"])
def test_only_identical_reviewed_rules_in_this_folder_count_as_another_source(team, change):
    alice, bob = team
    first, _ = share_check(alice)
    push(alice)
    git(bob.root, "pull", "-q")
    bob.sync()
    duplicate = next(o for o in shared.ops(alice.root) if o["entry_id"] == first)
    duplicate.update(entry_id=shared.new_ulid(), op_id=shared.new_ulid())
    if change == "different":
        data = json.loads(duplicate["text"])
        data.update(replacement="different")
        duplicate["text"] = json.dumps(data)
    if change == "other_folder":
        duplicate["folder"] = "other"
    shared._write(bob.root if change == "unmerged" else alice.root, duplicate)
    remove(alice, first)
    git(bob.root, "pull", "-q")
    assert bob.sync()["removed"] == 1
    assert bob.bank.get(first)["status"] == "deleted"
    assert len(list(checks.entries(bob.bank, bob.scope))) == int(change == "different")


@pytest.mark.parametrize("who", ["owner", "peer"])
def test_the_original_author_does_not_republish_a_withdrawn_duplicate(team, who):
    alice, bob = team
    first, second = concurrent(team)
    author = alice if who == "owner" else bob
    remove(author, first)
    assert shared.fold(author.root)["kept"] == 1
    push(author)
    if who == "peer":
        git(alice.root, "pull", "-q")
    alice.sync()
    assert alice.bank.get(first)["status"] == "active"
    assert not shared.shareable(alice.bank, alice.scope, alice.root)
    assert not shared.share(alice.bank, alice.scope, alice.root)["shared"]
    assert [e["entry_id"] for e in shared.current(alice.root)] == [second]
    remove(alice, second)
    assert alice.sync()["removed"] == 1
    assert not list(checks.entries(alice.bank, alice.scope))


def test_team_view_tracks_local_status_and_separates_proposed_from_merged_removal(team, monkeypatch):
    from kaos.harness import mcp_tools, teamspace
    from kaos.ui import desk

    monkeypatch.setattr(teamspace, "github_login", lambda: None)
    monkeypatch.setattr(teamspace, "owners", lambda: [])
    alice, _ = team
    first, second = concurrent(team)
    db, cwd = alice.afs.db_path, str(alice.root)
    result = desk._team_change(db, "forget", {"cwd": cwd, "entry_id": first})
    assert result["still_shared"]
    proposed = {item["entry_id"]: item for item in desk._team_view(db, cwd)["entries"]}
    assert proposed[first]["removal_pending"]
    assert proposed[second]["status"] == "active"
    view = json.loads(mcp_tools.dispatch(alice.afs, "harness_team", {"cwd": cwd}))
    assert sum(e["removal_pending"] for e in view["entries"]) == 1
    push(alice)
    remaining, = desk._team_view(db, cwd)["entries"]
    assert remaining["entry_id"] == second and remaining["status"] == "active"
    assert not remaining["removal_pending"]
    result = desk._team_change(db, "forget", {"cwd": cwd, "entry_id": second})
    assert not result["still_shared"]
    push(alice)
    assert desk._team_view(db, cwd)["entries"] == []
    assert not list(checks.entries(alice.bank, alice.scope))


def test_team_forget_does_not_remove_a_local_check_with_a_colliding_id(team):
    alice, bob = team
    key, result = share_check(alice)
    local = bob.learn(checks.canonical(checks.Rule(".", "call", "marker")), kind="check")
    f = alice.root / result["paths"][0]
    f.write_text(f.read_text().replace(key, local))
    push(alice)
    git(bob.root, "pull", "-q")
    bob.sync()
    shared.forget(bob.bank, bob.scope, bob.root, local)
    assert bob.bank.get(local)["status"] == "active"
