"""RSI Studio API."""
import pytest

pytest.importorskip("starlette")
from starlette.testclient import TestClient  # noqa: E402

from kaos import Kaos  # noqa: E402
from kaos.harness.bank import MemoryBank  # noqa: E402
from kaos.ui.server import create_app  # noqa: E402

S = "/some/repo"


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "k.db")
    afs = Kaos(path)
    sid = afs.spawn("s")
    eid = afs.events.log(sid, "verify", {"command": "pytest", "passed": False, "tail": "boom"})
    afs.events.log(sid, "user_prompt", {"text": "fix it"})
    afs.conn.execute(
        "INSERT INTO harness_sessions (session_id, scope, backend, turns, outcome, "
        "applied_entries) VALUES (?,?,?,?,?,?)", (sid, S, "acp:fake", 1, "fail", "[]"))
    afs.conn.execute(
        "INSERT INTO harness_sessions (session_id, scope, backend, metadata) VALUES (?,?,?,?)",
        ("judge-1", S, "acp:fake", '{"role": "judge"}'))
    afs.conn.execute(
        "INSERT INTO consensus_runs (run_id, scope, mode, task, candidates, winner, reason, "
        "finished_at) VALUES ('r1', ?, 'race', 'fix', ?, 'a', 'only one passed', 'now')",
        (S, '[{"label": "A", "agent": "a", "passed": true, "rank": null, "tool_calls": 1, '
            '"tool_errors": 0, "rounds": 1, "session_id": null}]'))
    afs.conn.commit()
    bank = MemoryBank(afs._get_conn)
    pending = bank.add(S, "record", "<img src=x onerror=alert(1)> run gen first",
                       kind="lesson", status="pending", session_id=sid, source_events=[eid])
    bank.add(S, "state", "pytest -q", subject="tests")
    afs.close()
    return path, sid, pending.entry_id


def test_overview_entry_session_and_status(db):
    path, sid, pending = db
    c = TestClient(create_app())
    d = c.get("/api/rsi/overview", params={"db": path}).json()
    assert d["available"] and d["scope"] == S and d["scopes"] == [S]
    assert len(d["entries"]) == 2 and len(d["consensus"]) == 1
    # judge/reviewer sessions are instruments and stay out of the curve
    assert [s["session_id"] for s in d["curve"]["sessions"]] == [sid]
    assert d["win_rates"][0]["agent"] == "a"

    tr = c.get(f"/api/rsi/entry/{pending}", params={"db": path}).json()
    assert tr["events"][0]["event_type"] == "verify" and tr["entry"]["status"] == "pending"
    assert c.get("/api/rsi/entry/nope", params={"db": path}).status_code == 404

    rep = c.get(f"/api/rsi/session/{sid}", params={"db": path}).json()
    assert rep["session"]["outcome"] == "fail"
    assert {"verify", "user_prompt"} <= {s["type"] for s in rep["steps"]}

    url = f"/api/rsi/entry/{pending}/status"
    assert c.post(url, params={"db": path}, json={"status": "active"},
                  headers={"origin": "https://evil.example"}).status_code == 403
    assert c.post(url, params={"db": path}, json={"status": "weird"}).status_code == 400
    ok = c.post(url, params={"db": path}, json={"status": "active"},
                headers={"origin": "http://127.0.0.1:8765"})
    assert ok.status_code == 200
    d = c.get("/api/rsi/overview", params={"db": path}).json()
    assert [e["status"] for e in d["entries"] if e["kind"] == "lesson"] == ["active"]
    assert d["curve"]["lessons"][0]["entry_id"] == pending


def test_page_never_injects_agent_text_as_html():
    html = open("kaos/ui/static/rsi.html").read()
    assert "innerHTML" not in html and "insertAdjacentHTML" not in html
    assert TestClient(create_app()).get("/rsi.html").status_code == 200


def test_old_database_reports_unavailable(tmp_path):
    import sqlite3
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE agents (agent_id TEXT)")
    conn.commit()
    conn.close()
    d = TestClient(create_app()).get("/api/rsi/overview", params={"db": path}).json()
    assert d["available"] is False
