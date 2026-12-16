"""A team space: members, projects and shared memory, between two people.

Alice and Bob each have their own KAOS home and database. The team space and
the code repository are bare repositories on disk; `gh` is never run."""
import json
import re
import subprocess

import pytest

from kaos import Kaos
from kaos.harness import inflight, projects, shared, teamspace
from kaos.harness.bank import MemoryBank
from kaos.harness.permissions import Permissions
from kaos.harness.session import NativeBackend, Session
from kaos.harness.workspace import Workspace, scope_key
from tests.test_harness_session import ScriptedRouter, reply


def git(cwd, *args) -> str:
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


class Person:
    def __init__(self, tmp, name, code_origin, monkeypatch):
        self.name, self.mp = name, monkeypatch
        self.home = tmp / f"{name}-home"
        self.repo = tmp / f"{name}-code"
        subprocess.run(["git", "clone", "-q", str(code_origin), str(self.repo)], check=True)
        git(self.repo, "config", "user.name", name.title())
        git(self.repo, "config", "user.email", f"{name}@example.test")
        self.papers = self.repo / "papers"
        self.here()
        self.afs = Kaos(str(tmp / f"{name}.db"))
        self.bank = MemoryBank(self.afs._get_conn)

    def here(self):
        """Everything after this runs as this person."""
        self.mp.setenv("KAOS_HOME", str(self.home))
        self.mp.setenv("GIT_AUTHOR_NAME", self.name.title())
        self.mp.setenv("GIT_COMMITTER_NAME", self.name.title())
        self.mp.setenv("GIT_AUTHOR_EMAIL", f"{self.name}@example.test")
        self.mp.setenv("GIT_COMMITTER_EMAIL", f"{self.name}@example.test")
        return self


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(teamspace, "_URL", re.compile(r"^(?:/|[A-Za-z]:[\\/]).+\.git$"))
    monkeypatch.setattr(teamspace, "github_login", lambda: None)
    # publish at once, so a test sees the push
    monkeypatch.setattr(teamspace, "publish_soon", lambda sp, msg: teamspace.publish(sp, msg))
    code = tmp_path / "code.git"
    space = tmp_path / "space.git"
    for bare in (code, space):
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    seed = tmp_path / "seed"
    subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True)
    (seed / "papers").mkdir()
    (seed / "papers" / "notes.md").write_text("notes\n")
    (seed / "app.py").write_text("x = 1\n")
    git(seed, "add", "-A")
    git(seed, "-c", "user.name=s", "-c", "user.email=s@s", "commit", "-qm", "init")
    git(seed, "remote", "add", "origin", str(code))
    git(seed, "push", "-q", "-u", "origin", "main")
    alice = Person(tmp_path, "alice", code, monkeypatch)
    bob = Person(tmp_path, "bob", code, monkeypatch)
    yield alice, bob, str(space)
    alice.afs.close()
    bob.afs.close()


def learn(p, folder, text, session=None):
    return p.bank.add(scope_key(folder), "record", text, kind="lesson",
                      session_id=session).entry_id


def test_the_folder_you_open_is_its_own_project(world):
    alice, _, _ = world
    alice.here()
    assert scope_key(alice.papers) == str(alice.repo.resolve())      # before: the repository
    p, created = projects.ensure(alice.papers)
    assert created and p["name"] == "papers" and scope_key(alice.papers) == p["scope"]
    assert scope_key(alice.repo) == str(alice.repo.resolve())        # the rest is unchanged
    assert projects.ensure(alice.papers / "sub")[0]["id"] == p["id"]  # inside it: same project
    whole, _ = projects.ensure(alice.repo)
    assert whole["id"] != p["id"] and projects.find(alice.papers)["id"] == p["id"]
    # grouping a folder, and splitting one off
    other = alice.repo.parent / "other"
    other.mkdir()
    projects.add_folder(p["id"], other)
    assert scope_key(other) == p["scope"]
    assert projects.split(alice.repo / "papers" / "sub" if (alice.papers / "sub").exists()
                          else alice.papers)["id"] == p["id"]
    assert projects.rename(p["id"], "  Research   papers ")["name"] == "Research papers"


def test_earlier_conversations_in_the_folder_come_with_the_new_project(world):
    alice, _, _ = world
    alice.here()
    old = scope_key(alice.papers)                       # the repository's scope
    for name, cwd in (("in", alice.papers), ("out", alice.repo)):
        sid = alice.afs.spawn(name, config={"cwd": str(cwd)})
        alice.afs.conn.execute("INSERT INTO harness_sessions (session_id, scope, backend) "
                               "VALUES (?,?,?)", (sid, old, "native"))
        alice.bank.add(old, "record", f"learned {name}", kind="lesson", session_id=sid)
    alice.afs.conn.commit()
    p, _ = projects.ensure(alice.papers)
    assert projects.adopt(alice.afs, p) == 1 and projects.adopt(alice.afs, p) == 0
    assert [e["text"] for e in alice.bank.entries(p["scope"])] == ["learned in"]
    assert [e["text"] for e in alice.bank.entries(old)] == ["learned out"]


