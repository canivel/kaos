"""`kaos ui` must not let another web page read KAOS databases: no open CORS,
only the database(s) the server was started with, loopback only."""

from __future__ import annotations

import sqlite3

import pytest
from click.testing import CliRunner

from kaos import Kaos

try:
    from starlette.testclient import TestClient

    from kaos.ui.server import create_app, run
    _HAVE = True
except Exception:  # pragma: no cover
    _HAVE = False

pytestmark = pytest.mark.skipif(not _HAVE, reason="[ui] extra not installed")

BASE = "http://127.0.0.1:8765"


@pytest.fixture
def dbs(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("KAOS_DREAM_AUTO", "0")
    paths = []
    for name in ("mine", "other"):
        p = tmp_path / f"{name}.db"
        k = Kaos(str(p))
        k.spawn(f"agent-of-{name}")
        k.close()
        paths.append(str(p))
    return paths


def _client(mine):
    app = create_app(allowed_dbs=[mine], allowed_hosts=["127.0.0.1", "localhost"])
    return TestClient(app, base_url=BASE)


def test_serves_the_database_it_was_started_with(dbs):
    mine, _other = dbs
    r = _client(mine).get("/api/agents", params={"db": mine})
    assert r.status_code == 200
    assert "agent-of-mine" in r.text


def test_refuses_any_other_database(dbs, tmp_path):
    mine, other = dbs
    c = _client(mine)
    for path in ("/api/agents", "/api/stats", "/api/graph", "/api/agents/floor",
                 "/api/rsi/overview", "/api/events/stream"):
        r = c.get(path, params={"db": other})
        assert r.status_code == 403, path
        assert "agent-of-other" not in r.text
        assert "kaos ui --db" in r.json()["error"]
    # a directory that contains another database resolves to it: still refused
    sub = tmp_path / "sub"
    sub.mkdir()
    Kaos(str(sub / "kaos.db")).close()
    assert c.get("/api/agents", params={"db": str(sub)}).status_code == 403
    # an arbitrary SQLite file, a symlink to the other db, and the default
    plain = tmp_path / "plain.sqlite"
    sqlite3.connect(plain).close()
    assert c.get("/api/agents", params={"db": str(plain)}).status_code == 403
    link = tmp_path / "link.db"
    link.symlink_to(other)
    assert c.get("/api/agents", params={"db": str(link)}).status_code == 403
    assert c.get("/api/agents").status_code == 403  # implicit ./kaos.db


def test_a_symlink_to_the_served_database_is_fine(dbs, tmp_path):
    mine, _ = dbs
    link = tmp_path / "alias.db"
    link.symlink_to(mine)
    assert _client(mine).get("/api/agents", params={"db": str(link)}).status_code == 200


def test_no_cors_headers_and_foreign_origins_are_refused(dbs):
    mine, _ = dbs
    c = _client(mine)
    ok = c.get("/api/agents", params={"db": mine}, headers={"Origin": BASE})
    assert ok.status_code == 200
    assert "access-control-allow-origin" not in ok.headers
    evil = c.get("/api/agents", params={"db": mine},
                 headers={"Origin": "https://evil.example"})
    assert evil.status_code == 403
    assert "access-control-allow-origin" not in evil.headers
    assert "agent-of-mine" not in evil.text
    pre = c.options("/api/agents", params={"db": mine}, headers={
        "Origin": "https://evil.example",
        "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in pre.headers
    cross = c.get("/api/agents", params={"db": mine},
                  headers={"Sec-Fetch-Site": "cross-site"})
    assert cross.status_code == 403


def test_dns_rebinding_host_is_refused(dbs):
    mine, _ = dbs
    c = _client(mine)
    r = c.get("/api/agents", params={"db": mine}, headers={"Host": "evil.example:8765"})
    assert r.status_code == 403
    assert c.get("/api/agents", params={"db": mine},
                 headers={"Host": "localhost:8765"}).status_code == 200


def test_projects_cannot_be_used_to_add_or_list_other_databases(dbs):
    mine, other = dbs
    c = _client(mine)
    r = c.post("/api/projects", json={"path": other})
    assert r.status_code == 403
    assert c.post("/api/projects", json={"path": mine}).status_code == 200
    listed = [p["path"] for p in c.get("/api/projects").json()]
    assert listed and other not in listed
    r = c.post("/api/projects", json={"path": mine},
               headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_run_refuses_a_non_loopback_host(dbs):
    mine, _ = dbs
    with pytest.raises(ValueError, match="no login"):
        run(host="0.0.0.0", port=0, db=mine)


def test_cli_ui_refuses_non_loopback_and_missing_db(dbs, tmp_path):
    from kaos.cli.main import cli
    mine, _ = dbs
    r = CliRunner().invoke(cli, ["ui", "--db", mine, "--host", "0.0.0.0", "--no-browser"])
    assert r.exit_code == 1 and "--allow-remote" in r.output
    r = CliRunner().invoke(cli, ["ui", "--db", str(tmp_path / "nope.db"), "--no-browser"])
    assert r.exit_code == 1 and "kaos init" in r.output
    assert not (tmp_path / "nope.db").exists()


def test_module_level_app_is_restricted():
    from kaos.ui import server
    assert server.app.state.allowed_dbs is not None
