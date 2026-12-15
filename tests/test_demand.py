"""Local Data Science workflow across the Factory, Desk, MCP and CLI."""

import json
from datetime import datetime

import pytest
from click.testing import CliRunner

from kaos import Kaos
from kaos.cli.factory import factory
from kaos.harness import forecast as f, workflows as w
from kaos.harness.mcp_tools import dispatch


def series(root, length=168 * 24):
    first = datetime(2024, 1, 1)
    p = root / "demand.csv"
    p.write_text(
        "hour,kw\n" + "".join(f"{first + i * f.HOUR:{f.FORMAT}},1\n" for i in range(length))
    )
    return p


def test_routing_and_manual_override(tmp_path):
    goal = "forecast electricity demand"
    assert w.recommend(goal, tmp_path)["workflow"] == "demand"
    (tmp_path / "report.ipynb").touch()
    assert w.recommend(goal, tmp_path)["workflow"] == "general"
    (tmp_path / "demand.csv").touch()
    assert w.recommend(goal, tmp_path)["workflow"] == "demand"
    assert w.recommend(goal + " in a dashboard", tmp_path)["workflow"] == "general"
    assert w.recommend(goal, tmp_path, "general")["stages"] == []
    assert w.recommend("test", tmp_path, "demand")["workflow"] == "demand"
    assert (
        json.loads(dispatch(None, "harness_factory_workflow", dict(goal=goal, cwd=str(tmp_path))))[
            "model_calls"
        ]
        == 0
    )
    with pytest.raises(ValueError):
        w.recommend(goal, tmp_path, "shell")


@pytest.mark.parametrize(
    "suffix",
    [
        "2020-01-01T00,1",
        "2020-01-01T02,2",
        "2020-01-01T01,nan",
        "2020-01-01T01,-3",
        "2020-01-01T01,5,1",
        "2020-01-01T01,inf",
    ],
)
def test_schema_and_intervals(suffix):
    with pytest.raises(ValueError):
        f.parse(("hour,kw\n2020-01-01T00,1\n" + suffix).encode())


def test_file_guard(tmp_path):
    series(tmp_path, 400)
    with pytest.raises(ValueError, match="168 complete"):
        f.read_data("project", tmp_path)
    sub = tmp_path / "nested"
    sub.mkdir()
    (sub / "demand.csv").symlink_to(tmp_path / "demand.csv")
    with pytest.raises(ValueError, match="regular"):
        f.read_data("project", sub)


def test_no_holdout_in_selection():
    data = f.read_data("sample", ".")
    first, values, t, s, h = data
    changed = (first, values[:s] + [900] * (len(values) - s), t, s, h)

    def selected(rows):
        it = f.pipeline(rows)
        return [next(it) for _ in range(5)]

    assert selected(data) == selected(changed)
    assert f.available_week(values, s, {s - 1: s + 1})[-1] is None
    assert f.available_week(values, s, {s - 1: s})[-1] == values[s - 1]
    assert f.available_week(changed[1], s) == f.available_week(values, s)


def test_gates():
    ref = dict(mae=1, peak=1, n=5)
    assert f.qualifies(ref, dict(mae=0.7, peak=1, n=5))
    for c in (ref, dict(mae=0.7, peak=1.01, n=5), dict(mae=0.7, peak=1, n=4)):
        assert not f.qualifies(ref, c)
    assert not f.alarm(1, 1.25) and f.alarm(1, 1.26)
    with pytest.raises(ValueError, match="80%"):
        f.score([None] * 192, datetime(2024, 1, 1), 168, 192, {"weekday": [0] * 168}, f.BASELINE)