def test_create_link_share_join_and_only_that_project_is_shared(world):
    alice, bob, space = world
    alice.here()
    sp = teamspace.create("Payments", space)
    assert [m["role"] for m in teamspace.members(sp)] == ["owner"]
    with pytest.raises(teamspace.SpaceError, match="already holds a team"):
        teamspace.create("Again", space)
    papers, _ = projects.ensure(alice.papers)
    whole, _ = projects.ensure(alice.repo)
    res = teamspace.link(sp, papers)
    assert res["new"] and res["recognised_by"].endswith("code")
    mem = shared.home(alice.papers)
    assert shared.in_space(mem) and shared.load(mem)["team_name"] == "Payments"
    assert shared.load(mem)["name"] == "papers"
    assert shared.home(alice.repo) == alice.repo.resolve()          # not a team's project

    learn(alice, alice.papers, "Cite the arXiv id, not the title.")
    learn(alice, alice.repo, "A lesson about the rest of the repository.")
    out = shared.share(alice.bank, scope_key(alice.papers), mem)
    assert [e["text"] for e in out["shared"]] == ["Cite the arXiv id, not the title."]
    with pytest.raises(shared.TeamError):
        shared.share(alice.bank, scope_key(alice.repo), shared.home(alice.repo))
    # it is committed and pushed to the team space, not to the code repository
    pushed = subprocess.run(["git", "-C", space, "log", "--format=%s", "main"],
                            capture_output=True, text=True).stdout
    assert "shared 1 from a conversation" in pushed
    assert git(alice.repo, "status", "--short") == ""

    bob.here()
    theirs = teamspace.join(space)
    assert theirs["team_id"] == sp["team_id"] and theirs["dir"] != sp["dir"]
    assert sorted(m["name"] for m in teamspace.members(theirs)) == ["Alice", "Bob"]
    assert teamspace.join(space)["team_id"] == sp["team_id"]         # again: no second copy
    # Bob opens the same folder of the same repository: recognised by itself
    bp, _ = projects.ensure(bob.papers)
    bmem = shared.home(bob.papers)
    assert shared.in_space(bmem) and projects.find(bob.papers)["team"]["key"] == res["key"]
    got = shared.sync(bob.bank, scope_key(bob.papers), bmem)
    assert got["imported"] == 1
    assert [e["text"] for e in bob.bank.entries(scope_key(bob.papers))] == \
        ["Cite the arXiv id, not the title."]
    projects.ensure(bob.repo)
    assert bob.bank.entries(scope_key(bob.repo)) == []               # nothing leaked across
    assert any("Team Payments · project papers" in line
               for _, line in inflight.report(bob.papers, bob.bank, scope_key(bob.papers)))

    # both share at once: neither push is lost
    learn(bob, bob.papers, "Bob's note on figures.")
    alice.here()
    learn(alice, alice.papers, "Alice's note on tables.")
    shared.share(alice.bank, scope_key(alice.papers), shared.home(alice.papers))
    bob.here()
    shared.share(bob.bank, scope_key(bob.papers), shared.home(bob.papers))
    alice.here()
    teamspace.pull(sp)
    shared.sync(alice.bank, scope_key(alice.papers), shared.home(alice.papers))
    assert {e["text"] for e in alice.bank.entries(scope_key(alice.papers))} >= \
        {"Bob's note on figures.", "Alice's note on tables."}
    # leaving unties the projects on this computer
    teamspace.leave(sp)
    assert teamspace.spaces() == [] and projects.find(alice.papers)["team"] is None


