"""Push, pull and GitHub with the person's own sign-in.

Nothing here touches the internet: the remote is a bare repository on disk and
`gh` is a script the test puts on PATH."""
import os
import stat
import subprocess

import pytest

from kaos.harness import remote
from kaos.harness.permissions import Permissions, RuleStore, call_key
from kaos.harness.remote import RemoteTools
from kaos.harness.session import NativeBackend, Session, tool_kind
from kaos.harness.tools import WorkspaceTools, build_registry
from kaos.harness.workspace import Workspace, WorkspaceError
from tests.test_harness_session import ScriptedRouter, reply


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "kaos-home"))
    for k, v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@t"),
                 ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@t")):
        monkeypatch.setenv(k, v)


def git(cwd, *args) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    root = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    (root / "a.txt").write_text("one\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "init")
    git(root, "remote", "add", "origin", str(bare))
    git(root, "push", "-q", "-u", "origin", "main")
    return root


@pytest.fixture
def afs(tmp_path):
    from kaos import Kaos
    k = Kaos(str(tmp_path / "k.db"))
    yield k
    k.close()


def test_push_sets_the_upstream_and_pull_brings_commits_back(repo, tmp_path):
    t = RemoteTools(Workspace(repo, sandbox="none"))
    git(repo, "checkout", "-qb", "fix/a")
    (repo / "a.txt").write_text("two\n")
    git(repo, "commit", "-qam", "two")
    out = t.git_push()
    assert "[pushed fix/a to origin]" in out
    assert git(repo, "rev-parse", "--abbrev-ref", "@{upstream}") == "origin/fix/a"
    # somebody else pushes to the same branch
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", "-b", "fix/a", str(tmp_path / "origin.git"),
                    str(other)], check=True)
    (other / "b.txt").write_text("theirs\n")
    git(other, "add", "-A")
    git(other, "commit", "-qm", "theirs")
    git(other, "push", "-q")
    assert "nothing new" not in t.git_fetch()
    t.git_pull()
    assert (repo / "b.txt").read_text() == "theirs\n"
    # a push the remote refuses says what to do next
    (other / "b.txt").write_text("theirs 2\n")
    git(other, "commit", "-qam", "theirs 2")
    git(other, "push", "-q")
    (repo / "a.txt").write_text("three\n")
    git(repo, "commit", "-qam", "three")
    refused = t.git_push()
    assert "[not pushed" in refused and "git_pull" in refused
    assert "diverged" in t.git_pull() or "rebase=true" in t.git_pull()
    t.git_pull(rebase=True)
    assert "[pushed" in t.git_push()


def test_push_and_remote_refuse_what_is_not_a_plain_name_or_url(repo):
    t = RemoteTools(Workspace(repo, sandbox="none"))
    for bad in ("--force", "-u", "a b"):
        with pytest.raises(WorkspaceError):
            t.git_push(branch=bad)
    with pytest.raises(WorkspaceError, match="no remote named 'upstream'"):
        t.git_push(remote="upstream")
    assert "origin" in t.git_remote()
    for bad in ("ext::sh -c 'touch /tmp/x'", "/some/local/path", "--upload-pack=x",
                "file:///etc"):
        with pytest.raises(WorkspaceError):
            t.git_remote("evil", bad)
    assert "now points at" in t.git_remote("upstream", "https://github.com/o/r.git")
    assert "now points at" in t.git_remote("upstream", "git@github.com:o/r2.git")
    assert git(repo, "remote", "get-url", "upstream") == "git@github.com:o/r2.git"
    git(repo, "checkout", "-q", "--detach")
    with pytest.raises(WorkspaceError, match="detached"):
        t.git_push()


def test_network_off_means_no_remote_calls(repo):
    t = RemoteTools(Workspace(repo, sandbox="none", network=False))
    for call in (t.git_push, t.git_pull, t.git_fetch):
        with pytest.raises(WorkspaceError, match="network"):
            call()


def test_gh_arguments_are_checked_before_anything_runs():
    ok = RemoteTools.check_gh
    assert ok(["gh", "pr", "view", "12"]) == ["pr", "view", "12"]
    assert ok(["pr", "create", "--title", "T", "--body", "B", "--draft"])
    assert ok(["api", "repos/o/r/pulls/1/comments", "--jq", ".[].body"])
    for bad in (["auth", "token"], ["secret", "set", "X"], ["ssh-key", "add", "k"],
                ["repo", "delete", "o/r"], ["gist", "create", "a.txt"], ["alias", "set"],
                ["extension", "install", "x"], ["config", "set", "editor", "x"],
                ["pr", "create", "--title", "T", "--body-file", "/etc/passwd"],
                ["pr", "create", "--title", "T", "-F", "x"],
                ["issue", "create", "--title", "T", "--body-file=/etc/passwd"],
                ["pr", "view", "--web"], ["pr", "create"],
                ["api", "-X", "DELETE", "repos/o/r"], ["api", "repos/o/r", "-f", "a=b"],
                ["api", "repos/o/r", "--input", "x"], ["api"], "pr view", []):
        with pytest.raises(WorkspaceError):
            ok(bad)


def test_kinds_subjects_and_titles():
    assert tool_kind("github", {"args": ["pr", "view", "3"]}) == "read"
    assert tool_kind("github", {"args": ["pr", "create", "--title", "x"]}) == "execute"
    assert tool_kind("github", {"args": ["api", "user"]}) == "read"
    assert tool_kind("github", {"args": ["secret", "list"]}) == "execute"   # unknown: not a read
    assert tool_kind("git_fetch", {}) == "read" and tool_kind("git_push", {}) == "execute"
    assert tool_kind("git_remote", {}) == "read"
    assert tool_kind("git_remote", {"name": "o", "url": "https://x/y"}) == "execute"
    assert call_key("git_push", "execute", {"branch": "main"}) == ("git", "push main")
    assert call_key("github", "execute", {"args": ["pr", "create", "--title", "x"]}) == \
        ("github", "pr create")
    assert "outside the sandbox" in remote.title("git_push", {"branch": "fix/a"})
    assert remote.title("github", {"args": ["pr", "merge", "3"]}).startswith("gh pr merge 3")


