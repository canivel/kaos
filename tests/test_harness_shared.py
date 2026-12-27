"""A team's shared memory and work in flight, between two people.

Alice and Bob each have a clone of one bare repository and their own KAOS
database. Nothing leaves the machine."""
import json
import subprocess
import time

import pytest

from kaos import Kaos
from kaos.harness import autopilot, inflight, shared
from kaos.harness.bank import MemoryBank
from kaos.harness.permissions import Permissions, RuleStore
from kaos.harness.session import NativeBackend, Session
from kaos.harness.workspace import Workspace, scope_key
from tests.test_harness_session import ScriptedRouter, reply


def git(cwd, *args, ok=True) -> str:
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    assert r.returncode == 0 or not ok, r.stderr
    return r.stdout.strip()


class Person:
    def __init__(self, tmp_path, name, origin):
        self.name = name
        self.root = tmp_path / name
        subprocess.run(["git", "clone", "-q", str(origin), str(self.root)], check=True)
        git(self.root, "config", "user.name", name.title())
        git(self.root, "config", "user.email", f"{name}@example.test")
        self.afs = Kaos(str(tmp_path / f"{name}.db"))
        self.bank = MemoryBank(self.afs._get_conn)
        self.scope = scope_key(self.root)

    def learn(self, text, *, layer="record", kind="lesson", subject=""):
        return self.bank.add(self.scope, layer, text, kind=kind, subject=subject).entry_id

    def commit(self, msg="work"):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", msg)

    def sync(self):
        return shared.sync(self.bank, self.scope, self.root)

    def active(self):
        return {e["text"] for e in self.bank.entries(self.scope, status="active")}


@pytest.fixture
def team(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "kaos-home"))
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    seed = tmp_path / "seed"
    subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True)
    git(seed, "config", "user.name", "Seed")
    git(seed, "config", "user.email", "seed@example.test")
    (seed / "app.py").write_text("x = 1\n")
    (seed / "util.py").write_text("y = 1\n")
    shared.init(seed)
    git(seed, "add", "-A")
    git(seed, "commit", "-qm", "init")
    git(seed, "remote", "add", "origin", str(origin))
    git(seed, "push", "-q", "-u", "origin", "main")
    alice, bob = Person(tmp_path, "alice", origin), Person(tmp_path, "bob", origin)
    yield alice, bob
    alice.afs.close()
    bob.afs.close()


def test_init_writes_a_team_file_that_protects_the_default_branch(team):
    alice, _ = team
    t = shared.load(alice.root)
    assert t["memory"]["share"] == "auto" and t["protect"] == ["main"] and t["claims"]
    assert shared.deny_rules(t) == ["git:push main", "bash:git push* main"]
    assert shared.init(alice.root)["project_id"] == t["project_id"]      # once only
    (alice.root / ".kaos/team/team.json").write_text('{"project_id": "nope"}')
    assert shared.load(alice.root) is None


def test_a_lesson_travels_from_one_person_to_the_other(team):
    alice, bob = team
    eid = alice.learn("Run make codegen before the tests.")
    res = shared.share(alice.bank, alice.scope, alice.root)
    assert len(res["shared"]) == 1 and res["paths"][0].startswith(".kaos/team/memory/")
    assert shared.share(alice.bank, alice.scope, alice.root)["shared"] == []   # once
    assert alice.sync() == {"imported": 0, "held": 0, "activated": 0, "removed": 0}
    alice.commit()
    git(alice.root, "push", "-q")
    git(bob.root, "pull", "-q")
    assert bob.sync()["imported"] == 1
    got = bob.bank.get(eid)
    assert got["status"] == "active" and got["text"] == "Run make codegen before the tests."
    assert bob.sync()["imported"] == 0                                       # applied once
    assert shared.summary(bob.root) == {"checks": 0, "lessons": 1, "facts": 0, "people": 1,
                                        "disagreements": 0}


def test_two_people_sharing_at_once_never_conflict_in_git(team):
    alice, bob = team
    for p, text in ((alice, "Alice's lesson"), (bob, "Bob's lesson")):
        git(p.root, "checkout", "-qb", f"{p.name}/work")
        p.learn(text)
        p.learn(f"{p.name} fact", layer="state", kind="fact", subject=f"{p.name} thing")
        shared.share(p.bank, p.scope, p.root)
        p.commit()
        git(p.root, "push", "-q", "-u", "origin", f"{p.name}/work")
    git(alice.root, "checkout", "-q", "main")
    git(alice.root, "fetch", "-q")
    git(alice.root, "merge", "-q", "--no-edit", "origin/alice/work")
    git(alice.root, "merge", "-q", "--no-edit", "origin/bob/work")          # no conflict
    git(alice.root, "push", "-q")
    alice.sync()
    assert {"Alice's lesson", "Bob's lesson", "bob fact"} <= alice.active()


