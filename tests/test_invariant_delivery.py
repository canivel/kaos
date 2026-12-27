from types import SimpleNamespace as S
from dataclasses import replace
from unittest.mock import AsyncMock
import json
import pytest
from kaos.harness import contract_probe
from kaos.harness.contracts import StateProbe, Contracts
from kaos.harness.delivery import Delivery, Tracker, CONTROLS
from kaos.harness.incremental import Incremental, Verification


class Record:
    def __init__(self):
        self.keys = []
        self.amount = 0

    def add(self, key):
        self.keys.append(key)
        return True

    def change(self):
        self.amount += 1
        return True

    def members(self):
        return list(reversed(self.keys))

    def total(self):
        return self.amount

    def view(self):
        return list(self.keys)

    @classmethod
    def restore(cls, data):
        r = cls()
        r.keys = data["keys"]
        return r


def sample():
    return StateProbe.from_example(
        'Example: add("x"), add("y"), change() all return True.',
        factory="example.Record",
        setup_names={"add"},
        step_names={"change"},
        queries=(("view", ()),),
        complete_queries=(("members", "add", 0),),
    )


def run(monkeypatch, tmp_path, probe, baseline=False):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "example.py").touch()
    import importlib

    original = importlib.import_module
    monkeypatch.setattr(
        importlib,
        "import_module",
        lambda name: (
            S(__file__=str(tmp_path / "example.py"), Record=Record)
            if name == "example"
            else original(name)
        ),
    )
    return contract_probe.state_trace(
        json.loads(json.dumps(__import__("dataclasses").asdict(probe))), baseline
    )["issues"]


def test_membership_preserves_multiplicity_and_ignores_order(monkeypatch, tmp_path):
    assert run(monkeypatch, tmp_path, sample()) == []
    monkeypatch.setattr(Record, "members", lambda self: ["y", "y"])
    assert "membership mismatch" in run(monkeypatch, tmp_path, sample())[0][1]
    assert run(monkeypatch, tmp_path, replace(sample(), membership=())) == []


def test_after_step_and_legacy_mismatch(monkeypatch, tmp_path):
    probe = replace(
        sample(), legacy=("restore", dict(keys=["x", "y"])), equivalent=(("total", ()),)
    )
    assert run(monkeypatch, tmp_path, probe, True) == []
    assert run(monkeypatch, tmp_path, probe) == []
    monkeypatch.setattr(Record, "members", lambda self: self.keys if not self.amount else [])
    assert run(monkeypatch, tmp_path, probe)[0][0] == 0
    monkeypatch.setattr(
        Record,
        "restore",
        classmethod(
            lambda cls, data: S(
                view=lambda: data["keys"],
                members=lambda: data["keys"],
                change=lambda: True,
                total=lambda: 0,
            )
        ),
    )
    assert [0, "legacy total differs from fresh state"] in run(monkeypatch, tmp_path, probe)


def test_invalid_fixture_and_unsafe_names(monkeypatch, tmp_path):
    with pytest.raises(ValueError):
        replace(sample(), legacy=("__init__", {}))
    with pytest.raises(ValueError):
        replace(sample(), membership=(("_private", (), []),))
    with pytest.raises(ValueError):
        run(monkeypatch, tmp_path, replace(sample(), legacy=("restore", dict(keys=[]))), True)


async def test_disagreement_keeps_both_failures(monkeypatch):
    check = Incremental(
        S(workspace=S(), _journal=lambda *a: None, _check_event=lambda **kw: None),
        Verification("true", project_tests="test", contracts=Contracts(transitions=(sample(),))),
    )
    check.passing = ("tree", "head")
    monkeypatch.setattr("kaos.harness.incremental.stamp", lambda ws: check.passing)
    check.check = AsyncMock(return_value="assertion failed")
    check.review.run = AsyncMock(return_value="missing member")
    issue = await check.validate_project()
    assert "missing member" in issue and "assertion failed" in issue and not check.ok


def test_scans_focus_once_and_allow_new_evidence(monkeypatch):
    tracker = Tracker(
        Delivery(CONTROLS, milestones=True, retention="focused"), S(todo=[], usage_total={})
    )
    monkeypatch.setattr(tracker, "inspect_changes", lambda: None)
    monkeypatch.setattr(tracker, "status", lambda: "")
    for i in range(3):
        for path in ("one", "two"):
            tracker.observe(
                [S(name="bash", input={"command": "cat " + path})], [dict(content=path)]
            )
    assert sum(tracker.scan_window) >= 3
    tracker.prepare(20)
    assert tracker.work.pressure and not tracker.scan_window
    tracker.observe([S(name="bash", input={"command": "cat one"})], [dict(content="new evidence")])
    assert not tracker.redundant


def test_membership_error_identifies_setup_argument_without_values(monkeypatch, tmp_path):
    monkeypatch.setattr(Record, "members", lambda self: [])
    msg = run(monkeypatch, tmp_path, sample())[0][1]
    assert "argument 1 of successful add" in msg
    assert '"x"' not in msg and '"y"' not in msg


def test_guidance_is_bounded_to_explicit_relations():
    probe = replace(sample(), legacy=("restore", {"private": "hidden"}))
    assert "argument 1 of add" in probe.guidance()
    assert "restore" in probe.guidance() and "hidden" not in probe.guidance()
    assert replace(probe, legacy=(), membership=()).guidance() == ""


def test_opt_in_json_objects_preserve_existing_values_and_list_order():
    key = "1:sample.py:Writer.save:1"

    def checks(value, targets=("sample.Writer.save",)):
        return set(
            contract_probe.fingerprints(contract_probe.structured({key: value}, targets))[key]
        )

    old = checks('{"a":[1,2]}')
    assert old < checks('{"added":0,"a":[1,2]}')
    assert not old <= checks('{"a":[2,1]}')
    assert not old <= checks('{"a":[1,true]}')
    assert checks('{"a":1}', ()) != checks('{ "a":1}', ())
    for invalid in ('{"a":1,"a":1}', "{} broken", "[]", {}, '{"a":NaN}'):
        with pytest.raises(ValueError):
            checks(invalid)


def test_empty_argument_is_an_independent_opt_in_mutation():
    original = StateProbe("box.Store", (), (("assign", ["id", 2], True),), (("count", ()),))
    variant = original.reject_empty("assign", 0)
    assert variant.steps == (("assign", ["", 2], False), *original.steps)
    assert original.steps[0][1] == ["id", 2]
    for pos in (1, -1, 2, True):
        with pytest.raises(ValueError):
            original.reject_empty("assign", pos)
    with pytest.raises(ValueError):
        original.reject_empty("unknown", 0)