def test_invite_and_remove_use_github_only_after_the_caller_agreed(world, monkeypatch, tmp_path):
    alice, _, space = world
    alice.here()
    sp = teamspace.create("Payments", space)
    calls = []

    def fake_run(argv, cwd=None, timeout=60, stdin=None):
        if argv[0] == "gh":
            calls.append(argv)
            return 0, "{}"
        return real(argv, cwd, timeout, stdin)
    real = teamspace._run
    monkeypatch.setattr(teamspace, "_run", fake_run)
    monkeypatch.setattr(teamspace.shutil, "which", lambda n: "/usr/bin/" + n)
    hub = {**sp, "url": "https://github.com/acme/payments-kaos-team.git"}
    for bad in ("not a user!", "-rf", "a/b", ""):
        with pytest.raises(teamspace.SpaceError):
            teamspace.invite(hub, bad)
    res = teamspace.invite(hub, "@bob-dev")
    assert res["github"] and res["join"].startswith("kaos team join https://github.com/acme/")
    assert calls == [["gh", "api", "-X", "PUT",
                      "repos/acme/payments-kaos-team/collaborators/bob-dev",
                      "-f", "permission=push"]]
    rows = teamspace.members(sp)
    assert [(m["github"], m["role"], m["joined_at"]) for m in rows][1] == ("bob-dev", "member", None)
    with pytest.raises(teamspace.SpaceError, match="already on the team"):
        teamspace.invite(hub, "bob-dev")
    assert teamspace.remove(hub, "bob-dev")["github"]
    assert calls[-1][:4] == ["gh", "api", "-X", "DELETE"]
    with pytest.raises(teamspace.SpaceError, match="at least one owner"):
        teamspace.remove(hub, "Alice")
    # without a GitHub repository the list is still kept, and the person is told
    plain = teamspace.invite(sp, "carol")
    assert plain["github"] is False and "carol" in [m["github"] for m in teamspace.members(sp)]


def test_remote_addresses_are_compared_without_protocol_or_sign_in(tmp_path):
    seen = set()
    for url in ("https://github.com/Acme/App.git", "git@github.com:acme/app.git",
                "ssh://git@github.com/acme/app", "https://token@github.com/acme/app.git"):
        r = tmp_path / str(len(seen) + len(url))
        subprocess.run(["git", "init", "-q", str(r)], check=True)
        git(r, "remote", "add", "origin", url)
        seen.add(teamspace._remote(r))
    assert seen == {("github.com/acme/app", "")}


async def test_a_conversation_in_a_team_project_shares_only_its_own_and_pushes(world):
    alice, bob, space = world
    alice.here()
    sp = teamspace.create("Payments", space)
    papers, _ = projects.ensure(alice.papers)
    teamspace.link(sp, papers)
    learn(alice, alice.papers, "An older lesson, never shared.")
    events = []
    s = Session(alice.afs, Workspace(alice.papers, sandbox="none"),
                NativeBackend(ScriptedRouter([reply("hi")])), learning=False, remote=True,
                permissions=Permissions("auto"), on_event=events.append)
    async with s:
        assert s.team["team_name"] == "Payments" and s.scope == papers["scope"]
        await s.prompt("hello")
        learn(alice, alice.papers, "Figures go in figures/.", session=s.agent_id)
        from kaos.harness import autopilot
        autopilot._share_with_team(s, "auto")
    said = [e.data["text"] for e in events if e.type == "team"]
    assert any(t.startswith("Team Payments") for t in said)
    files = list((shared.home(alice.papers) / "memory").glob("*/*.json"))
    assert len(files) == 1 and json.loads(files[0].read_text())["text"] == "Figures go in figures/."
    bob.here()
    teamspace.join(space)
    projects.ensure(bob.papers)
    shared.sync(bob.bank, scope_key(bob.papers), shared.home(bob.papers))
    assert [e["text"] for e in bob.bank.entries(scope_key(bob.papers))] == \
        ["Figures go in figures/."]


def test_the_command_line_walks_through_a_team(world):
    from click.testing import CliRunner

    from kaos.cli.main import cli
    alice, bob, space = world
    alice.here()
    run = lambda who, *a: CliRunner().invoke(cli, a, catch_exceptions=False)  # noqa: E731
    r = run(alice, "team", "create", "Payments", "--url", space)
    assert r.exit_code == 0 and "is ready" in r.output
    r = run(alice, "team", "--cwd", str(alice.papers), "link")
    assert r.exit_code == 0 and "is now a project of team Payments" in r.output
    assert json.loads(run(alice, "--json", "project", "--cwd", str(alice.papers)).output
                      )["project"]["name"] == "papers"
    r = run(alice, "team", "invite", "carol", "--yes")
    assert "kaos team join " + space in r.output
    members = json.loads(run(alice, "--json", "team", "members").output)["members"]
    assert [m["github"] for m in members] == [None, "carol"]
    st = json.loads(run(alice, "--json", "team", "--cwd", str(alice.papers)).output)
    assert st["team"]["team_name"] == "Payments" and st["teams"][0]["projects"] == ["papers"]
    bob.here()
    assert "You are on team" in run(bob, "team", "join", space).output
    assert run(bob, "team", "remove", "nobody", "--yes").exit_code != 0


