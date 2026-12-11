"""Sandbox hardening: git hooks and config stay read-only, credentials unreadable."""
import os
import subprocess

import pytest

from kaos.harness.workspace import (
    Workspace,
    _bwrap_args,
    _seatbelt_profile,
    git_guard_paths,
)

GIT_ID = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
          "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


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


@pytest.fixture
def fake_home(tmp_path, monkeypatch):
    """A home directory with credentials in it, so the real one is never read."""
    home = tmp_path / "home"
    for d in (".ssh", ".aws", ".gnupg", ".config/gh"):
        (home / d).mkdir(parents=True)
        (home / d / "key").write_text("TOP-SECRET\n")
    (home / ".netrc").write_text("TOP-SECRET\n")
    auth = tmp_path / "kaos-home" / "connector_auth"
    auth.mkdir(parents=True)
    (auth / "token.json").write_text("TOP-SECRET\n")
    (home / "notes.txt").write_text("fine to read\n")
    monkeypatch.setenv("HOME", str(home))
    return home


def sandboxed(repo) -> Workspace:
    ws = Workspace(repo)
    if ws.sandbox == "none":
        pytest.skip("no sandbox mechanism on this machine")
    return ws


def test_sandbox_denies_reading_credentials(repo, fake_home, tmp_path):
    ws = sandboxed(repo)
    auth = tmp_path / "kaos-home" / "connector_auth"
    for target in ("~/.ssh/key", "~/.aws/key", "~/.gnupg/key", "~/.config/gh/key",
                   "~/.netrc", f"{auth}/token.json"):
        r = ws.run(f"cat {target}")
        assert "TOP-SECRET" not in r.output, target
    assert "key" not in ws.run("ls ~/.ssh").output
    assert ws.run("cat ~/notes.txt").output.strip() == "fine to read"   # the rest still reads
    wrote = ws.run("echo x > ~/.ssh/authorized_keys")
    # Seatbelt refuses the write. bubblewrap puts an empty throwaway folder
    # over the real one, so the write lands there and is gone with the command
    # (first seen when CI ran on Linux, 2026-12-11). Either way it must never
    # reach the real folder.
    assert wrote.returncode != 0 or ws.sandbox == "bwrap"
    assert not (fake_home / ".ssh" / "authorized_keys").exists()


def test_sandbox_denies_git_hooks_and_config_but_git_still_works(repo, fake_home):
    ws = sandboxed(repo)
    config_before = (repo / ".git" / "config").read_text()
    for cmd in ("mkdir -p .git/hooks && echo 'echo pwned' > .git/hooks/pre-commit",
                "echo '[core]' >> .git/config",
                "git config core.hooksPath /tmp/evil",
                "git config alias.st '!echo pwned'"):
        assert ws.run(cmd).returncode != 0, cmd
    assert not (repo / ".git" / "hooks" / "pre-commit").exists()
    assert (repo / ".git" / "config").read_text() == config_before

    (repo / "a.txt").write_text("two\n")
    (repo / "b.txt").write_text("new\n")
    assert " M a.txt" in ws.run("git status --short").output
    assert "+two" in ws.run("git diff").output
    r = ws.run("git add -A && git commit -qm change && git checkout -q -b feature "
               "&& git stash list && git log --oneline", env=GIT_ID)
    assert r.returncode == 0, r.output
    assert "change" in r.output
    out = subprocess.run(["git", "-C", str(repo), "status", "--short"],
                         capture_output=True, text=True).stdout
    assert out == ""


def test_sandbox_guards_the_main_repository_from_a_worktree(repo, fake_home):
    ws = sandboxed(repo)
    wt = ws.worktree("cand")
    try:
        hooks = repo / ".git" / "hooks"
        assert wt.run(f"mkdir -p {hooks} && echo x > {hooks}/post-checkout").returncode != 0
        assert not (hooks / "post-checkout").exists()
        (wt.root / "a.txt").write_text("from the worktree\n")
        r = wt.run("git commit -qam wt && git log --oneline -1", env=GIT_ID)
        assert r.returncode == 0 and "wt" in r.output, r.output
    finally:
        ws.remove_worktree(wt)


def test_a_new_repository_inside_the_workspace_can_still_be_created(repo, fake_home):
    ws = sandboxed(repo)
    r = ws.run("git init -q sub && cd sub && echo x > f && git add f && git commit -qm first "
               "&& git log --oneline", env=GIT_ID)
    assert r.returncode == 0 and "first" in r.output, r.output


def test_sandbox_rules_name_hooks_config_and_credentials(repo, fake_home):
    ws = Workspace(repo, sandbox="none")
    writable = ws._writable_paths()
    real, home = os.path.realpath(repo), os.path.realpath(fake_home)
    guard = git_guard_paths(writable)
    assert f"{real}/.git/hooks" in guard and f"{real}/.git/config" in guard

    profile = _seatbelt_profile(writable, True)
    assert profile.index("(allow file-write*") < profile.index(f"{real}/.git/hooks")
    assert f'(deny file-read* file-write* (subpath "{home}/.ssh")' in profile

    (repo / ".git" / "hooks").mkdir(exist_ok=True)
    args = _bwrap_args(writable, False)
    triples = [tuple(args[i:i + 3]) for i in range(len(args))]
    assert ("--ro-bind", f"{real}/.git/hooks", f"{real}/.git/hooks") in triples
    assert ("--ro-bind", f"{real}/.git/config", f"{real}/.git/config") in triples
    assert ("--ro-bind", "/dev/null", f"{home}/.netrc") in triples
    for d in (".ssh", ".aws", ".gnupg", ".config/gh"):
        assert args[args.index(f"{home}/{d}") - 1] == "--tmpfs"
    # the guards come after the writable mounts, so they win
    assert args.index(f"{real}/.git/hooks") > args.index(real)
    assert args[-1] == "--unshare-net"
