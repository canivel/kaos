"""Core hardening: export/import completeness, no database before `kaos init`,
VFS path correctness, and search without a silent cap."""

from __future__ import annotations

import json
import os
import sqlite3
import time

import pytest
from click.testing import CliRunner

from kaos import Kaos
from kaos.cli.main import cli


def _run(*args):
    return CliRunner().invoke(cli, [str(a) for a in args])


def _seed(db) -> tuple[str, str]:
    k = Kaos(str(db))
    a = k.spawn("alpha")
    b = k.spawn("beta")
    k.write(a, "/a.txt", b"hello alpha")
    k.write(a, "/dir/b.txt", b"v1")
    k.write(a, "/dir/b.txt", b"v2")
    k.set_state(a, "progress", 42)
    call = k.log_tool_call(a, "fs_read", {"path": "/a.txt"})
    k.start_tool_call(call)
    k.complete_tool_call(call, {"result": "ok"})
    k.checkpoint(a, "c1")
    k.write(a, "/after.txt", b"written after the checkpoint")
    k.write(b, "/b.txt", b"secret-beta")
    k.close()
    return a, b


# ── 1. export ────────────────────────────────────────────────────────


def test_export_writes_only_that_agent(tmp_path):
    db, out = tmp_path / "kaos.db", tmp_path / "alpha.db"
    a, _b = _seed(db)
    r = _run("export", a, "-o", out, "--db", db)
    assert r.exit_code == 0, r.output
    conn = sqlite3.connect(out)
    assert [n for (n,) in conn.execute("SELECT name FROM agents")] == ["alpha"]
    blobs = b"".join(bytes(c) for (c,) in conn.execute("SELECT content FROM blobs"))
    conn.close()
    assert b"secret-beta" not in out.read_bytes()
    assert blobs  # alpha's own content is there
    k = Kaos(str(out))
    assert k.read(a, "/dir/b.txt") == b"v2"
    assert [h["version"] for h in k.file_history(a, "/dir/b.txt")] == [1, 2]
    assert k.get_state(a, "progress") == 42
    assert len(k.list_checkpoints(a)) == 1
    k.close()


def test_export_by_name_and_refuses_to_overwrite(tmp_path):
    db, out = tmp_path / "kaos.db", tmp_path / "alpha.db"
    _seed(db)
    assert _run("export", "alpha", "-o", out, "--db", db).exit_code == 0
    before = out.read_bytes()
    r = _run("export", "alpha", "-o", out, "--db", db)
    assert r.exit_code == 1
    assert "already exists" in r.output
    assert out.read_bytes() == before
    assert _run("export", "alpha", "-o", out, "--db", db, "--force").exit_code == 0


def test_failed_export_leaves_nothing_behind(tmp_path, monkeypatch):
    db, out = tmp_path / "kaos.db", tmp_path / "alpha.db"
    a, _b = _seed(db)
    import kaos.transfer as transfer

    def boom(*args, **kwargs):
        raise transfer.TransferError("simulated")

    monkeypatch.setattr(transfer, "_copy_one", boom)
    r = _run("export", a, "-o", out, "--db", db)
    assert r.exit_code == 1
    assert "nothing was written" in r.output
    assert [p.name for p in tmp_path.iterdir() if "alpha" in p.name] == []


def test_export_unknown_agent_says_what_to_do(tmp_path):
    db = tmp_path / "kaos.db"
    _seed(db)
    r = _run("export", "nobody", "-o", tmp_path / "x.db", "--db", db)
    assert r.exit_code == 1
    assert "kaos ls" in r.output
    assert not (tmp_path / "x.db").exists()


# ── 2. import ────────────────────────────────────────────────────────