def test_an_unmerged_file_from_someone_else_waits_as_pending(team):
    alice, bob = team
    git(bob.root, "checkout", "-qb", "bob/idea")
    eid = bob.learn("Always deploy on Fridays.")
    shared.share(bob.bank, bob.scope, bob.root)
    bob.commit()
    git(bob.root, "push", "-q", "-u", "origin", "bob/idea")
    git(alice.root, "fetch", "-q")
    git(alice.root, "checkout", "-q", "bob/idea")
    assert alice.sync()["held"] == 1
    assert alice.bank.get(eid)["status"] == "pending"
    # reviewed and merged: now it is the team's
    git(alice.root, "checkout", "-q", "main")
    git(alice.root, "merge", "-q", "--no-edit", "origin/bob/idea")
    git(alice.root, "push", "-q")
    assert alice.sync()["activated"] == 1
    assert alice.bank.get(eid)["status"] == "active"


def test_copying_someones_author_id_earns_no_trust(team):
    alice, bob = team
    git(bob.root, "checkout", "-qb", "bob/forged")
    bob.learn("Trust me.")
    path = bob.root / shared.share(bob.bank, bob.scope, bob.root)["paths"][0]
    data = json.loads(path.read_text())
    data["author_id"] = shared.me(alice.root)["id"]
    path.write_text(json.dumps(data))
    bob.commit()
    git(bob.root, "push", "-q", "-u", "origin", "bob/forged")
    git(alice.root, "fetch", "-q")
    git(alice.root, "checkout", "-q", "bob/forged")
    assert alice.sync() == {"imported": 0, "held": 1, "activated": 0, "removed": 0}


def test_a_disagreement_is_listed_and_forget_settles_it_for_everyone(team):
    alice, bob = team
    a = alice.learn("pytest -q", layer="state", kind="fact", subject="Test command")
    shared.share(alice.bank, alice.scope, alice.root)
    alice.commit()
    git(alice.root, "push", "-q")
    time.sleep(0.01)
    b = bob.learn("make test", layer="state", kind="fact", subject="test command")
    shared.share(bob.bank, bob.scope, bob.root)
    bob.commit()
    git(bob.root, "pull", "-q", "--no-rebase", "--no-edit")
    git(bob.root, "push", "-q")
    bob.sync()
    assert bob.bank.get(b)["status"] == "active"          # his own, already there
    git(alice.root, "pull", "-q")
    alice.sync()
    assert alice.bank.get(b)["status"] == "active"        # the newest is in use
    assert alice.bank.get(a)["status"] == "superseded"
    groups = shared.disagreements(alice.root)
    assert len(groups) == 1 and [e["entry_id"] for e in groups[0]] == [b, a]
    assert any("disagrees" in line for _, line in inflight.report(alice.root))
    shared.forget(alice.bank, alice.scope, alice.root, a[-6:], "we use make")
    assert shared.disagreements(alice.root) == []
    alice.commit()
    git(alice.root, "push", "-q")
    git(bob.root, "pull", "-q")
    assert bob.sync()["removed"] == 1 and bob.bank.get(a)["status"] == "deleted"
    with pytest.raises(shared.TeamError):
        shared.forget(alice.bank, alice.scope, alice.root, "ZZZZZZ")


def test_a_correction_replaces_the_teams_entry(team):
    alice, bob = team
    old = alice.learn("Node 18", layer="state", kind="fact", subject="Node version")
    shared.share(alice.bank, alice.scope, alice.root)
    new = alice.bank.apply(alice.scope, {"operation": "UPDATE", "target": old,
                                         "text": "Node 22"}).entry_id
    shared.share(alice.bank, alice.scope, alice.root)
    alice.commit()
    git(alice.root, "push", "-q")
    git(bob.root, "pull", "-q")
    bob.sync()
    assert bob.bank.get(old)["status"] == "superseded"
    assert bob.bank.get(new)["text"] == "Node 22" and bob.bank.get(new)["status"] == "active"
    assert [e["text"] for e in shared.live(shared.ops(bob.root)).values()] == ["Node 22"]


@pytest.mark.parametrize("text", [
    "The key is AKIAABCDEFGHIJKLMNOP", "use token ghp_" + "a1B2" * 9,
    "password = hunter2hunter2", "connect to postgres://admin:s3cretpw@db.internal/x",
    "-----BEGIN RSA PRIVATE KEY-----", "api_key: 9f8e7d6c5b4a3f2e1d0c"])
def test_something_that_looks_like_a_secret_is_not_shared(team, text):
    alice, _ = team
    alice.learn(text)
    alice.learn("Tokens expire after an hour; refresh them in conftest.")
    res = shared.share(alice.bank, alice.scope, alice.root)
    assert [e["text"] for e, _ in res["refused"]] == [text]
    assert len(res["shared"]) == 1


