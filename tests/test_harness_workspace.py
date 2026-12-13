"""Workspace: containment, sandboxed shell, snapshots, worktrees, tools."""
import os
import subprocess

import pytest

from kaos.harness.tools import WorkspaceTools, build_registry
from kaos.harness.workspace import Workspace, WorkspaceError, scope_key


@pytest.fixture(autouse=True)
def _kaos_home(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "kaos-home"))


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.txt").write_text("one\n")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run("git add -A && git -c user.name=t -c user.email=t@t commit -qm init",
                   shell=True, cwd=root, check=True)
    return root


def test_paths_cannot_escape(repo):
    ws = Workspace(repo, sandbox="none")
    with pytest.raises(WorkspaceError):
        ws.resolve("../outside.txt")
    with pytest.raises(WorkspaceError):
        ws.resolve("/etc/passwd")
    assert ws.resolve("sub/new.txt").parent == ws.root / "sub"


def test_symlink_escape_is_refused(repo, tmp_path):
    outside = tmp_path / "secret.txt"
    outside.write_text("s")
    os.symlink(outside, repo / "link.txt")
    with pytest.raises(WorkspaceError):
        Workspace(repo, sandbox="none").read_text("link.txt")


def test_snapshot_diff_restore(repo):
    ws = Workspace(repo, sandbox="none")
    snap = ws.snapshot("before")
    ws.write_text("a.txt", "two\n")
    ws.write_text("new/b.txt", "b\n")
    assert sorted(ws.changed_files(snap)) == ["a.txt", "new/b.txt"]
    assert "+two" in ws.diff(snap)
    ws.restore(snap)
    assert (repo / "a.txt").read_text() == "one\n"
    assert not (repo / "new").exists()
    # the project's own git state is untouched by the shadow repository
    out = subprocess.run(["git", "status", "--short"], cwd=repo, capture_output=True, text=True)
    assert out.stdout.strip() == ""


def test_run_reports_exit_code_and_pipefail(repo):
    ws = Workspace(repo, sandbox="none")
    assert ws.run("echo hi").output.strip() == "hi"
    assert ws.run("false | cat").returncode == 0
    assert ws.run("false | cat", pipefail=True).returncode != 0
    assert ws.run("sleep 5", timeout=1).timed_out


def test_sandbox_blocks_writes_outside(repo, tmp_path):
    ws = Workspace(repo)
    if ws.sandbox == "none":
        pytest.skip("no sandbox mechanism on this machine")
    target = os.path.expanduser("~/.kaos_sandbox_probe_should_not_exist")
    r = ws.run(f"echo x > {target}; echo inside > ok.txt")
    assert not os.path.exists(target)
    assert (repo / "ok.txt").read_text().strip() == "inside"
    assert r.sandbox == ws.sandbox


def test_strict_refuses_without_sandbox(repo):
    with pytest.raises(WorkspaceError):
        Workspace(repo, sandbox="none", strict=True)


def test_worktree_carries_uncommitted_work_and_is_isolated(repo):
    ws = Workspace(repo, sandbox="none")
    (repo / "a.txt").write_text("dirty\n")
    (repo / "untracked.txt").write_text("u\n")
    wt = ws.worktree("cand")
    try:
        assert (wt.root / "a.txt").read_text() == "dirty\n"
        assert (wt.root / "untracked.txt").exists()
        wt.write_text("a.txt", "candidate\n")
        assert (repo / "a.txt").read_text() == "dirty\n"
        assert wt.scope == ws.scope == scope_key(repo)
    finally:
        ws.remove_worktree(wt)
    assert not wt.root.exists()


def test_apply_patch_roundtrip(repo):
    ws = Workspace(repo, sandbox="none")
    wt = ws.worktree("p")
    try:
        snap = wt.snapshot("s")
        wt.write_text("a.txt", "patched\n")
        wt.write_text("c.txt", "c\n")
        patch = wt.diff(snap, binary=True)
    finally:
        ws.remove_worktree(wt)
    ws.apply_patch(patch)
    assert (repo / "a.txt").read_text() == "patched\n"
    assert (repo / "c.txt").read_text() == "c\n"


def test_tools_edit_grep_glob(repo):
    t = WorkspaceTools(Workspace(repo, sandbox="none"))
    t.write_file("src/m.py", "def f():\n    return 1\n\ndef g():\n    return 1\n")
    assert "src/m.py" in t.glob("**/*.py")
    assert "src/m.py:1:" in t.grep(r"def f")
    with pytest.raises(WorkspaceError):          # ambiguous
        t.edit_file("src/m.py", "return 1", "return 2")
    with pytest.raises(WorkspaceError):          # missing
        t.edit_file("src/m.py", "nope", "x")
    t.edit_file("src/m.py", "def f():\n    return 1", "def f():\n    return 2")
    assert "return 2" in t.read_file("src/m.py")
    assert "     2\t    return 2" in t.read_file("src/m.py")
    assert t.bash("cat src/m.py | head -1").strip() == "def f():"


def test_registry_has_only_workspace_tools(repo, tmp_path):
    from kaos import Kaos
    afs = Kaos(str(tmp_path / "k.db"))
    reg = build_registry(afs, Workspace(repo, sandbox="none"))
    names = {t["function"]["name"] for t in reg.list_tools()}
    assert {"read_file", "glob", "grep", "write_file", "edit_file", "bash"} <= names
    # none of the VFS-only tools or the unsandboxed shell (the full list is
    # pinned in test_harness_tools.py)
    assert not any(n.startswith("fs_") or n == "shell_exec" for n in names)
    afs.close()


def test_writes_are_mirrored_to_the_journal(repo, tmp_path):
    from kaos import Kaos
    afs = Kaos(str(tmp_path / "k.db"))
    aid = afs.spawn("w")
    ws = Workspace(repo, afs, aid, sandbox="none")
    ws.write_text("x/y.txt", "hello")
    assert afs.read(aid, "/x/y.txt") == b"hello"
    ws.run("true")
    types = [e["event_type"] for e in afs.events.get_events(aid, limit=50)]
    assert "command" in types
    afs.close()


def test_worker_patch_preserves_exact_line_endings(repo):
    ws = Workspace(repo, sandbox="none")
    wt = ws.worktree("endings")
    data = {"short.txt": "ok", "windows.txt": "a\r\nb\r\n", "unix.txt": "one\ntwo\n"}
    try:
        snap = wt.snapshot("before edits")
        for name, text in data.items():
            wt.write_text(name, text)
        patch = wt.diff(snap, binary=True)
    finally:
        ws.remove_worktree(wt)
    ws.apply_patch(patch)
    for name, text in data.items():
        assert (repo / name).read_bytes() == text.encode()