def test_a_team_can_live_in_an_organisation_the_person_belongs_to(world, monkeypatch):
    alice, _, space = world
    alice.here()
    calls = []

    def fake_run(argv, cwd=None, timeout=60, stdin=None):
        if argv[:3] == ["gh", "api", "user/orgs"]:
            return 0, "acme\nopen-tools\n"
        if argv[0] == "gh":
            calls.append(argv)
            return 1, "stopped here by the test"
        return real(argv, cwd, timeout, stdin)
    real = teamspace._run
    monkeypatch.setattr(teamspace, "_run", fake_run)
    monkeypatch.setattr(teamspace, "github_login", lambda: "alice-gh")
    assert teamspace.owners() == [{"login": "alice-gh", "kind": "you"},
                                  {"login": "acme", "kind": "organisation"},
                                  {"login": "open-tools", "kind": "organisation"}]
    with pytest.raises(teamspace.SpaceError, match="cannot create repositories for 'evil-corp'"):
        teamspace.create("Payments", owner="evil-corp")
    assert calls == []                                   # nothing was asked of GitHub
    with pytest.raises(teamspace.SpaceError, match="did not create acme/payments-kaos-team"):
        teamspace.create("Payments", owner="acme")
    assert calls[0][:5] == ["gh", "repo", "create", "acme/payments-kaos-team", "--private"]
    with pytest.raises(teamspace.SpaceError, match="alice-gh/payments-kaos-team"):
        teamspace.create("Payments")                     # no owner named: the person's own
    monkeypatch.setattr(teamspace, "github_login", lambda: None)
    assert teamspace.owners() == []


async def test_existing_team_member_receives_a_new_check_before_the_first_edit(world):
    from kaos.harness import autopilot, checks
    from tests.test_regression_checks import Editor

    alice, bob, space = world
    alice.here()
    sp = teamspace.create("Research", space)
    teamspace.link(sp, projects.ensure(alice.papers)[0])
    bob.here()
    teamspace.join(space)
    projects.ensure(bob.papers)
    assert not shared.ops(shared.home(bob.papers))
    alice.here()
    async with Session(alice.afs, Workspace(alice.papers, sandbox="none"),
                       Editor({"notes.md": "citations"}), remote=True,
                       permissions=Permissions("auto")) as first:
        await first.prompt("Replace `notes` with `citations`.")
        assert first.checked_correction
        await autopilot.wrap_up(first, {})
        assert shared.summary(shared.home(alice.papers))["checks"] == 1
    bob.here()
    assert not shared.ops(shared.home(bob.papers))  # no manual sync
    editor = Editor({"index.md": "new notes"}, {"index.md": "new citations"})
    async with Session(bob.afs, Workspace(bob.papers, sandbox="none"), editor,
                       remote=True, permissions=Permissions("auto")) as second:
        assert len(list(checks.entries(second.bank, second.scope))) == 1
        await second.prompt("Draft the index.")
        assert "citations" not in editor.prompts[0] and "citations" in editor.prompts[1]
        row = checks.timeline(bob.afs, second.scope)[0]
        assert row["recent"][0]["fixed"]
        assert not shared.shareable(second.bank, second.scope, shared.home(bob.papers))
    assert not list(checks.entries(bob.bank, scope_key(bob.repo)))


async def test_reviewed_retirement_stops_next_session_repair_without_prompting(world):
    """The writer withdrew an old term restriction. The next editor may use it."""
    from kaos.harness import checks
    from tests.test_regression_checks import Editor

    alice, bob, space = world
    alice.here()
    sp = teamspace.create("Notes", space)
    teamspace.link(sp, projects.ensure(alice.papers)[0])
    mem = shared.home(alice.papers)
    scope = scope_key(alice.papers)
    rule = checks.Literal("literal", ".", ".md", "appendix", "supplement")
    eid = alice.bank.add(scope, "record", checks.canonical(rule), kind="check").entry_id
    assert len(shared.share(alice.bank, scope, mem)["shared"]) == 1

    bob.here()
    teamspace.join(space)
    projects.ensure(bob.papers)
    bmem = shared.home(bob.papers)
    bscope = scope_key(bob.papers)
    assert shared.sync(bob.bank, bscope, bmem)["imported"] == 1
    alice.here()
    shared.forget(alice.bank, scope, mem, eid)

    bob.here()
    assert bob.bank.get(eid)["status"] == "active"
    editor = Editor({"summary.md": "See the appendix."})
    async with Session(bob.afs, Workspace(bob.papers, sandbox="none"), editor,
                       remote=True, permissions=Permissions("auto")) as session:
        assert bob.bank.get(eid)["status"] == "deleted"
        await session.prompt("Summarize the paper.")
        assert len(editor.prompts) == 1
        assert "supplement" not in editor.prompts[0]
        assert (bob.papers / "summary.md").read_text() == "See the appendix."