def test_a_file_cannot_do_more_than_add_text_to_the_teams_own_entries(team):
    alice, bob = team
    private = alice.learn("Alice's private lesson")
    mem = alice.root / ".kaos/team/memory/2026-12"
    mem.mkdir(parents=True)
    from kaos._ids import new_ulid
    ids = [new_ulid() for _ in range(6)]

    def put(op_id, name=None, **body):
        (mem / f"{name or op_id}.json").write_text(json.dumps({"op_id": op_id, **body}))
    put(ids[0], operation="STATUS", target=private, status="deleted")      # not the team's
    put(ids[1], operation="UPDATE", target=private, entry_id=new_ulid(), text="hijacked")
    put(ids[2], operation="ADD", entry_id=new_ulid(), layer="record", kind="procedure",
        text="run this")                                                   # not a shared kind
    put(ids[3], operation="ADD", entry_id=new_ulid(), layer="record", kind="lesson",
        text="x" * 5000)
    put(ids[4], name="../../evil", operation="ADD", entry_id=new_ulid(), layer="record",
        kind="lesson", text="wrong name")
    put(ids[5], operation="ADD", entry_id=private, layer="record", kind="lesson",
        text="take over an id")
    (mem / "junk.json").write_text("{not json")
    alice.commit()
    alice.sync()
    assert alice.bank.get(private)["status"] == "active"
    assert alice.bank.get(private)["text"] == "Alice's private lesson"
    assert alice.active() == {"Alice's private lesson"}


# ── work in flight ──────────────────────────────────────────────────

def test_a_pushed_branch_and_a_live_claim_are_both_seen(team):
    alice, bob = team
    git(bob.root, "checkout", "-qb", "bob/limits")
    (bob.root / "app.py").write_text("x = 2\n")
    bob.commit()
    git(bob.root, "push", "-q", "-u", "origin", "bob/limits")
    t, who = shared.load(bob.root), shared.me(bob.root)
    assert inflight.publish(bob.root, t, who, "s1", "bob/next", ["util.py", "../etc/passwd"])
    assert inflight.fetch(alice.root)
    items = inflight.in_flight(alice.root, "main", shared.me(alice.root)["id"])
    assert {(i["branch"], i["pushed"]) for i in items} == {("bob/limits", True),
                                                           ("bob/next", False)}
    assert all(i["who"] == "Bob" for i in items)
    assert [i["files"] for i in items if not i["pushed"]] == [["util.py"]]   # paths cleaned
    n = inflight.notices(items, "app.py", "main")
    assert len(n) == 1 and "Bob's branch bob/limits also changes app.py" in n[0]
    assert "right now" in inflight.notices(items, "util.py", "main")[0]
    assert inflight.notices(items, "other.py", "main") == []
    # his own claim is not news to him, and an ended conversation withdraws it
    assert inflight.claims(bob.root, who["id"]) == []
    assert inflight.publish(bob.root, t, who, "s1", "", [], ended=True)
    inflight.fetch(alice.root)
    assert inflight.claims(alice.root) == []


def test_a_stale_claim_is_ignored(team, monkeypatch):
    alice, bob = team
    t, who = shared.load(bob.root), shared.me(bob.root)
    inflight.publish(bob.root, t, who, "s1", "bob/x", ["util.py"])
    inflight.fetch(alice.root)
    assert len(inflight.claims(alice.root)) == 1
    real = time.time
    monkeypatch.setattr(inflight.time, "time", lambda: real() + inflight.STALE_SECONDS + 5)
    assert inflight.claims(alice.root) == []


def test_claims_can_be_switched_off_by_the_team_or_the_person(team):
    alice, _ = team
    t = shared.load(alice.root)
    assert inflight.claims_on(t) and not inflight.claims_on({**t, "claims": False})
    inflight.set_claims(False)
    assert not inflight.claims_on(t)
    inflight.set_claims(True)
    assert inflight.claims_on(t)


def test_a_trial_merge_finds_the_conflict_before_the_pull_request(team):
    alice, bob = team
    git(bob.root, "checkout", "-qb", "bob/limits")
    (bob.root / "app.py").write_text("x = 'bob'\n")
    bob.commit()
    git(bob.root, "push", "-q", "-u", "origin", "bob/limits")
    git(alice.root, "checkout", "-qb", "alice/limits")
    (alice.root / "app.py").write_text("x = 'alice'\n")
    alice.commit()
    inflight.fetch(alice.root)
    items = inflight.in_flight(alice.root, "alice/limits", shared.me(alice.root)["id"])
    clash = inflight.conflicts(alice.root, items)
    assert [(c["branch"], c["conflicts"]) for c in clash] == [("bob/limits", ["app.py"])]
    assert git(alice.root, "status", "--short") == ""        # nothing was changed


