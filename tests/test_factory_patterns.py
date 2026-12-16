"""User-defined Factory workflows are drafts, never execution authority."""

import json

import pytest
from click.testing import CliRunner

from kaos import Kaos
from kaos.cli.factory import factory
from kaos.harness import factory_patterns as patterns
from kaos.harness.mcp_tools import dispatch


@pytest.fixture
def db(tmp_path):
    db = Kaos(str(tmp_path / "test.db"))
    try:
        yield db
    finally:
        db.close()


JOBS = [
    dict(task="Handle {{goal}}", fallback="other", acceptance="private", model="private", after=[]),
    dict(task="Update handlers.\nFiles: src/pay.py, src/pay.js", after=[1], approved=True),
]


def test_local_only_and_no_execution_settings(db, tmp_path):
    saved = patterns.save(db, "Delivery", JOBS, ["Webhooks"], approved=True)
    assert saved["terms"] == ["webhooks"]
    with pytest.raises(ValueError):
        patterns.preview(db, saved["id"], "")
    draft = patterns.preview(db, saved["id"], "a retry")
    assert draft["requires_approval"] and draft["assignments"] == [
        dict(task="Handle a retry", after=[]),
        dict(task=JOBS[1]["task"], after=[1]),
    ]
    assert "private" not in json.dumps(draft)
    assert patterns.preview(db, saved["id"]) == dict(saved, built_in=False, requires_approval=True)
    other = Kaos(str(tmp_path / "other.db"))
    try:
        assert not patterns.discover(other, "webhooks")["suggested"]
    finally:
        other.close()


def test_edit_atomic_stale_and_permissions(db):
    with pytest.raises(ValueError):
        patterns.save(db, "X", JOBS, [], approved=1)
    first = patterns.save(db, "X", JOBS, [], approved=True)
    patterns.save(db, "Y", JOBS, [], approved=True)
    with pytest.raises(ValueError):
        patterns.save(db, "y", JOBS, [], approved=True, replace=first["id"])
    assert patterns.preview(db, first["id"])["name"] == "X"
    new = patterns.save(db, "Z", JOBS, [], approved=True, replace=first["id"])
    for key in [first["id"], "science", None, "bad"]:
        with pytest.raises(ValueError):
            patterns.delete(db, key, approved=True)
    with pytest.raises(ValueError):
        patterns.delete(db, new["id"])
    patterns.delete(db, new["id"], approved=True)
    with pytest.raises(ValueError):
        patterns.preview(db, new["id"])


@pytest.mark.parametrize(
    "jobs",
    [
        [],
        JOBS * 4,
        [dict(task="")],
        [dict(task="test", after=[1])],
        [dict(task="test", after=[2]), dict(task="more", after=[1])],
        [dict(task="test", after=[True])],
        [dict(task="test", after=[3])],
        [dict(task="test", role="component", outputs=["../target.py"])],
        [dict(task="test", role="custom", outputs=["target.py"])],
    ],
)
def test_validation(db, jobs):
    with pytest.raises(ValueError):
        patterns.save(db, "X", jobs, [], approved=True)


def test_built_in_and_evolution_reset(db):
    original = patterns.preview(db, "science")
    assert [j["after"] for j in original["assignments"]] == [[], [1], [1], [2, 3]]
    assert "electricity" not in json.dumps(original)
    with pytest.raises(ValueError):
        patterns.save(db, "data science", JOBS, [], approved=True)
    saved = patterns.extract(
        [
            dict(
                role="component",
                task="Implement it",
                outputs=["a.py"],
                procedure="science/3",
                evolution="auto",
                tools=["shell"],
            )
        ]
    )
    assert saved == [
        dict(
            label="component", task="Implement it", deliverable="a.py", after=[]
        )
    ]


def test_discovery(db, tmp_path):
    key = patterns.save(db, "Billing", JOBS, ["invoice", "billing"], approved=True)["id"]
    assert patterns.discover(db, "New INVOICE.")["suggested"] == key
    assert patterns.discover(db, "Do this", tasks=["Add billing"])["suggested"] == key
    assert patterns.discover(db, "Data science", tasks=["Add billing"])["suggested"] == "science"
    assert patterns.discover(db, "Forecast energy", tmp_path / "missing")["suggested"] is None
    assert patterns.discover(db, "unbilled invoices")["suggested"] is None
    patterns.save(db, "Credits", JOBS, ["billing"], approved=True)
    assert patterns.discover(db, "billing")["suggested"] is None
    assert patterns.discover(db, "billing invoice")["suggested"] == key


def test_cli_mcp_round_trip(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    path = str(tmp_path / "db")
    spec = tmp_path / "input.json"
    spec.write_text(json.dumps(dict(goal="Deliver", assignments=JOBS, verify="private")))

    def cli(*args):
        result = CliRunner().invoke(factory, ["--db", path, "templates", *args])
        assert result.exit_code == 0, result.output
        return json.loads(result.output)

    assert cli("--plan", str(spec))["preview"] == patterns.extract(JOBS)
    key = cli("--plan", str(spec), "--save", "Shipping", "--match", "arrival", "--approve")["id"]
    assert "private" not in json.dumps(cli("--use", key))
    db = Kaos(path)
    try:
        result = dispatch(db, "harness_factory_workflow", dict(goal="Check arrival", patterns=True))
        assert json.loads(result)["suggested"] == key
        assert all(word not in result for word in ("arrival", "private", "handlers", "assignments"))
    finally:
        db.close()
    assert cli("--delete", key, "--approve") == {"deleted": key}


def test_long_goal_keeps_the_entire_template_editable(db):
    step = "a" * 2984 + "{{goal}}{{goal}}"
    saved = patterns.save(db, "Survey", [dict(task=step)], [], approved=True)
    draft = patterns.preview(db, saved["id"], "z" * 4000)
    assert draft["assignments"][0]["task"] == "a" * 2984 + "the goalthe goal"
    assert patterns.preview(db, saved["id"])["assignments"][0]["task"] == step
    with pytest.raises(ValueError, match="4000"):
        patterns.preview(db, saved["id"], "z" * 4001)


def test_legacy_profile_pattern_requires_new_review(db, tmp_path):
    from kaos.harness import factory_modules

    item = patterns.save(db, "Old", [dict(task="Build")], ["old"], approved=True)
    old = dict(name="Old", terms=["old"], assignments=[
        dict(role="component", task="Write code", after=[], outputs=["old.py"], procedure="science/2")
    ])
    with db.conn as conn:
        conn.execute("UPDATE factory_patterns_v1 SET body=? WHERE id=?", (json.dumps(old), item["id"]))
        conn.execute("CREATE TABLE factory_module_pins (folder TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("INSERT INTO factory_module_pins VALUES (?, ?)", (
            factory_modules.folder_id(tmp_path), json.dumps(dict(id=item["id"], digest=factory_modules.digest(old)))
        ))
    assert patterns.discover(db, "old")["suggested"] is None
    result = patterns.discover(db, "old", tmp_path)
    assert not result["pinned"]["valid"] and result["suggested"] is None
    reviewed = patterns.preview(db, item["id"])
    assert reviewed["assignments"] == [dict(label="component", task="Write code", after=[], deliverable="old.py")]
    factory_modules.pin(db, str(tmp_path), item["id"], reviewed["module"]["digest"], approved=True)
    assert patterns.discover(db, "old", tmp_path)["suggested"] == item["id"]
