"""Try-the-core commands (spawn / write / cp / files), `kaos doctor`, and the
grouped `kaos --help`."""

from __future__ import annotations

import json
import sqlite3

import click
import pytest
from click.testing import CliRunner

from kaos import Kaos
from kaos.cli.main import HELP_GROUPS, cli
from kaos.schema import SCHEMA_VERSION


def _run(*args, input=None):  # noqa: A002
    return CliRunner().invoke(cli, [str(a) for a in args], input=input)


def _json(*args, input=None):  # noqa: A002
    r = _run("--json", *args, input=input)
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_DREAM_AUTO", "0")
    monkeypatch.chdir(tmp_path)
    return tmp_path / "kaos.db"


# ── 14. spawn / write / cp / files ───────────────────────────────────


def test_spawn_write_read_without_a_model(db):
    out = _json("spawn", "alice", "--db", db)
    assert out["name"] == "alice" and out["created_db"] is True and db.exists()
    assert _json("spawn", "bob", "--db", db)["created_db"] is False
    w = _json("write", "alice", "/notes.txt", "hello", "--db", db)
    assert (w["path"], w["size"], w["version"]) == ("/notes.txt", 5, 1)
    assert _json("write", "alice", "notes.txt", "hello again", "--db", db)["version"] == 2
    assert _json("read", "alice", "/notes.txt", "--db", db)["content"] == "hello again"
    # the full id and a unique prefix work too
    assert _json("read", out["agent_id"], "/notes.txt", "--db", db)["content"] == "hello again"
    assert [a["name"] for a in _json("ls", "--db", db)] == ["alice", "bob"]


def test_write_from_file_and_stdin(db, tmp_path):
    _run("spawn", "alice", "--db", db)
    src = tmp_path / "report.md"
    src.write_bytes(b"# report\n\x00binary ok")
    _json("write", "alice", "/docs/report.md", "--from", src, "--db", db)
    _json("write", "alice", "/piped.txt", "--db", db, input="from stdin\n")
    k = Kaos(str(db))
    a = k.resolve_agent("alice")
    assert k.read(a, "/docs/report.md") == b"# report\n\x00binary ok"
    assert k.read(a, "/piped.txt") == b"from stdin\n"
    k.close()


@pytest.mark.parametrize("args,needle", [
    (["write", "nobody", "/x", "hi"], "kaos ls"),
    (["write", "alice", "../../etc/passwd", "hi"], "escapes"),
    (["write", "alice", "/x", "hi", "--from", "also.txt"], "not both"),
    (["write", "alice", "/x", "--from", "missing.txt"], "No such file"),
    (["cp", "a.txt", "b.txt"], "agent path like"),
    (["cp", "missing.txt", "alice:/x"], "No such file"),
    (["cp", "alice:/nope.txt", "out.txt"], "kaos files alice"),
    (["cp", "nobody:/x", "out.txt"], "kaos ls"),
    (["files", "nobody"], "kaos ls"),
])
def test_failures_are_one_line_with_a_next_step(db, args, needle):
    _run("spawn", "alice", "--db", db)
    r = _run(*args, "--db", db)
    assert r.exit_code == 1
    assert needle in r.output
    assert len(r.output.strip().splitlines()) == 1
    assert "Traceback" not in r.output


def test_cp_in_and_out_single_file(db, tmp_path):
    _run("spawn", "alice", "--db", db)
    (tmp_path / "a.txt").write_text("AAA")
    assert _json("cp", "a.txt", "alice:/docs/a.txt", "--db", db)["copied"][0]["to"] \
        == "alice:/docs/a.txt"
    # a trailing slash, or an existing directory, means "into it"
    _json("cp", "a.txt", "alice:/inbox/", "--db", db)
    _json("cp", "a.txt", "alice:/docs", "--db", db)
    files = {f["path"] for f in _json("files", "alice", "/docs", "--db", db)}
    assert files == {"/docs/a.txt"}
    assert _json("files", "alice", "/inbox", "--db", db)[0]["path"] == "/inbox/a.txt"

    _json("cp", "alice:/docs/a.txt", "out.txt", "--db", db)
    assert (tmp_path / "out.txt").read_text() == "AAA"
    (tmp_path / "outdir").mkdir()
    _json("cp", "alice:/docs/a.txt", "outdir", "--db", db)
    assert (tmp_path / "outdir" / "a.txt").read_text() == "AAA"