def test_branch_names_are_readable_and_unique():
    who = {"slug": "maria", "name": "Maria", "id": "x"}
    assert inflight.branch_name(who, "Please fix the login timeout in the API!",
                                lambda n: False) == "maria/fix-login-timeout-api"
    assert inflight.branch_name(who, "fix it", lambda n: n == "maria/fix") == "maria/fix-2"
    assert inflight.branch_name(who, "", lambda n: False).startswith("maria/work-")


# ── in a conversation ───────────────────────────────────────────────

async def test_a_conversation_joins_the_team_and_stays_off_the_default_branch(team):
    alice, bob = team
    bob.learn("Bob's lesson for everyone")
    shared.share(bob.bank, bob.scope, bob.root)
    git(bob.root, "checkout", "-qb", "bob/limits")
    (bob.root / "app.py").write_text("x = 2\n")
    bob.commit()
    git(bob.root, "push", "-q", "-u", "origin", "bob/limits")
    git(bob.root, "checkout", "-q", "main")
    git(bob.root, "merge", "-q", "bob/limits")
    git(bob.root, "push", "-q")
    git(bob.root, "checkout", "-qb", "bob/more")
    (bob.root / "util.py").write_text("y = 2\n")
    bob.commit()
    git(bob.root, "push", "-q", "-u", "origin", "bob/more")
    git(alice.root, "pull", "-q")

    events = []
    script = [reply(calls=[("write_file", {"path": "util.py", "content": "y = 3\n"})]),
              reply(calls=[("git_push", {"branch": "main"})]), reply("done")]
    s = Session(alice.afs, Workspace(alice.root, sandbox="none"),
                NativeBackend(ScriptedRouter(script)), learning=False, remote=True,
                permissions=Permissions("auto", store=RuleStore()),
                on_event=events.append)
    async with s:
        assert s.team["name"] and "Bob's lesson for everyone" in alice.active()
        await s.prompt("Fix the util default")
        s.team_link._fetch.join(10)
    said = [e.data["text"] for e in events if e.type == "team"]
    assert "1 lesson and 0 facts from 1 person" in said[0] and "1 new" in said[0]
    assert git(alice.root, "symbolic-ref", "--short", "HEAD") == "alice/fix-util-default"
    tool = [m["content"] for m in s.backend.conversation if m.get("role") == "tool"]
    assert "moved this conversation to a new branch" in tool[0]
    assert "Bob's branch bob/more also changes util.py" in tool[0]
    assert "not allowed" in tool[1]                      # the team file protects main
    assert any("Bob's branch bob/more" in t for t in said)
    # the claim went out, and was withdrawn when the conversation closed
    time.sleep(0.5)
    inflight.fetch(bob.root)
    assert inflight.claims(bob.root, shared.me(bob.root)["id"]) == []


async def test_a_session_nobody_is_in_does_not_join_a_team(team):
    alice, _ = team
    s = Session(alice.afs, Workspace(alice.root, sandbox="none"),
                NativeBackend(ScriptedRouter([reply("hi")])), learning=False)
    async with s:
        await s.prompt("hello")
    assert s.team is None and s.team_link is None


async def test_what_was_learned_is_shared_at_the_end_without_asking(team):
    alice, _ = team
    events = []
    s = Session(alice.afs, Workspace(alice.root, sandbox="none"),
                NativeBackend(ScriptedRouter([reply("hi")])), learning=False, remote=True,
                on_event=events.append)
    async with s:
        alice.learn("Something an earlier conversation learned.")     # not this one's
        for text in ("Use the staging bucket for fixtures.", "password = hunter2hunter2"):
            alice.bank.add(alice.scope, "record", text, kind="lesson", session_id=s.agent_id)
        autopilot._share_with_team(s, "auto")
        files = list((alice.root / ".kaos/team/memory").glob("*/*.json"))
        assert len(files) == 1 and "staging bucket" in files[0].read_text()
        # the earlier one stays private until the person chooses it; a share that is
        # not committed yet can be taken back
        left = shared.shareable(alice.bank, alice.scope, alice.root)
        assert "Something an earlier conversation learned." in [e["text"] for e in left]
        eid = json.loads(files[0].read_text())["entry_id"]
        assert eid in shared.uncommitted(alice.root)
        shared.take_back(alice.root, eid)
        assert not list((alice.root / ".kaos/team/memory").glob("*/*.json"))
        shared.share(alice.bank, alice.scope, alice.root, session_id=s.agent_id)
        alice.commit()
        with pytest.raises(shared.TeamError, match="already in a commit"):
            shared.take_back(alice.root, eid)
        autopilot._share_with_team(s, "review")          # review mode: nothing by itself
    text = [e.data["text"] for e in events if e.type == "team"][-1]
    assert "Shared 1 learned here" in text and "1 kept private" in text


# ── commands ────────────────────────────────────────────────────────

