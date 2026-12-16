"""Offline Factory trials. Editors are scripted, verification uses real isolated copies."""

import sys

import pytest

from kaos import Kaos
from kaos.harness import evolution, factory_patterns
from kaos.harness.factory import Factory
from kaos.harness.workspace import detect_sandbox
from tests.test_factory import Editor

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(detect_sandbox() == "none", reason="offline sandbox required"),
]

# Each stage receives the same source path, with its own task and owner acceptance.
# This checks whether a stage can earn credit without a fixed filename or model.
TRIALS = {
    "science": ("Filter out late readings", "[x for t,x in xs if t<=3]", "[(4,7),(3,5)]", "[5]"),
    "saas": ("Isolate team x", "[v for k,v in xs if k=='x']", "[('y',2),('x',3)]", "[3]"),
    "mobile": ("Restore the latest tab", "xs[-1] if xs else None", "['a','b']", "'b'"),
    "game": ("Prevent duplicate rewards", "len(set(xs))", "['r','r','s']", "2"),
    "research": (
        "Pair experiment seeds",
        "sorted(set(xs[0]) & set(xs[1]))",
        "([2,3],[3,4])",
        "[3]",
    ),
    "custom": ("List unique skylights", "sorted(set(xs))", "['A','C','A']", "['A','C']"),
}


@pytest.mark.parametrize("module", TRIALS)
async def test_independent_assignment_credit(module, tmp_path, monkeypatch):
    goal, result, args, expected = TRIALS[module]
    root = tmp_path / "project"
    root.mkdir()
    cwd = str(root)
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    db = Kaos(str(tmp_path / "review.db"))
    try:
        key = module
        if key == "custom":
            item = factory_patterns.save(
                db,
                "Roof survey",
                [
                    dict(
                        label="Skylight inventory",
                        task="Record the survey",
                        criteria="Ignore repeat observations",
                        deliverable="Sorted identifier list",
                    )
                ],
                [],
                approved=True,
            )
            key = item["id"]
        stage = factory_patterns.preview(db, key)["assignments"][0]
        assignment = dict(stage, model="scripted", task=f"Edit only adapter.py. {goal}.")
        original = "def resolve(xs): return xs\n"
        corrected = f"def resolve(xs): return {result}\n"
        output = root / "adapter.py"
        output.write_text(original)
        verify = f'"{sys.executable}" -B -c "import adapter"'
        acceptance = (
            f'"{sys.executable}" -B -c "import adapter;assert adapter.resolve({args})=={expected}"'
        )
        editor = Editor({"adapter.py": corrected})
        factory = Factory(db, lambda _: editor)
        evolution.manage(factory, cwd, "configure", mode="evaluate", limit=2, approved=True)

        def choose(job):
            return evolution.select(factory, cwd, [job], verify, acceptance, "evaluate")

        plan = choose(assignment)
        assert plan["selection"][0]["source"] == "new"
        run = factory.start(cwd, goal, plan["assignments"], verify, "auto", acceptance=acceptance)
        await factory.wait(run["id"])
        assert run["state"] == "review", run["error"]
        assert output.read_text() == original and not evolution.overview(factory, cwd)
        worker = run["workers"][0]
        assert worker["label"] == stage["label"]
        assert all(acceptance not in prompt for prompt in editor.prompts)
        assert worker["evaluation"]["verdict"] == "verified"
        assert worker["evaluation"]["with_output"] == [0, 0]
        assert worker["evaluation"]["without"] == [1, 1]
        await factory.apply(run["id"], "auto")
        assert not run["error"] and output.read_text() == corrected
        (record,) = evolution.overview(factory, cwd)
        assert record["verified"] == 1 and record["level"] == 0
        assert not record["active"] and not record["candidate"]
        assert choose(assignment)["selection"][0]["source"] == "project"
        changed = dict(assignment, criteria="Another independent requirement")
        assert choose(changed)["selection"][0]["source"] == "new"
        assert not evolution.overview(factory, tmp_path)
    finally:
        db.close()