def fake_gh(tmp_path, monkeypatch, body="echo \"gh $*\""):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    gh = bindir / "gh"
    gh.write_text(f"#!/bin/sh\n{body}\n")
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")


def test_github_runs_gh_with_exact_arguments(repo, tmp_path, monkeypatch):
    fake_gh(tmp_path, monkeypatch, 'for a in "$@"; do echo "[$a]"; done')
    t = RemoteTools(Workspace(repo, sandbox="none"))
    out = t.github(["pr", "create", "--title", "a; rm -rf $HOME `x`", "--body", "two words"])
    assert out.splitlines() == ["[pr]", "[create]", "[--title]", "[a; rm -rf $HOME `x`]",
                                "[--body]", "[two words]"]
    fake_gh(tmp_path, monkeypatch, 'echo "To get started with GitHub CLI, please run:  '
                                   'gh auth login" >&2; exit 4')
    out = t.github(["pr", "list"])
    assert "exited with 4" in out and "gh auth login" in out and "Tell them" in out


def test_github_says_how_to_install_gh(repo, tmp_path, monkeypatch):
    monkeypatch.setattr(remote.shutil, "which", lambda _: None)
    out = RemoteTools(Workspace(repo, sandbox="none")).github(["pr", "list"])
    assert "cli.github.com" in out


def test_only_a_conversation_with_a_person_gets_the_remote_tools(repo, afs):
    ws = Workspace(repo, sandbox="none")
    plain = [t["function"]["name"] for t in build_registry(afs, ws).list_tools()]
    assert not remote.REMOTE_TOOLS & set(plain)
    full = [t["function"]["name"] for t in build_registry(afs, ws, remote=True).list_tools()]
    assert remote.REMOTE_TOOLS <= set(full)


def test_file_tools_do_not_write_git_hooks_or_config(repo):
    ws = Workspace(repo, sandbox="none")
    t = WorkspaceTools(ws)
    for path in (".git/hooks/pre-push", ".git/config"):
        with pytest.raises(WorkspaceError, match="hooks or config"):
            t.write_file(path, "#!/bin/sh\ntouch /tmp/x\n")
    t.write_file("src/config", "fine")


async def _run(afs, repo, script, mode, answers=None, remote_on=True):
    asked = []

    async def ask(req):
        asked.append(req)
        return (answers or [True]).pop(0) if answers else True

    s = Session(afs, Workspace(repo, sandbox="none"), NativeBackend(ScriptedRouter(script)),
                permissions=Permissions(mode, ask=ask, store=RuleStore()), learning=False,
                remote=remote_on)
    async with s:
        await s.prompt("go")
    return s, asked


async def test_a_push_asks_in_plain_words_and_always_saves_a_git_rule(repo, afs):
    git(repo, "checkout", "-qb", "fix/b")
    (repo / "a.txt").write_text("b\n")
    git(repo, "commit", "-qam", "b")
    script = [reply(calls=[("git_push", {})]), reply("pushed")]
    s, asked = await _run(afs, repo, script, "ask", answers=["always"])
    assert len(asked) == 1 and asked[0]["remember"] == "git:push*"
    assert "outside the sandbox" in asked[0]["title"]
    assert git(repo, "rev-parse", "--abbrev-ref", "@{upstream}") == "origin/fix/b"
    assert "git:push*" in s.permissions.rules()["allow"]


async def test_plan_mode_reads_github_and_refuses_changes(repo, afs, tmp_path, monkeypatch):
    fake_gh(tmp_path, monkeypatch)
    script = [reply(calls=[("github", {"args": ["pr", "list"]})]),
              reply(calls=[("github", {"args": ["pr", "merge", "3"]})]),
              reply(calls=[("git_push", {})]), reply("done")]
    s, asked = await _run(afs, repo, script, "plan")
    results = [m["content"] for m in s.backend.conversation if m.get("role") == "tool"]
    assert results[0].startswith("gh pr list")
    assert "plan mode" in results[1] and "plan mode" in results[2]
    assert asked == []


async def test_a_deny_rule_protects_one_branch(repo, afs):
    store = RuleStore()
    ws = Workspace(repo, sandbox="none")
    store.add(ws.scope, "deny", "git:push main")
    # no branch named: the rule is matched against the branch that is checked out
    script = [reply(calls=[("git_push", {})]),
              reply(calls=[("bash", {"command": "git checkout -qb fix/c"})]),
              reply(calls=[("git_push", {})]), reply("ok")]
    s = Session(afs, ws, NativeBackend(ScriptedRouter(script)),
                permissions=Permissions("auto", store=store), learning=False, remote=True)
    async with s:
        await s.prompt("go")
    out = [m["content"] for m in s.backend.conversation if m.get("role") == "tool"]
    assert "not allowed" in out[0] and "[pushed fix/c to origin]" in out[2]


async def test_without_a_person_the_model_has_no_push_tool(repo, afs):
    script = [reply(calls=[("git_push", {})]), reply("done")]
    s, _ = await _run(afs, repo, script, "auto", remote_on=False)
    out = [m["content"] for m in s.backend.conversation if m.get("role") == "tool"][0]
    assert "rror" in out and "pushed" not in out