def test_changed_plan_and_failed_candidate(tmp_path):
    db = Kaos(str(tmp_path / "db"))
    try:
        p = series(tmp_path)
        lock = w.prepare("project", tmp_path)[0]["lock"]
        p.write_text(p.read_text().replace(",1\n", ",2\n"))
        with pytest.raises(ValueError, match="changed"):
            w.ForecastRun(db, "project", tmp_path, lock)
        run = w.ForecastRun(db, "project", tmp_path, w.prepare("project", tmp_path)[0]["lock"])
        for i in range(6):
            r = run.advance(i)
        assert r["state"] == "blocked" and "artifact" not in r
        with pytest.raises(ValueError):
            run.advance(6)
        with pytest.raises(ValueError):
            w.predict(db, r["id"], 0, [1] * 168)
    finally:
        db.close()


def test_cli_and_mcp(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path))
    db = str(tmp_path / "test.db")

    def cli(*args):
        reply = CliRunner().invoke(factory, ["--db", db, *args])
        assert reply.exit_code == 0, reply.output
        return json.loads(reply.output)

    plan = cli("forecast")
    assert "id" not in plan
    r = cli("forecast", "--approve", plan["lock"])
    assert r["state"] == "review"
    assert cli("forecast", "--show", r["id"]) == r
    data = tmp_path / "input.json"
    data.write_text(json.dumps(dict(weekday=2, week=[1] * 168)))
    assert len(cli("forecast-predict", r["id"], str(data))["kw"]) == 24
    afs = Kaos(db)
    try:
        report = json.loads(dispatch(afs, "harness_factory_forecast", {"run_id": r["id"]}))
        assert report == dict(state="review", version=w.VERSION, stages=8, verdict=True)
        for bad in ([], [-1] * 168, [True] * 168, [float("nan")] * 168):
            with pytest.raises(ValueError):
                w.predict(afs, r["id"], 0, bad)
        r["artifact"] += " "
        afs.set_state(r["id"], w.KEY, r)
        with pytest.raises(ValueError):
            w.predict(afs, r["id"], 0, [1] * 168)
    finally:
        afs.close()


def test_desk_approval_stop_review_and_predict(tmp_path, monkeypatch):
    pytest.importorskip("starlette")
    pytest.importorskip("httpx")
    from starlette.testclient import TestClient
    from kaos.ui.desk import Desk, create_app

    monkeypatch.setenv("KAOS_HOME", str(tmp_path))
    db = Kaos(str(tmp_path / "test.db"))
    try:
        with TestClient(create_app(Desk(db, {}, token="tok"))) as client:

            def post(action, status=200, **params):
                res = client.post(
                    "/api/desk/factory",
                    headers={"X-Kaos-Token": "tok"},
                    json=dict(action="demand_" + action, **params),
                )
                assert res.status_code == status, res.text
                return res.json()

            lock = post("plan")["lock"]
            post("start", 400, lock=lock)
            first = post("start", lock=lock, approved=True)["id"]
            post("start", 400, lock=lock, approved=True)
            assert post("stop", id=first, index=0)["state"] == "stopped"
            post("step", 400, id=first, index=0)
            rid = post("start", lock=lock, approved=True)["id"]
            for i in range(8):
                r = post("step", index=i, id=rid)
                post("step", 400, index=i, id=rid)
            assert post("show", id=rid) == r
            assert len(post("history")["runs"]) == 2
            assert r["steps"][5]["facts"]["Paired test hours"] == 1884
            first, values, _, split, _ = f.read_data("sample", ".")
            y = post(
                "predict",
                id=rid,
                weekday=(first + split * f.HOUR).weekday(),
                week=values[split - 168 : split],
            )["kw"]
            for i, actual, base, prediction in r["steps"][5]["series"]:
                if i < split + 24:
                    assert y[i - split] == prediction
    finally:
        db.close()


def test_peak_failure_is_visible_and_stops_before_serving():
    plan, data = w.prepare("peak", ".")
    report = list(f.pipeline(data))
    assert len(report) == 6
    result = report[-1]
    assert result["candidate"] < result["baseline"]
    assert not result["passed"]
    assert result["facts"]["Candidate peak MAE"] > result["facts"]["Baseline peak MAE"]
    assert "Evening" in result["summary"]
    assert plan["lock"] != w.prepare("sample", ".")[0]["lock"]