def test_import_into_a_database_that_already_has_rows(tmp_path):
    """The old import used INSERT OR IGNORE with the source's file_id /
    event_id, so every row whose id was already taken was silently dropped."""
    src, out, dst = tmp_path / "src.db", tmp_path / "alpha.db", tmp_path / "dst.db"
    a, _b = _seed(src)
    assert _run("export", a, "-o", out, "--db", src).exit_code == 0

    k = Kaos(str(dst))
    other = k.spawn("resident")
    for i in range(20):  # occupy the low file_ids / event_ids
        k.write(other, f"/r{i}.txt", f"resident {i}".encode())
    k.close()

    r = _run("--json", "import", out, "--db", dst)
    assert r.exit_code == 0, r.output
    report = json.loads(r.output)
    assert [x["name"] for x in report["imported"]] == ["alpha"]

    k = Kaos(str(dst))
    assert k.read(a, "/a.txt") == b"hello alpha"
    assert k.read(a, "/dir/b.txt") == b"v2"
    assert k.read(a, "/after.txt") == b"written after the checkpoint"
    assert [h["version"] for h in k.file_history(a, "/dir/b.txt")] == [1, 2]
    assert k.get_state(a, "progress") == 42
    assert len(k.get_tool_calls(a)) == 1
    cps = k.list_checkpoints(a)
    assert len(cps) == 1
    # the checkpoint still points at one of alpha's own events
    owner = k.conn.execute(
        "SELECT agent_id FROM events WHERE event_id = ?", (cps[0]["event_id"],)
    ).fetchone()
    assert owner == (a,)
    k.restore(a, cps[0]["checkpoint_id"])
    assert not k.exists(a, "/after.txt")
    assert k.read(other, "/r3.txt") == b"resident 3"
    src_k = Kaos(str(src))
    n_src = src_k.conn.execute(
        "SELECT COUNT(*) FROM files WHERE agent_id = ?", (a,)).fetchone()[0]
    src_k.close()
    n_dst = k.conn.execute(
        "SELECT COUNT(*) FROM files WHERE agent_id = ?", (a,)).fetchone()[0]
    assert n_dst == n_src
    k.close()


def test_import_twice_skips_then_replaces(tmp_path):
    src, dst = tmp_path / "src.db", tmp_path / "dst.db"
    a, b = _seed(src)
    assert _run("import", src, "--db", dst).exit_code == 0
    r = _run("--json", "import", src, "--db", dst)
    assert r.exit_code == 0
    rep = json.loads(r.output)
    assert rep["imported"] == [] and len(rep["skipped"]) == 2
    k = Kaos(str(dst))
    k.write(a, "/a.txt", b"edited locally")
    k.close()
    assert _run("import", src, "--db", dst, "--replace").exit_code == 0
    k = Kaos(str(dst))
    assert k.read(a, "/a.txt") == b"hello alpha"
    assert k.read(b, "/b.txt") == b"secret-beta"
    k.close()


def test_incomplete_import_fails_loudly_and_changes_nothing(tmp_path):
    src, dst = tmp_path / "src.db", tmp_path / "dst.db"
    a, _b = _seed(src)
    conn = sqlite3.connect(src)
    conn.execute("DELETE FROM blobs WHERE content_hash = "
                 "(SELECT content_hash FROM files WHERE path = '/a.txt')")
    conn.commit()
    conn.close()
    k = Kaos(str(dst))
    k.spawn("resident")
    k.close()
    r = _run("import", src, "--db", dst)
    assert r.exit_code == 1
    assert "nothing was changed" in r.output
    k = Kaos(str(dst))
    assert [x["name"] for x in k.list_agents()] == ["resident"]
    assert k.conn.execute("SELECT COUNT(*) FROM blobs").fetchone()[0] == 0
    k.close()


def test_import_rejects_a_file_that_is_not_a_kaos_database(tmp_path):
    bad = tmp_path / "notes.txt"
    bad.write_text("not a database")
    r = _run("import", bad, "--db", tmp_path / "dst.db")
    assert r.exit_code == 1
    assert "not a KAOS database" in r.output
    assert not (tmp_path / "dst.db").exists()


# ── 5. nothing is created before `kaos init` ─────────────────────────


@pytest.mark.parametrize("args", [
    ["ls"],
    ["status", "x"],
    ["read", "x", "/a"],
    ["logs", "x"],
    ["search", "foo"],
    ["query", "SELECT 1"],
    ["checkpoints", "x"],
    ["memory", "search", "foo"],
    ["memory", "ls"],
    ["skills", "ls"],
    ["log", "tail"],
    ["experiment", "list"],
    ["export", "x", "-o", "out.db"],
    ["gc"],
])
def test_read_only_commands_do_not_create_a_database(tmp_path, args):
    db = tmp_path / "kaos.db"
    r = _run(*args, "--db", db)
    assert not db.exists(), f"{args} created a database"
    assert list(tmp_path.iterdir()) == []
    assert r.exit_code == 1
    assert "kaos init" in r.output
    assert len(r.output.strip().splitlines()) == 1