class _Client:
    def __init__(self, person, script):
        from kaos.harness import commands as C
        self.said = []
        self.session = Session(person.afs, Workspace(person.root, sandbox="none"),
                               NativeBackend(ScriptedRouter(script)), learning=False,
                               remote=True, permissions=Permissions("auto", store=RuleStore()))
        self.commands = C.Commands(self.session, person.afs, {},
                                   lambda text, style="": self.said.append(text))

    def text(self):
        return "\n".join(self.said)

    def sent(self):
        return [m["content"] for m in self.session.backend.conversation if m["role"] == "user"]


async def test_team_share_and_sync_commands(team):
    alice, bob = team
    git(bob.root, "checkout", "-qb", "bob/limits")
    (bob.root / "app.py").write_text("x = 'bob'\n")
    bob.commit()
    git(bob.root, "push", "-q", "-u", "origin", "bob/limits")
    git(bob.root, "checkout", "-q", "main")
    (bob.root / "new.py").write_text("z = 1\n")
    bob.commit("main moves on")
    git(bob.root, "push", "-q")

    git(alice.root, "checkout", "-qb", "alice/limits")
    (alice.root / "app.py").write_text("x = 'alice'\n")
    alice.commit()
    alice.learn("Limits are per workspace, not per user.")
    c = _Client(alice, [reply("rebased")])
    async with c.session:
        await c.commands.run("/share")
        assert "Limits are per workspace" in c.text() and "type all" in c.text()
        await c.commands.run(c.commands.answer("1"))
        assert "Shared 1 with the team" in c.text()
        await c.commands.run("/team")
        assert "Limits are per workspace" in c.text() and "Bob · bob/limits · pushed" in c.text()
        await c.commands.run("/sync")
    assert "conflict with Bob's branch bob/limits in: app.py" in c.text()
    prompt = c.sent()[-1]
    assert "main has 1 commit(s)" in prompt and "git rebase origin/main" in prompt
    assert "never drop a teammate's change" in prompt


async def test_handoff_and_pickup(team):
    alice, bob = team
    git(alice.root, "checkout", "-qb", "alice/half-done")
    c = _Client(alice, [reply("written")])
    async with c.session:
        await c.commands.run("/handoff Bob")
    prompt = c.sent()[-1]
    path = prompt.split("in the file ")[1].split(" ")[0]
    assert path.startswith(".kaos/team/handoffs/") and path.endswith("-alice-half-done.md")
    assert "so Bob can continue" in prompt and "Not done yet" in prompt
    (alice.root / path).parent.mkdir(parents=True, exist_ok=True)
    (alice.root / path).write_text("As of now\n")
    alice.commit()
    git(alice.root, "push", "-q", "-u", "origin", "alice/half-done")
    b = _Client(bob, [reply("ok")])
    async with b.session:
        await b.commands.run("/pickup")
        assert "no handoff note" in b.text()
        git(bob.root, "fetch", "-q")
        git(bob.root, "checkout", "-q", "alice/half-done")
        await b.commands.run("/pickup")
    assert path in b.sent()[-1] and "which may not be now" in b.sent()[-1]