def test_cp_recursive_round_trip_and_between_agents(db, tmp_path):
    _run("spawn", "alice", "--db", db)
    _run("spawn", "bob", "--db", db)
    src = tmp_path / "src"
    (src / "sub").mkdir(parents=True)
    (src / "a.py").write_text("a")
    (src / "sub" / "b.py").write_bytes(b"\xff\x00b")
    r = _run("cp", "src", "alice:/code", "--db", db)
    assert r.exit_code == 1 and "-r" in r.output
    assert len(_json("cp", "-r", "src", "alice:/code", "--db", db)["copied"]) == 2
    _json("cp", "-r", "alice:/code", "back", "--db", db)
    assert (tmp_path / "back" / "a.py").read_text() == "a"
    assert (tmp_path / "back" / "sub" / "b.py").read_bytes() == b"\xff\x00b"
    r = _run("cp", "alice:/code", "x", "--db", db)
    assert r.exit_code == 1 and "-r" in r.output and not (tmp_path / "x").exists()
    # a directory named like another one must not come along (/code vs /code2)
    _json("write", "alice", "/code2/c.py", "c", "--db", db)
    _json("cp", "-r", "alice:/code", "only", "--db", db)
    assert sorted(p.name for p in (tmp_path / "only").rglob("*") if p.is_file()) \
        == ["a.py", "b.py"]
    _json("cp", "alice:/code/a.py", "bob:/a.py", "--db", db)
    assert _json("read", "bob", "/a.py", "--db", db)["content"] == "a"


def test_cp_cannot_escape_the_agent_root(db, tmp_path):
    _run("spawn", "alice", "--db", db)
    (tmp_path / "a.txt").write_text("A")
    r = _run("cp", "a.txt", "alice:/../../outside.txt", "--db", db)
    assert r.exit_code == 1 and "escapes" in r.output


# ── 15. doctor ───────────────────────────────────────────────────────


def _checks(report):
    return {c["name"]: c for c in report["checks"]}


def test_doctor_without_a_database_warns_and_creates_nothing(db, tmp_path):
    r = _run("--json", "doctor", "--db", db)
    assert r.exit_code == 0, r.output
    report = json.loads(r.output)
    checks = _checks(report)
    assert report["ok"] is True
    assert checks["python"]["status"] == "ok"
    assert checks["database"]["status"] == "warn"
    assert "kaos init" in checks["database"]["fix"]
    assert {"sandbox", "model CLIs", "config", "extra: mcp", "extra: router",
            "extra: ui"} <= set(checks)
    assert all(c["status"] in ("ok", "warn", "fail") for c in report["checks"])
    assert all(c["fix"] for c in report["checks"] if c["status"] != "ok")
    assert list(tmp_path.iterdir()) == []


def test_doctor_on_a_healthy_database(db):
    _run("spawn", "alice", "--db", db)
    before = db.read_bytes()
    checks = _checks(_json("doctor", "--db", db))
    assert checks["database"]["status"] == "ok" and "1 agent" in checks["database"]["detail"]
    assert checks["schema"]["status"] == "ok" and checks["schema"]["version"] == SCHEMA_VERSION
    assert checks["integrity"]["status"] == "ok"
    assert db.read_bytes() == before        # read-only


def test_doctor_flags_old_and_too_new_schemas_without_migrating(db):
    _run("init", "--db", db)
    for version, status in ((SCHEMA_VERSION - 1, "warn"), (SCHEMA_VERSION + 5, "fail")):
        conn = sqlite3.connect(db)
        conn.execute("DELETE FROM schema_version")
        conn.execute("INSERT INTO schema_version (version) VALUES (?)", (version,))
        conn.commit()
        conn.close()
        r = _run("--json", "doctor", "--db", db)
        schema = _checks(json.loads(r.output))["schema"]
        assert schema["status"] == status and schema["fix"]
        assert r.exit_code == (1 if status == "fail" else 0)
        conn = sqlite3.connect(db)
        assert conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == version
        conn.close()


def test_doctor_fails_on_a_file_that_is_not_a_database(db):
    db.write_text("this is not sqlite")
    r = _run("--json", "doctor", "--db", db)
    assert r.exit_code == 1
    report = json.loads(r.output)
    assert report["ok"] is False
    assert _checks(report)["database"]["status"] == "fail"