def test_memory_search_inject_is_silent_without_a_database(tmp_path):
    db = tmp_path / "kaos.db"
    r = _run("memory", "search", "foo", "--format", "inject", "--db", db)
    assert r.exit_code == 0 and r.output == ""
    assert not db.exists()


def test_init_then_ls_works(tmp_path):
    db = tmp_path / "kaos.db"
    assert _run("init", "--db", db).exit_code == 0
    r = _run("ls", "--db", db)
    assert r.exit_code == 0 and json.loads(r.output) == []


# ── 6. VFS paths ─────────────────────────────────────────────────────


@pytest.fixture
def vfs(tmp_path):
    k = Kaos(str(tmp_path / "k.db"))
    yield k, k.spawn("a")
    k.close()


def test_ls_does_not_treat_underscore_or_percent_as_wildcards(vfs):
    k, a = vfs
    k.write(a, "/a_b/x", b"1")
    k.write(a, "/axb/y", b"2")
    k.write(a, "/p%q/z", b"3")
    k.write(a, "/pzzq/w", b"4")
    assert [f["path"] for f in k.ls(a, "/a_b")] == ["/a_b/x"]
    assert [f["path"] for f in k.ls(a, "/p%q")] == ["/p%q/z"]
    assert [f["path"] for f in k.ls(a, "/axb")] == ["/axb/y"]


def test_ls_is_case_sensitive_and_lists_direct_children_only(vfs):
    k, a = vfs
    k.write(a, "/Docs/upper.txt", b"1")
    k.write(a, "/docs/lower.txt", b"2")
    k.write(a, "/docs/deep/er.txt", b"3")
    assert [f["path"] for f in k.ls(a, "/docs")] == ["/docs/deep", "/docs/lower.txt"]
    assert [f["path"] for f in k.ls(a, "/Docs")] == ["/Docs/upper.txt"]
    assert [f["name"] for f in k.ls(a, "/")] == ["Docs", "docs"]


def test_dotdot_is_resolved_not_stored(vfs):
    k, a = vfs
    k.write(a, "/d/../esc.txt", b"3")
    k.write(a, "/x/./y//z.txt", b"4")
    paths = {r["path"] for r in k.query(
        "SELECT path FROM files WHERE agent_id = ?", (a,))}
    assert not any(".." in p for p in paths)
    assert k.read(a, "/esc.txt") == b"3"
    assert k.read(a, "x/y/z.txt") == b"4"
    assert k.exists(a, "/d/../esc.txt")


@pytest.mark.parametrize("bad", ["..", "/..", "/../etc/passwd", "a/../../b", "/a/b/../../.."])
def test_escaping_the_root_is_refused(vfs, bad):
    k, a = vfs
    with pytest.raises(ValueError, match="escapes"):
        k.write(a, bad, b"x")
    with pytest.raises(ValueError, match="escapes"):
        k.read(a, bad)
    with pytest.raises(ValueError, match="escapes"):
        k.ls(a, bad)


# ── 8. search ────────────────────────────────────────────────────────


def test_search_looks_past_500_files(vfs):
    k, a = vfs
    for i in range(520):
        k.write(a, f"/f{i:04d}.txt", f"filler {i}".encode())
    k.write(a, "/zzz-last.txt", b"the NEEDLE is here")
    hits = k.search("needle")
    assert [h["path"] for h in hits] == ["/zzz-last.txt"]
    detail = k.search_detailed("needle")
    assert detail["truncated"] is False
    assert detail["files_total"] == 521


def test_search_reports_truncation(vfs):
    k, a = vfs
    for i in range(30):
        k.write(a, f"/f{i:02d}.txt", b"needle\nneedle\n")
    detail = k.search_detailed("needle", limit=10)
    assert len(detail["results"]) == 10
    assert detail["truncated"] is True
    exact = k.search_detailed("needle", limit=60)
    assert len(exact["results"]) == 60 and exact["truncated"] is False


def test_search_cli_tells_you_when_there_is_more(tmp_path):
    db = tmp_path / "kaos.db"
    k = Kaos(str(db))
    a = k.spawn("a")
    for i in range(5):
        k.write(a, f"/f{i}.txt", b"needle")
    k.close()
    r = _run("search", "needle", "-n", "2", "--db", db)
    assert r.exit_code == 0
    assert "there are more" in r.output


