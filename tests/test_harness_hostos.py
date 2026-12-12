"""The Windows choices, checked on whatever machine runs the tests.

Nothing here starts a Windows program. ``hostos.is_windows`` and the program
lookup are replaced, and the tests look at the exact argument list, creation
flags and kill command that would be used. What this proves is what KAOS
*asks* Windows to do, not that Windows does it.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys

import pytest

from kaos.harness import hostos
from kaos.harness.permissions import (command_pattern, is_readonly_command, matches)
from kaos.harness.workspace import Workspace, WorkspaceError

NEW_GROUP, NO_WINDOW, DETACHED = 0x200, 0x08000000, 0x8


def fake_windows(monkeypatch, programs: dict[str, str] | None = None, files=()):
    """Make hostos answer as it would on Windows with these programs on PATH."""
    programs = {k.lower(): v for k, v in (programs or {}).items()}
    monkeypatch.setattr(hostos, "is_windows", lambda: True)
    monkeypatch.setattr(hostos, "which",
                        lambda name: programs.get(str(name).lower())
                        or (name if name in programs.values() else None))
    real_isfile = os.path.isfile
    monkeypatch.setattr(hostos.os.path, "isfile",
                        lambda p: p in files or (p not in files and real_isfile(p)
                                                 and not str(p).lower().endswith(".exe")))
    for var in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData", "SystemRoot", "WINDIR"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.delenv(hostos.SHELL_ENV, raising=False)


# ── the shell ────────────────────────────────────────────────────────

def test_posix_shell_is_unchanged(monkeypatch):
    monkeypatch.setattr(hostos, "is_windows", lambda: False)
    kind, program = hostos.shell()
    assert (kind, program) in (("bash", "/bin/bash"), ("sh", "/bin/sh"))
    assert hostos.shell_argv("echo hi") == [program, "-c", "echo hi"]
    if kind == "bash":
        assert hostos.shell_argv("a | b", pipefail=True) == \
            ["/bin/bash", "-c", "set -o pipefail; a | b"]
    assert hostos.shell_description() == ""
    assert hostos.spawn_kwargs() == {"start_new_session": True}
    assert hostos.resolve_argv(["git", "status"]) == ["git", "status"]


def test_windows_uses_pwsh_when_it_is_installed(monkeypatch):
    fake_windows(monkeypatch, {"pwsh": r"C:\Program Files\PowerShell\7\pwsh.exe",
                               "powershell": r"C:\Windows\System32\powershell.exe"})
    argv = hostos.shell_argv("Get-ChildItem")
    assert argv[:4] == [r"C:\Program Files\PowerShell\7\pwsh.exe", "-NoProfile",
                        "-NonInteractive", "-Command"]
    assert len(argv) == 5
    lines = argv[4].split("\n")
    assert lines[1] == "Get-ChildItem"                     # the command, untouched
    assert "exit $LASTEXITCODE" in lines[2]                # the real exit code comes back
    assert hostos.shell()[0] == "pwsh" and hostos.is_powershell()
    assert "PowerShell 7" in hostos.shell_description()


def test_windows_falls_back_to_windows_powershell(monkeypatch):
    fake_windows(monkeypatch, {"powershell": r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"})
    argv = hostos.shell_argv("dir")
    assert argv[0].endswith("powershell.exe")
    assert argv[1:4] == ["-NoProfile", "-NonInteractive", "-Command"]
    said = hostos.shell_description()
    assert "Windows PowerShell 5.1" in said and "not bash" in said and "&&" in said


def test_windows_with_nothing_on_path_still_names_powershell(monkeypatch):
    fake_windows(monkeypatch, {})
    assert hostos.shell_argv("dir")[:4] == ["powershell.exe", "-NoProfile",
                                           "-NonInteractive", "-Command"]


def test_pipefail_on_powershell_checks_the_last_program_too(monkeypatch):
    fake_windows(monkeypatch, {"pwsh": "pwsh.exe"})
    plain = hostos.shell_argv("pytest | Select-Object -Last 5")[4].split("\n")[2]
    strict = hostos.shell_argv("pytest | Select-Object -Last 5", pipefail=True)[4].split("\n")[2]
    assert strict.startswith(plain) and strict != plain
    assert strict.endswith("if ($LASTEXITCODE) { exit $LASTEXITCODE }")


def test_git_bash_only_when_the_person_asks_and_it_is_there(monkeypatch):
    bash = os.path.join(r"C:\Program Files\Git", "bin", "bash.exe")
    git = os.path.join(r"C:\Program Files\Git", "cmd", "git.exe")
    fake_windows(monkeypatch, {"pwsh": "pwsh.exe", "git": git}, files={bash})
    assert hostos.shell()[0] == "pwsh"                     # found, but nobody asked
    monkeypatch.setenv(hostos.SHELL_ENV, "bash")
    assert hostos.shell() == ("bash", bash)
    assert hostos.shell_argv("ls -la", pipefail=True) == \
        [bash, "-c", "set -o pipefail; ls -la"]
    assert "Git Bash" in hostos.shell_description()
    assert not hostos.is_powershell()


def test_asking_for_bash_without_git_bash_stays_on_powershell(monkeypatch):
    # the only bash.exe is WSL's launcher: that is not Git Bash
    fake_windows(monkeypatch, {"pwsh": "pwsh.exe",
                               "bash": r"C:\Windows\System32\bash.exe"})
    monkeypatch.setenv(hostos.SHELL_ENV, "bash")
    assert hostos.find_git_bash() is None
    assert hostos.shell()[0] == "pwsh"


def test_configure_takes_harness_shell_and_the_environment_wins(monkeypatch):
    # Restore the original environment even if the variable was absent.
    monkeypatch.setenv(hostos.SHELL_ENV, "")
    monkeypatch.delenv(hostos.SHELL_ENV)
    hostos.configure({"harness": {"shell": "Bash"}})
    assert hostos.shell_preference() == "bash"
    hostos.configure({"harness": {"shell": "powershell"}})   # already set: kept
    assert hostos.shell_preference() == "bash"
    monkeypatch.delenv(hostos.SHELL_ENV)
    hostos.configure({})
    hostos.configure(None)
    assert hostos.shell_preference() == ""


# ── programs ─────────────────────────────────────────────────────────

def test_resolve_argv_finds_the_cmd_shim(monkeypatch):
    fake_windows(monkeypatch, {"npx": r"C:\nodejs\npx.cmd", "git": r"C:\Git\cmd\git.exe"})
    assert hostos.resolve_argv(["npx", "-y", "@x/agent"]) == [r"C:\nodejs\npx.cmd", "-y", "@x/agent"]
    assert hostos.resolve_argv(["git", "commit", "-m", 'say "hi" & more']) == \
        [r"C:\Git\cmd\git.exe", "commit", "-m", 'say "hi" & more']     # a real .exe: any text
    assert hostos.resolve_argv(["nothere", "x"]) == ["nothere", "x"]


@pytest.mark.parametrize("bad", ['a"b', "50%", "a&b", "a|b", "a>b", "a^b", "x\ny", "!x!"])
def test_a_batch_file_never_gets_text_cmd_would_read_as_syntax(monkeypatch, bad):
    fake_windows(monkeypatch, {"codex": r"C:\npm\codex.cmd"})
    with pytest.raises(hostos.UnsafeBatchArgument):
        hostos.resolve_argv(["codex", "exec", bad])
    # a command line the person wrote themselves is passed as written
    assert hostos.resolve_argv(["codex", "exec", bad], strict=False)[2] == bad


# ── processes ────────────────────────────────────────────────────────

def test_windows_spawn_flags(monkeypatch):
    fake_windows(monkeypatch)
    assert hostos.spawn_kwargs() == {"creationflags": NEW_GROUP | NO_WINDOW}
    assert hostos.spawn_kwargs(detached=True) == {"creationflags": DETACHED | NEW_GROUP}
    assert "start_new_session" not in hostos.spawn_kwargs()


def test_windows_kill_command(monkeypatch):
    fake_windows(monkeypatch)
    assert hostos.kill_tree_argv(4321) == ["taskkill", "/T", "/F", "/PID", "4321"]
    exe = os.path.join(r"C:\Windows", "System32", "taskkill.exe")
    fake_windows(monkeypatch, files={exe})
    monkeypatch.setenv("SystemRoot", r"C:\Windows")
    assert hostos.kill_tree_argv(7) == [exe, "/T", "/F", "/PID", "7"]


def test_signal_tree_on_windows_runs_taskkill_and_never_killpg(monkeypatch):
    fake_windows(monkeypatch)
    calls = []

    def fake_run(argv, **kw):
        calls.append((argv, kw))
        return subprocess.CompletedProcess(argv, 0, b"", b"")
    monkeypatch.setattr(hostos.subprocess, "run", fake_run)
    if hasattr(os, "killpg"):
        monkeypatch.setattr(hostos.os, "killpg",
                            lambda *a: pytest.fail("killpg must not be used on Windows"))
    assert hostos.signal_tree(99) is True
    assert hostos.signal_tree(99, force=True) is True
    assert [c[0] for c in calls] == [["taskkill", "/T", "/F", "/PID", "99"]] * 2
    assert calls[0][1]["creationflags"] == NO_WINDOW

    monkeypatch.setattr(hostos.subprocess, "run",
                        lambda argv, **kw: subprocess.CompletedProcess(argv, 128, b"", b""))
    assert hostos.signal_tree(99) is False                  # the caller falls back

    def missing(argv, **kw):
        raise FileNotFoundError("taskkill")
    monkeypatch.setattr(hostos.subprocess, "run", missing)
    assert hostos.signal_tree(99) is False                  # and it never raises


@pytest.mark.skipif(os.name == "nt", reason="process groups and killpg are POSIX")
def test_signal_tree_on_posix_signals_the_group(monkeypatch):
    import signal
    sent = []
    monkeypatch.setattr(hostos.os, "killpg", lambda pid, sig: sent.append((pid, sig)))
    assert hostos.signal_tree(5) and hostos.signal_tree(5, force=True)
    assert sent == [(5, signal.SIGTERM), (5, signal.SIGKILL)]

    def gone(pid, sig):
        raise ProcessLookupError
    monkeypatch.setattr(hostos.os, "killpg", gone)
    assert hostos.signal_tree(5) is False


# ── files ────────────────────────────────────────────────────────────

def test_owner_only_is_not_claimed_on_windows(monkeypatch, tmp_path):
    f = tmp_path / "secret.json"
    f.write_text("{}")
    fake_windows(monkeypatch)
    monkeypatch.setattr(hostos.os, "chmod",
                        lambda *a, **k: pytest.fail("chmod means nothing on Windows"))
    assert hostos.restrict_to_owner(f) is False
    assert hostos.restrict_to_owner(tmp_path, directory=True) is False


@pytest.mark.skipif(os.name == "nt", reason="file modes are POSIX")
def test_owner_only_on_posix(tmp_path):
    f = tmp_path / "secret.json"
    f.write_text("{}")
    assert hostos.restrict_to_owner(f) is True
    assert oct(f.stat().st_mode & 0o777) == "0o600"
    assert hostos.restrict_to_owner(tmp_path / "missing") is False      # never raises


def test_names_windows_reads_as_another_file():
    for odd in ("config::$DATA", "config.", "config ", "hooks:x", "a.txt:stream"):
        assert hostos.odd_windows_name(odd), odd
    for fine in ("config", ".git", ".gitignore", "a.b.c", "..", "."):
        assert not hostos.odd_windows_name(fine), fine


def test_same_or_inside():
    base = os.path.join(os.sep, "r", ".git", "hooks")
    assert hostos.same_or_inside(base, base)
    assert hostos.same_or_inside(os.path.join(base, "pre-push"), base)
    assert not hostos.same_or_inside(base + "-old", base)


# ── the workspace on a pretend Windows ───────────────────────────────

def test_workspace_refuses_names_that_alias_another_file_on_windows(tmp_path, monkeypatch):
    ws = Workspace(tmp_path, sandbox="none")
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(hostos, "is_windows", lambda: True)
    for sneaky in (".git/config::$DATA", ".git/config.", ".git::$INDEX_ALLOCATION/config",
                   "notes.txt:hidden"):
        with pytest.raises(WorkspaceError):
            ws.write_text(sneaky, "x")
    assert ws.write_text("src/ok.txt", "x") == 1
    with pytest.raises(WorkspaceError):
        ws.write_text(".git/config", "x")                   # the guard itself still holds
    with pytest.raises(WorkspaceError):
        ws.write_text(".git/hooks/pre-push", "x")


def test_rel_uses_forward_slashes(tmp_path):
    ws = Workspace(tmp_path, sandbox="none")
    (tmp_path / "a" / "b").mkdir(parents=True)
    assert ws.rel(tmp_path / "a" / "b" / "c.txt") == "a/b/c.txt"
    assert ws.rel(".") == "."


def test_workspace_commands_on_windows_go_through_powershell_with_the_flags(
        tmp_path, monkeypatch):
    """What Popen is handed for a foreground and a background command."""
    ws = Workspace(tmp_path, sandbox="none")
    fake_windows(monkeypatch, {"pwsh": "pwsh.exe"})
    seen = []

    class Stop(Exception):
        pass

    def fake_popen(argv, **kw):
        seen.append((argv, kw))
        raise Stop
    monkeypatch.setattr("kaos.harness.workspace.subprocess.Popen", fake_popen)
    with pytest.raises(Stop):
        ws.run("Get-ChildItem")
    with pytest.raises(Stop):
        ws.start_background("npm run dev")
    for argv, kw in seen:
        assert argv[:4] == ["pwsh.exe", "-NoProfile", "-NonInteractive", "-Command"]
        assert kw["creationflags"] == NEW_GROUP | NO_WINDOW
        assert "start_new_session" not in kw
        assert kw["stdin"] == subprocess.DEVNULL            # nothing can stop to ask
    assert "Get-ChildItem" in seen[0][0][4] and "npm run dev" in seen[1][0][4]


def test_run_argv_skips_the_shell_under_powershell(tmp_path, monkeypatch):
    ws = Workspace(tmp_path, sandbox="none")
    fake_windows(monkeypatch, {"pwsh": "pwsh.exe", "git": r"C:\Git\cmd\git.exe"})
    seen = []

    def fake_execute(argv, command, timeout, workdir, env, sandbox):
        seen.append(argv)
        return "ran"
    monkeypatch.setattr(ws, "_execute", fake_execute)
    msg = "it's \"quoted\" $(rm -rf x) `n & more"
    assert ws.run_argv(["git", "commit", "-m", msg]) == "ran"
    assert seen == [[r"C:\Git\cmd\git.exe", "commit", "-m", msg]]     # no shell, no quoting


@pytest.mark.skipif(os.name == "nt", reason="runs a real POSIX shell")
def test_run_argv_on_posix_runs_through_the_shell_as_before(tmp_path):
    ws = Workspace(tmp_path, sandbox="none")
    r = ws.run_argv(["printf", "%s|", "a b", "it's"])
    assert r.returncode == 0 and r.output == "a b|it's|"


def test_run_direct_resolves_gh_and_git_on_windows(tmp_path, monkeypatch):
    ws = Workspace(tmp_path, sandbox="none")
    fake_windows(monkeypatch, {"gh": r"C:\gh\gh.exe"})
    seen = []
    monkeypatch.setattr(ws, "_execute", lambda argv, *a: seen.append(argv) or "ran")
    assert ws.run_direct(["gh", "pr", "create", "--title", "a & b"]) == "ran"
    assert seen == [[r"C:\gh\gh.exe", "pr", "create", "--title", "a & b"]]


def test_kill_tree_on_windows_uses_taskkill(monkeypatch):
    from kaos.harness import workspace
    fake_windows(monkeypatch)
    calls = []
    monkeypatch.setattr(hostos.subprocess, "run",
                        lambda argv, **kw: calls.append(argv)
                        or subprocess.CompletedProcess(argv, 0, b"", b""))

    class Proc:
        pid, returncode, killed = 4242, None, False

        def poll(self):
            return None

        def wait(self, timeout=None):
            self.returncode = 1
            return 1

        def kill(self):
            self.killed = True
    p = Proc()
    monkeypatch.setattr(workspace, "_exited", lambda proc: True)
    workspace._kill_tree(p, grace=0.01)
    assert calls and all(c == ["taskkill", "/T", "/F", "/PID", "4242"] for c in calls)
    assert not p.killed

    # taskkill fails: the leader at least is killed
    monkeypatch.setattr(hostos.subprocess, "run",
                        lambda argv, **kw: subprocess.CompletedProcess(argv, 1, b"", b""))
    q = Proc()
    workspace._signal_tree(q, 15)
    assert q.killed

    # a process already collected is never signalled (its pid may be someone else's)
    done = Proc()
    done.returncode = 0
    monkeypatch.setattr(hostos, "signal_tree", lambda *a, **k: pytest.fail("signalled"))
    workspace._signal_tree(done, 15)


# ── no sandbox on Windows, and nothing pretends otherwise ────────────

def test_windows_has_no_sandbox(monkeypatch, tmp_path):
    from kaos.harness import workspace
    monkeypatch.setattr(workspace.platform, "system", lambda: "Windows")
    monkeypatch.setattr(workspace.shutil, "which", lambda name: f"C:\\fake\\{name}.exe")
    assert workspace.detect_sandbox() == "none"
    monkeypatch.setattr(hostos, "is_windows", lambda: True)
    ws = Workspace(tmp_path)
    assert ws.sandbox == "none"
    with pytest.raises(WorkspaceError, match="Windows has neither"):
        Workspace(tmp_path, strict=True)


def test_background_credit_stays_off_on_windows(monkeypatch, tmp_path):
    from kaos.harness import autopilot, workspace
    monkeypatch.setattr(workspace.platform, "system", lambda: "Windows")
    monkeypatch.setattr(hostos, "is_windows", lambda: True)
    ws = Workspace(tmp_path)
    for agent in ("native", "native:claude:sonnet", "claude", "codex"):
        why = autopilot.unconfined_reason(agent, ws, {})
        assert why and "no sandbox on Windows" in why

    config = {"harness": {"learning": "auto", "auto": {"credit_per_day": 5}}}
    out = asyncio.run(autopilot.credit_job(None, ws, "native", config))
    assert out["ran"] is False and "Windows" in out["why"]


def test_bash_tool_tells_the_model_its_shell(monkeypatch, tmp_path):
    from kaos.harness.tools import tool_definitions
    ws = Workspace(tmp_path, sandbox="none")

    def described():
        return next(t for t in tool_definitions(ws) if t.name == "bash").description
    before = described()
    fake_windows(monkeypatch, {"powershell": "powershell.exe"})
    said = described()
    assert "sandbox: none" in said
    assert "Windows PowerShell 5.1" in said and "not bash" in said
    if sys.platform != "win32":
        assert "PowerShell" not in before


# ── permissions under PowerShell ─────────────────────────────────────

READS = ["Get-ChildItem", "ls -Recurse", "dir src", "Get-Content README.md",
         "cat a.txt | Select-String foo", "gc a.txt | sort | select -First 5",
         "git status", "git log --oneline | Select-Object -First 3", "pwd",
         "Test-Path x.txt", "Get-Content a.txt 2>$null", "git diff 2>&1",
         "LS", "ls.exe"]

NOT_READS = [
    "Remove-Item x", "rm x", "del x", "Set-Content a.txt hi", "ls | Out-File x.txt",
    "ls > x.txt", "echo (Remove-Item x)", "ls | ForEach-Object { Remove-Item $_ }",
    "ls | % { rm $_ }", "echo $(rm x)", "& rm x", "& { rm x }", "echo $x.Delete()",
    "cat a.txt | iex", "Invoke-Expression 'rm x'", "Start-Process calc",
    ".\\ls.exe", "C:\\tools\\cat.exe a", "./cat a", "echo hi `\n; rm x",
    "ls; rm x", "ls && rm x", "ls | tee x.txt", "Get-ChildItem | Remove-Item",
    "powershell -Command rm x", "cmd /c del x", "git push", "git commit -m x",
    "head a.txt", "unknown-thing", "env", "find . -name x",
]


@pytest.mark.parametrize("line", READS)
def test_powershell_lines_that_only_read(line):
    assert is_readonly_command(line, shell="powershell")
    assert is_readonly_command(line, shell="pwsh")


@pytest.mark.parametrize("line", NOT_READS)
def test_powershell_lines_that_are_not_read_only(line):
    assert not is_readonly_command(line, shell="powershell")
    assert not is_readonly_command(line, shell="pwsh")


def test_plan_mode_follows_the_machines_shell(monkeypatch):
    fake_windows(monkeypatch, {"pwsh": "pwsh.exe"})
    assert is_readonly_command("Get-ChildItem")
    assert not is_readonly_command("echo (Remove-Item x)")
    assert not is_readonly_command("head a.txt")            # not a PowerShell command
    monkeypatch.setattr(hostos, "is_windows", lambda: False)
    assert is_readonly_command("head a.txt")
    assert not is_readonly_command("Get-ChildItem")


def test_env_with_a_command_is_not_read_only():
    assert is_readonly_command("env", shell="bash")
    assert not is_readonly_command("env rm -rf x", shell="bash")
    assert not is_readonly_command("env FOO=1 make install", shell="bash")


def test_allow_rules_do_not_generalise_powershell_code(monkeypatch):
    fake_windows(monkeypatch, {"pwsh": "pwsh.exe"})
    rules = ["bash:git status*", "bash:Get-ChildItem*"]
    assert matches("bash", "git status -sb", rules)
    assert matches("bash", "Get-ChildItem src; git status", rules)
    # each of these would run something else inside an allowed command
    for line in ("git status (Remove-Item x)", "git status $(rm x)",
                 "Get-ChildItem | ForEach-Object { rm $_ }", "git status & rm x",
                 "Get-ChildItem $x.Delete()", "git status `\n; rm x"):
        assert not matches("bash", line, rules), line
        assert command_pattern(line) == line.strip()        # "always" saves the exact line
    assert command_pattern("git status -sb") == "git status*"
    assert command_pattern(".\\build.ps1 -Fast") == ".\\build.ps1*"
    assert matches("bash", "git status (Remove-Item x)", ["bash:git status (Remove-Item x)"])


# ── the callers ──────────────────────────────────────────────────────

def test_acp_agent_starts_from_the_resolved_shim_with_windows_flags(monkeypatch, tmp_path):
    from kaos.harness.acp import ACPClient, ACPError, AgentSpec
    fake_windows(monkeypatch, {"npx": r"C:\nodejs\npx.cmd"})
    seen = {}

    async def fake_exec(*argv, **kw):
        seen["argv"], seen["kw"] = list(argv), kw
        raise FileNotFoundError
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    spec = AgentSpec("claude", ["npx", "-y", "@agentclientprotocol/claude-agent-acp"])
    assert spec.available()
    with pytest.raises(ACPError):
        asyncio.run(ACPClient(spec, str(tmp_path)).start())
    assert seen["argv"] == [r"C:\nodejs\npx.cmd", "-y", "@agentclientprotocol/claude-agent-acp"]
    assert seen["kw"]["creationflags"] == NEW_GROUP | NO_WINDOW
    assert "start_new_session" not in seen["kw"]


def test_acp_close_ends_the_tree_with_taskkill(monkeypatch, tmp_path):
    from kaos.harness.acp import ACPClient, AgentSpec
    fake_windows(monkeypatch)
    sent = []
    monkeypatch.setattr(hostos, "signal_tree",
                        lambda pid, force=False: sent.append((pid, force)) or True)

    class Proc:
        pid, returncode, stdin = 77, None, None

        async def wait(self):
            await asyncio.sleep(30)

    async def go():
        c = ACPClient(AgentSpec("x", ["x"]), str(tmp_path))
        c.proc = Proc()
        real_wait_for = asyncio.wait_for

        async def quick(aw, timeout):
            return await real_wait_for(aw, 0.01)
        monkeypatch.setattr(asyncio, "wait_for", quick)
        await c.close()
    asyncio.run(go())
    assert sent == [(77, False), (77, True)]


def test_cli_model_spawn_and_kill_on_windows(monkeypatch):
    from kaos.router import cli_models
    fake_windows(monkeypatch, {"codex": r"C:\npm\codex.cmd"})
    monkeypatch.setattr(cli_models.shutil, "which", lambda name: r"C:\npm\codex.cmd")
    seen = {}

    class Proc:
        pid, returncode = 31, None

        async def communicate(self, data):
            raise asyncio.TimeoutError

    async def fake_exec(*argv, **kw):
        seen["argv"], seen["kw"] = list(argv), kw
        return Proc()
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    killed = []
    monkeypatch.setattr(hostos, "signal_tree",
                        lambda pid, force=False: killed.append((pid, force)) or True)
    provider = cli_models.CodexCLIProvider()
    with pytest.raises(TimeoutError):
        asyncio.run(provider.chat("default", [{"role": "user", "content": "hi"}]))
    assert seen["argv"][0] == r"C:\npm\codex.cmd" and seen["argv"][1] == "exec"
    assert seen["kw"]["creationflags"] == NEW_GROUP | NO_WINDOW
    assert "start_new_session" not in seen["kw"]
    assert killed == [(31, True)]


def test_detached_autopilot_flags_on_windows(monkeypatch, tmp_path):
    from kaos.harness import autopilot
    fake_windows(monkeypatch)
    monkeypatch.delenv("KAOS_NO_BACKGROUND", raising=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("KAOS_HOME", str(tmp_path))
    seen = {}
    monkeypatch.setattr(autopilot.subprocess, "Popen",
                        lambda cmd, **kw: seen.update(cmd=cmd, kw=kw))
    assert autopilot.spawn_background(str(tmp_path), "native", "kaos.db") is True
    assert seen["kw"]["creationflags"] == DETACHED | NEW_GROUP
    assert "start_new_session" not in seen["kw"]
    assert seen["cmd"][0] == sys.executable


def test_git_helpers_get_no_console_on_windows(monkeypatch, tmp_path):
    from kaos.harness import inflight, shared
    fake_windows(monkeypatch)
    seen = []

    def fake_run(argv, **kw):
        seen.append(kw)
        empty = "" if kw.get("text") else b""
        return subprocess.CompletedProcess(argv, 0, empty, empty)
    monkeypatch.setattr(inflight.subprocess, "run", fake_run)
    inflight._git(tmp_path, "mktree", stdin="100644 blob abc\tclaim.json\n")
    assert seen[0]["input"] == b"100644 blob abc\tclaim.json\n"
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    shared.org_fetch({"organisation": "https://example.invalid/org.git"})
    assert len(seen) == 2
    for kw in seen:
        assert kw["creationflags"] == NEW_GROUP | NO_WINDOW
        assert "start_new_session" not in kw


def test_saving_rules_and_sign_ins_never_calls_chmod_on_windows(monkeypatch, tmp_path):
    from kaos.harness import connectors
    from kaos.harness.permissions import RuleStore
    monkeypatch.setenv("KAOS_HOME", str(tmp_path))
    monkeypatch.setattr(hostos, "is_windows", lambda: True)
    monkeypatch.setattr(os, "chmod", lambda *a, **k: pytest.fail("chmod on Windows"))
    store = RuleStore()
    store.add("proj", "allow", "bash:git status*")
    assert store.get("proj")["allow"] == ["bash:git status*"]
    connectors._write_user({"connectors": {}, "projects": {}})
    assert connectors._user_path().exists()


def test_deny_all_applies_to_complex_invocations(monkeypatch):
    from kaos.harness.permissions import denied
    fake_windows(monkeypatch, {"pwsh": "pwsh.exe"})
    command = '& "C:/Program Files/Python/python.exe" -m unittest'
    assert denied("bash", command, ["bash:*"])
    assert not matches("bash", command, ["bash:*"])
    assert denied("bash", "git status && npm test", ["bash:npm*"])
    assert not denied("bash", "git status", ["bash:npm*"])