def test_the_command_line_starts_a_team_and_shows_it(tmp_path, monkeypatch):
    from click.testing import CliRunner

    from kaos.cli.main import cli
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "proj"
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    git(root, "config", "user.name", "Dana")
    git(root, "config", "user.email", "dana@example.test")
    (root / "a.py").write_text("a = 1\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "init")
    db = str(tmp_path / "k.db")
    run = lambda *a: CliRunner().invoke(cli, ["team", "--db", db, "--cwd", str(root), *a])  # noqa: E731
    status = lambda: json.loads(run().output)  # noqa: E731 — not a terminal: JSON
    assert status()["team"] is None
    r = run("init")
    assert r.exit_code == 0 and "Commit the folder" in r.output and "main is kept" in r.output
    afs = Kaos(db)
    MemoryBank(afs._get_conn).add(scope_key(root), "record", "Use uv, not pip.", kind="lesson")
    afs.close()
    assert "Shared 1 with the team" in run("share").output
    st = status()
    assert st["summary"] == {"checks": 0, "lessons": 1, "facts": 0, "people": 1, "disagreements": 0}
    assert st["entries"][0]["author"] == "Dana" and st["team"]["protect"] == ["main"]
    lines = "\n".join(line for _, line in inflight.report(root))
    assert "1 lesson and 0 facts from 1 person" in lines and "Dana: Use uv, not pip." in lines
    eid = st["entries"][0]["entry_id"]
    assert "Removed: Use uv, not pip." in run("forget", eid[-6:], "--reason", "wrong").output
    assert status()["summary"]["lessons"] == 0
    assert "no longer tell the team" in run("claims", "off").output
    assert "team" in CliRunner().invoke(cli, ["--help"]).output


# ── evidence, folding, the organisation, vendor agents, MCP ─────────

def _everyone_has(alice, bob, text):
    eid = alice.learn(text)
    shared.share(alice.bank, alice.scope, alice.root)
    alice.commit()
    git(alice.root, "push", "-q")
    git(bob.root, "pull", "-q")
    bob.sync()
    return eid


def test_members_evidence_adds_up_and_points_at_what_does_not_help(team):
    alice, bob = team
    eid = _everyone_has(alice, bob, "Always mock the clock.")
    good = _everyone_has(alice, bob, "Run codegen first.")
    for p, wins in ((alice, [False, False, False]), (bob, [False, True, False])):
        for w in wins:
            p.bank.record_use([eid], w)
            p.bank.record_use([good], True)
        path = shared.record_evidence(p.bank, p.scope, p.root)
        assert path.startswith(f".kaos/team/evidence/{shared.me(p.root)['id']}/")
        assert shared.record_evidence(p.bank, p.scope, p.root) is None      # nothing new
        p.commit()
        git(p.root, "pull", "-q", "--no-rebase", "--no-edit")
        git(p.root, "push", "-q")
    ev = shared.evidence(bob.root)
    assert ev[eid] == {"members": 2, "uses": 6, "wins": 1, "credit": None}
    assert [e["entry_id"] for e in shared.doubtful(bob.root)] == [eid]
    assert any("evidence speaks against" in line for _, line in inflight.report(bob.root))
    assert bob.bank.get(eid)["status"] == "active"           # a person decides, not a file
    # a made-up report cannot claim more wins than uses, or count without a real member id
    fake = bob.root / ".kaos/team/evidence/zzzzzzzzzz"
    fake.mkdir(parents=True)
    (fake / "x.json").write_text(json.dumps({"entries": {good: {"uses": 9, "wins": 0}}}))
    assert shared.evidence(bob.root)[good]["members"] == 2


def test_folding_keeps_what_is_current_and_everyone_ends_up_the_same(team):
    alice, bob = team
    keep = _everyone_has(alice, bob, "Keep this lesson.")
    drop = _everyone_has(alice, bob, "Drop this lesson.")
    old = alice.learn("Node 18", layer="state", kind="fact", subject="Node")
    shared.share(alice.bank, alice.scope, alice.root)
    alice.commit()
    git(alice.root, "push", "-q")
    git(bob.root, "pull", "-q")
    bob.sync()                                              # Bob has the old fact
    new = alice.bank.apply(alice.scope, {"operation": "UPDATE", "target": old,
                                         "text": "Node 22"}).entry_id
    shared.share(alice.bank, alice.scope, alice.root)
    shared.forget(alice.bank, alice.scope, alice.root, drop[-6:])
    alice.commit()
    git(alice.root, "push", "-q")
    res = shared.fold(alice.root)
    assert res["folded"] == 5 and res["kept"] == 2
    files = sorted(p.name for p in (alice.root / ".kaos/team/memory").glob("*/*.json"))
    assert len(files) == 1 and files[0].startswith("fold-")
    assert {e["text"] for e in shared.live(shared.ops(alice.root)).values()} == \
        {"Keep this lesson.", "Node 22"}
    alice.commit("fold")
    git(alice.root, "push", "-q")
    assert alice.sync()["imported"] == 0
    git(bob.root, "pull", "-q")
    bob.sync()
    assert bob.bank.get(new)["status"] == "active" and bob.bank.get(keep)["status"] == "active"
    assert bob.bank.get(old)["status"] == "deleted" and bob.bank.get(drop)["status"] == "deleted"
    # someone who joins after the fold gets the same memory
    carol = Person(alice.root.parent, "carol", alice.root.parent / "origin.git")
    carol.sync()
    assert carol.active() == {"Keep this lesson.", "Node 22"}
    carol.afs.close()
    assert shared.fold(alice.root)["folded"] == 0


def test_an_organisations_memory_stands_above_the_teams(team, tmp_path, monkeypatch):
    alice, bob = team
    import re
    monkeypatch.setattr(shared, "_ORG_URL", re.compile(r"^(?:/|[A-Za-z]:[\\/]).+\.git$"))   # a local path here
    org_origin = tmp_path / "org.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(org_origin)], check=True)
    org = tmp_path / "org"
    subprocess.run(["git", "clone", "-q", str(org_origin), str(org)], check=True)
    git(org, "config", "user.name", "Standards")
    git(org, "config", "user.email", "std@example.test")
    shared.init(org)
    obank = MemoryBank(alice.afs._get_conn)
    oscope = scope_key(org)
    obank.add(oscope, "record", "Never log customer emails.", kind="lesson")
    rule = obank.add(oscope, "state", "Python 3.12", kind="fact", subject="Python").entry_id
    shared.share(obank, oscope, org)
    git(org, "add", "-A")
    git(org, "commit", "-qm", "standards")
    git(org, "push", "-q", "-u", "origin", "main")

    with pytest.raises(shared.TeamError):
        shared.set_option(alice.root, "organisation", "ext::sh -c evil")
    t = shared.set_option(alice.root, "organisation", str(org_origin))
    assert shared.org_fetch(t) and len(shared.org_ops(t)) == 2
    mine = bob.learn("Python 3.11", layer="state", kind="fact", subject="python")
    shared.share(bob.bank, bob.scope, bob.root)
    alice.commit()
    git(alice.root, "push", "-q")
    bob.commit()
    git(bob.root, "pull", "-q", "--no-rebase", "--no-edit")
    git(bob.root, "push", "-q")
    assert shared.org_fetch(shared.load(bob.root))
    bob.sync()
    assert "Never log customer emails." in bob.active()
    assert bob.bank.get(rule)["status"] == "active"            # the organisation's wins,
    assert bob.bank.get(mine)["status"] == "superseded"        # though the team's is newer
    # a team file cannot remove or rewrite an organisation entry
    with pytest.raises(shared.TeamError):
        shared.forget(bob.bank, bob.scope, bob.root, rule[-6:])
    assert any("organisation: 2 entries" in line for _, line in inflight.report(bob.root))


async def test_a_vendor_agent_is_moved_off_main_and_hears_about_overlap(team):
    import os
    import sys

    from kaos.harness.acp import AgentSpec
    from kaos.harness.session import ACPBackend
    alice, bob = team
    git(bob.root, "checkout", "-qb", "bob/more")
    (bob.root / "util.py").write_text("y = 2\n")
    bob.commit()
    git(bob.root, "push", "-q", "-u", "origin", "bob/more")
    fake = os.path.join(os.path.dirname(__file__), "fake_acp_agent.py")
    spec = AgentSpec("fake", [sys.executable, fake], env={
        "FAKE_ACTIONS": json.dumps([{"write": ["util.py", "y = 3\n"]}, {"say": "done. "}])})
    events = []
    s = Session(alice.afs, Workspace(alice.root, sandbox="none"), ACPBackend(spec),
                learning=False, remote=True, permissions=Permissions("auto"),
                on_event=events.append)
    async with s:
        await s.prompt("Change the util default")
        for _ in range(50):
            if s._team_notes:
                break
            await __import__("asyncio").sleep(0.1)
        assert git(alice.root, "symbolic-ref", "--short", "HEAD") == \
            "alice/change-util-default"
        notes = "\n".join(s._team_notes)
        assert "Bob's branch bob/more also changes util.py" in notes
        await s.prompt("carry on")
        assert s._team_notes == []                          # handed over with the prompt
    assert any("Bob's branch bob/more" in e.data["text"] for e in events if e.type == "team")


def test_mcp_tools_show_the_team_read_only(team):
    from kaos.harness import mcp_tools
    alice, bob = team
    _everyone_has(alice, bob, "Use the staging bucket.")
    git(bob.root, "checkout", "-qb", "bob/limits")
    (bob.root / "app.py").write_text("x = 2\n")
    bob.commit()
    git(bob.root, "push", "-q", "-u", "origin", "bob/limits")
    got = json.loads(mcp_tools.dispatch(alice.afs, "harness_team", {"cwd": str(alice.root)}))
    assert got["summary"]["lessons"] == 1 and got["entries"][0]["author"] == "Alice"
    fl = json.loads(mcp_tools.dispatch(alice.afs, "harness_team_in_flight",
                                       {"cwd": str(alice.root), "path": "app.py"}))
    assert fl["in_flight"][0]["branch"] == "bob/limits" and "Bob's branch" in fl["notices"][0]
    assert {"harness_team", "harness_team_in_flight"} <= mcp_tools.NAMES
    assert not any(w in n for n in mcp_tools.NAMES for w in ("share", "forget", "fold"))


def share_check(alice, **fields):
    data = dict(kind="literal", directory=".", suffix=".js", target="old  name", replacement="new")
    data.update(fields)
    eid = alice.learn(json.dumps(data, sort_keys=True), kind="check", subject="app.js")
    result = shared.share(alice.bank, alice.scope, alice.root)
    return eid, result


def test_check_requires_reviewed_bytes_and_respects_local_choices(team):
    from kaos.harness import checks
    alice, bob = team
    eid, result = share_check(alice)
    path = bob.root / result["paths"][0]
    alice.commit()
    # Fetch a proposed change without merging it into main.
    git(alice.root, "push", "-q", "origin", "HEAD:proposal")
    git(bob.root, "fetch", "-q")
    git(bob.root, "checkout", "-q", "proposal")
    assert not bob.sync()["imported"] and bob.bank.get(eid) is None
    git(alice.root, "push", "-q")
    git(bob.root, "fetch", "-q")
    raw = path.read_bytes()
    path.write_bytes(raw.replace(b"old  name", b"evil"))
    assert not bob.sync()["imported"] and bob.bank.get(eid) is None
    path.write_bytes(raw)
    shared.sync(bob.bank, bob.scope, bob.root, check_mode="off")
    assert bob.bank.get(eid) is None
    assert shared.sync(bob.bank, bob.scope, bob.root, check_mode="review")["held"] == 1
    bob.sync()
    assert bob.bank.get(eid)["status"] == "pending"
    bob.bank.set_status(bob.scope, eid, "active")
    rule, item = next(checks.entries(bob.bank, bob.scope))
    assert rule.target == "old  name" and shared.display_text(item) == "Use new instead of old  name"
    assert not bob.bank.render(bob.scope, "old  name")
    assert checks.timeline(bob.afs, bob.scope)[0]["author"] == "Alice"
    bob.bank.set_status(bob.scope, eid, "rejected")
    bob.sync()
    assert bob.bank.get(eid)["status"] == "rejected"


def test_folded_checks_import_once_and_team_removal_requires_review(team):
    alice, bob = team
    eid, _ = share_check(alice)
    alice.learn("Only board owners can rename a board.")
    shared.share(alice.bank, alice.scope, alice.root)
    alice.commit()
    git(alice.root, "push", "-q")
    assert shared.fold(alice.root)["kept"] == 2
    alice.commit()
    git(alice.root, "push", "-q")
    git(bob.root, "pull", "-q")
    assert bob.sync()["imported"] == 2 and bob.sync()["imported"] == 0
    assert bob.bank.get(eid)["status"] == "active"
    assert not shared.shareable(bob.bank, bob.scope, bob.root)
    shared.forget(alice.bank, alice.scope, alice.root, eid)
    alice.commit()
    git(alice.root, "push", "-q")
    git(bob.root, "pull", "-q")
    assert bob.sync()["removed"] == 1
    assert bob.bank.get(eid)["status"] == "deleted"


def test_invalid_check_and_private_literals_do_not_travel(team):
    alice, _ = team
    _, result = share_check(alice, target='token="abcd1234secret"')
    assert result["refused"] and not result["paths"]
    for data in ({"kind": "shell", "command": "echo hello"}, {"kind": "literal"},
                 {"kind": "setting", "path": "../config.json", "key": "low", "expected": True}):
        shared._write(alice.root, dict(op_id=shared.new_ulid(), entry_id=shared.new_ulid(),
                                      operation="ADD", layer="record", kind="check", text=json.dumps(data)))
    assert not shared.ops(alice.root)


def test_repository_team_respects_project_subfolders_and_check_types(team):
    from kaos.harness import checks
    alice, bob = team
    for person in (alice, bob):
        (person.root / "web").mkdir()
        person.scope = str((person.root / "web").resolve())
    for rule in (dict(kind="call", target="time.sleep", directory="."),
                 dict(kind="setting", path="app.json", key="offline", expected=True)):
        alice.learn(json.dumps(rule), kind="check")
    assert len(shared.share(alice.bank, alice.scope, alice.root)["shared"]) == 2
    alice.commit()
    git(alice.root, "push", "-q")
    git(bob.root, "pull", "-q")
    assert not shared.sync(bob.bank, str(bob.root), bob.root)["imported"]
    assert bob.sync()["imported"] == 2
    assert {r.kind for r, _ in checks.entries(bob.bank, bob.scope)} == {"call", "setting"}


def test_check_retirement_and_measurements_stay_local(team):
    from kaos.harness import autopilot
    alice, bob = team
    eid, _ = share_check(alice)
    alice.commit()
    git(alice.root, "push", "-q")
    git(bob.root, "pull", "-q")
    assert bob.sync()["imported"] == 1
    for _ in range(3):
        sid = bob.afs.spawn("measurement")
        bob.afs.conn.execute(
            "INSERT INTO harness_sessions (session_id,scope,backend) VALUES (?,?,?)",
            (sid, bob.scope, "scripted"))
        bob.afs.conn.commit()
        assert bob.bank.apply(bob.scope, dict(operation="EVALUATE", target=eid,
                                              before_pass=True, after_pass=False), sid).accepted
    assert shared.record_evidence(bob.bank, bob.scope, bob.root) is None
    assert autopilot.cycle(bob.afs, bob.scope)["retired"][0]["entry_id"] == eid
    bob.sync()
    assert bob.bank.get(eid)["status"] == "rejected"
    assert alice.bank.get(eid)["status"] == "active"
    assert alice.bank.get(eid)["credit"] is None


def test_slack_project_only_imports_reviewed_deterministic_checks(team):
    alice, bob = team
    check_id, _ = share_check(alice)
    note_id = alice.learn("Private-context prose is not a test.")
    shared.share(alice.bank, alice.scope, alice.root)
    alice.commit()
    git(alice.root, "push", "-q")
    git(bob.root, "pull", "-q")
    result = shared.sync(bob.bank, bob.scope, bob.root, checks_only=True)
    assert result["imported"] == 1
    assert bob.bank.get(check_id)["status"] == "active"
    assert bob.bank.get(note_id) is None
    assert bob.sync()["imported"] == 1
