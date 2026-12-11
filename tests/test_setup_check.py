"""First-run setup: what is looked for, and that nothing installs unasked."""
import sys

import pytest

from kaos import setup_check as sc


def which_with(*have):
    return lambda name: f"/usr/bin/{name}" if name in have else None


def test_checks_report_what_is_here_and_how_to_get_the_rest(monkeypatch):
    monkeypatch.setattr(sc, "_version", lambda p: "v1")
    monkeypatch.setattr(sc, "_platform", lambda: "macos")
    rows = {r["key"]: r for r in sc.checks(which_with("git", "brew", "npm"))}
    assert rows["git"]["found"] and rows["git"]["version"] == "v1"
    assert rows["gh"]["install"]["argv"] == ["brew", "install", "gh"]
    assert rows["claude"]["install"]["argv"] == ["npm", "install", "-g",
                                                 "@anthropic-ai/claude-code"]
    assert "bwrap" not in rows                         # Linux only
    assert sc.summary(list(rows.values()))["ready"] is False      # no agent yet
    rows = sc.checks(which_with("git", "codex"))
    assert sc.summary(rows) == {"ready": True, "missing_required": [], "has_model": True}
    assert sc.summary(sc.checks(which_with("claude")))["missing_required"] == ["Git"]


@pytest.mark.parametrize("plat,have,key,argv0,admin", [
    ("windows", ("winget",), "git", "winget", False),
    ("linux", ("apt-get",), "bwrap", "sudo", True),
    ("linux", ("pacman",), "gh", "sudo", True),
    ("macos", (), "git", "xcode-select", False),
])
def test_install_commands_per_system(monkeypatch, plat, have, key, argv0, admin):
    monkeypatch.setattr(sc, "_platform", lambda: plat)
    item = next(i for i in sc.ITEMS if i["key"] == key)
    cmd = sc.install_command(item, which_with(*have))
    assert cmd["argv"][0] == argv0 and cmd["admin"] is admin


def test_no_manager_means_no_command_and_admin_commands_are_never_run(monkeypatch):
    ran = []
    monkeypatch.setattr(sc.subprocess, "run", lambda *a, **k: ran.append(a))
    monkeypatch.setattr(sc, "_platform", lambda: "linux")
    assert sc.install_command(sc.ITEMS[1], which_with()) is None
    res = sc.install("gh", which_with("apt-get"))
    assert not res["ok"] and "run it yourself" in res["output"] and ran == []
    assert not sc.install("nope")["ok"] and ran == []
    assert not sc.install("claude", which_with())["ok"] and ran == []       # no npm


def test_install_runs_the_fixed_command_and_reports(monkeypatch):
    calls = []

    class R:
        returncode, stdout, stderr = 0, "done", ""
    monkeypatch.setattr(sc, "_platform", lambda: "macos")
    monkeypatch.setattr(sc.subprocess, "run", lambda argv, **k: calls.append(argv) or R())
    have = {"brew"}
    which = lambda n: "/x/" + n if n in have else None     # noqa: E731
    res = sc.install("gh", which)
    assert calls == [["brew", "install", "gh"]] and not res["ok"]    # still not on PATH
    have.add("gh")
    assert sc.install("gh", which)["ok"]                             # found afterwards

def test_link_cli_only_for_a_packaged_app(monkeypatch, tmp_path):
    assert sc.link_cli()["ok"] is False                   # running from source
    app = tmp_path / "KAOS.app/Contents/MacOS"
    app.mkdir(parents=True)
    (app / "kaos").write_text("#!/bin/sh\n")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(app / "kaos-app"))
    monkeypatch.setattr(sc.Path, "home", classmethod(lambda cls: tmp_path / "home"))
    if sc.os.name == "nt":
        return
    res = sc.link_cli()
    link = tmp_path / "home/.local/bin/kaos"
    assert res["ok"] and link.resolve() == (app / "kaos").resolve()
    assert sc.link_cli()["ok"]                            # again: nothing to change
    link.unlink()
    link.write_text("someone else's program")
    assert sc.link_cli()["ok"] is False and link.read_text() == "someone else's program"


def test_gui_path_gains_the_usual_tool_folders(monkeypatch, tmp_path):
    if sc.os.name == "nt":
        return
    tools = tmp_path / "tools"
    tools.mkdir()

    class R:
        stdout = f"noise\n__KAOS__/usr/bin:{tools}"
    monkeypatch.setattr(sc.subprocess, "run", lambda *a, **k: R())
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    sc.fix_gui_path()
    assert str(tools) in sc.os.environ["PATH"].split(":")
    assert sc.os.environ["PATH"].startswith("/usr/bin:/bin")


def test_setup_command_and_app_endpoint(tmp_path, monkeypatch):
    import json

    from click.testing import CliRunner

    from kaos.cli.main import cli
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    r = CliRunner().invoke(cli, ["--json", "doctor", "fix", "--check"])
    data = json.loads(r.output)
    assert {c["key"] for c in data["checks"]} >= {"git", "gh", "claude", "codex", "gemini"}
    assert "ready" in data
    src = open("kaos/ui/static/desk.html", encoding="utf-8").read()
    assert "drawSetup" in src and "innerHTML" not in src