def test_doctor_reports_missing_clis_and_sandbox(db, monkeypatch):
    import shutil

    import kaos.harness.workspace as ws
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None)
    monkeypatch.setattr(ws, "detect_sandbox", lambda: "none")
    checks = _checks(_json("doctor", "--db", db))
    assert checks["model CLIs"]["status"] == "warn"
    assert checks["sandbox"]["status"] == "warn" and checks["sandbox"]["sandbox"] == "none"


def _as_tty(monkeypatch):
    """Make the CLI believe it is on a terminal (so --json is not auto-enabled)."""
    import click.testing
    monkeypatch.setattr(click.testing._NamedTextIOWrapper, "isatty",
                        lambda self: True, raising=False)


def test_doctor_text_output_has_a_mark_per_line(db, monkeypatch):
    _as_tty(monkeypatch)
    r = _run("doctor", "--db", db)
    assert r.exit_code == 0, r.output
    lines = [ln for ln in r.output.splitlines() if ln.strip()]
    body, summary = lines[:-1], lines[-1]
    assert len(body) >= 8
    assert all(ln.split()[0] in ("ok", "warn", "fail") for ln in body), r.output
    assert any(ln.startswith("warn") and "kaos init" in ln for ln in body)
    assert "Ready" in summary or "good" in summary


def test_text_mode_of_the_new_commands(db, monkeypatch, tmp_path):
    _as_tty(monkeypatch)
    r = _run("spawn", "alice", "--db", db)
    assert "Spawned agent" in r.output and "kaos write alice" in r.output
    assert "Wrote" in _run("write", "alice", "/n.txt", "hi", "--db", db).output
    assert "/n.txt" in _run("files", "alice", "--db", db).output
    assert "Copied" in _run("cp", "alice:/n.txt", tmp_path / "n.txt", "--db", db).output
    r = _run("gc", "--db", db)
    assert r.exit_code == 0 and "Nothing to free" in r.output
    r = _run("ls", "--db", tmp_path / "none.db")
    assert r.exit_code == 1 and r.output.startswith("No KAOS database")


def test_doctor_proposer_subcommand_still_exists(db):
    r = _run("doctor", "proposer", "--help")
    assert r.exit_code == 0 and "provider" in r.output.lower()


# ── 18. grouped help ─────────────────────────────────────────────────


def test_help_is_grouped_and_lists_every_command():
    r = _run("--help")
    assert r.exit_code == 0
    out = r.output
    headings = [t for t, _ in HELP_GROUPS]
    assert headings == ["Start", "Agents", "Files", "Learning & eval", "Harness", "Admin"]
    positions = [out.index(f"\n{h}:\n") for h in headings]
    assert positions == sorted(positions)
    assert "\nCommands:\n" not in out
    ctx = click.Context(cli)
    for name in cli.list_commands(ctx):
        assert f"\n  {name} " in out, f"{name} missing from --help"


def test_every_core_command_has_a_group_and_no_name_is_stale():
    ctx = click.Context(cli)
    registered = set(cli.list_commands(ctx))
    grouped = [n for _, entries in HELP_GROUPS for n in entries]
    assert len(grouped) == len(set(grouped)), "a command is in two groups"
    assert set(grouped) <= registered, set(grouped) - registered
    # commands defined in kaos/cli/main.py must all be placed; ones registered
    # from elsewhere fall under "More" until someone places them
    main_cmds = {n for n in registered
                 if cli.get_command(ctx, n).callback.__module__ == "kaos.cli.main"}
    assert main_cmds <= set(grouped), main_cmds - set(grouped)
    assert all(len(text) <= 48 for _, e in HELP_GROUPS for text in e.values())


def test_an_unplaced_command_still_shows_up(monkeypatch):
    @click.command("zz-new")
    def zz():
        """A brand new command."""

    cli.add_command(zz)
    try:
        out = _run("--help").output
    finally:
        cli.commands.pop("zz-new")
    assert "\nMore:\n" in out and "zz-new" in out


def test_command_names_are_unchanged():
    ctx = click.Context(cli)
    assert {"init", "run", "ls", "read", "export", "import", "serve", "ui", "mh",
            "memory", "skills", "dream", "doctor", "chat", "up"} <= set(cli.list_commands(ctx))