def test_search_scans_a_shared_blob_once_and_is_quick(vfs):
    k, a = vfs
    body = ("lorem ipsum dolor sit amet\n" * 400).encode()
    for i in range(1500):
        k.write(a, f"/copy{i:04d}.txt", body)
    k.write(a, "/one.txt", body + b"needle\n")
    calls = []
    real = k.blobs.retrieve
    k.blobs.retrieve = lambda h: (calls.append(h), real(h))[1]
    t0 = time.perf_counter()
    hits = k.search("needle")
    elapsed = time.perf_counter() - t0
    assert [h["path"] for h in hits] == ["/one.txt"]
    assert len(calls) == 2  # two distinct blobs, 1501 files
    assert elapsed < 2.0


# ── 12. kaos gc ──────────────────────────────────────────────────────


def _gc_db(tmp_path):
    db = tmp_path / "kaos.db"
    k = Kaos(str(db), compression="none")
    keep = k.spawn("keep")
    gone = k.spawn("gone")
    k.write(keep, "/live.txt", b"L" * 1000)
    k.write(keep, "/old.txt", b"checkpointed " * 100)
    cp = k.checkpoint(keep, "c1")
    k.write(keep, "/old.txt", b"middle version " * 100)   # history, no checkpoint
    k.write(keep, "/old.txt", b"newest")
    k.write(gone, "/big.bin", os.urandom(300_000))
    k.close()
    conn = sqlite3.connect(db)
    from kaos.transfer import delete_agent_rows
    delete_agent_rows(conn, gone)
    conn.commit()
    conn.close()
    return db, keep, cp


def test_gc_is_a_dry_run_by_default(tmp_path):
    db, _keep, _cp = _gc_db(tmp_path)
    r = _run("--json", "gc", "--db", db)
    assert r.exit_code == 0, r.output
    rep = json.loads(r.output)
    assert rep["applied"] is False
    assert rep["blobs_unreferenced"] == 1
    assert rep["blob_bytes_unreferenced"] == 300_000
    k = Kaos(str(db))
    assert k.conn.execute("SELECT COUNT(*) FROM blobs").fetchone()[0] == rep["blobs_total"]
    k.close()


def test_gc_apply_frees_space_and_keeps_everything_referenced(tmp_path):
    db, keep, cp = _gc_db(tmp_path)
    size_before = db.stat().st_size
    r = _run("--json", "gc", "--apply", "--db", db)
    assert r.exit_code == 0, r.output
    rep = json.loads(r.output)
    assert rep["applied"] and rep["vacuumed"]
    assert db.stat().st_size <= size_before - 250_000
    k = Kaos(str(db))
    assert k.read(keep, "/live.txt") == b"L" * 1000
    assert k.read(keep, "/old.txt") == b"newest"
    assert len(k.file_history(keep, "/old.txt")) == 3      # history untouched
    k.restore(keep, cp)
    assert k.read(keep, "/old.txt") == b"checkpointed " * 100
    assert k.conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    k.close()
    again = json.loads(_run("--json", "gc", "--db", db).output)
    assert again["blobs_unreferenced"] == 0


def test_gc_prune_history_keeps_what_checkpoints_need(tmp_path):
    db, keep, cp = _gc_db(tmp_path)
    dry = json.loads(_run("--json", "gc", "--prune-history", "--db", db).output)
    assert dry["history_rows"] == 1 and dry["blobs_unreferenced"] == 2
    rep = json.loads(_run("--json", "gc", "--apply", "--prune-history", "--db", db).output)
    assert rep["history_rows_pruned"] == 1
    k = Kaos(str(db))
    versions = [h["version"] for h in k.file_history(keep, "/old.txt")]
    assert versions == [1, 3]            # the un-checkpointed middle one is gone
    assert k.read(keep, "/old.txt") == b"newest"
    k.restore(keep, cp)
    assert k.read(keep, "/old.txt") == b"checkpointed " * 100
    k.write(keep, "/old.txt", b"after gc")
    assert k.read(keep, "/old.txt") == b"after gc"
    k.close()


def test_gc_refuses_when_a_checkpoint_is_unreadable(tmp_path):
    db, _keep, cp = _gc_db(tmp_path)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE checkpoints SET file_manifest = 'not json' WHERE checkpoint_id = ?",
                 (cp,))
    conn.commit()
    n = conn.execute("SELECT COUNT(*) FROM blobs").fetchone()[0]
    conn.close()
    r = _run("gc", "--apply", "--db", db)
    assert r.exit_code == 1 and "Nothing was removed" in r.output
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT COUNT(*) FROM blobs").fetchone()[0] == n
    conn.close()
