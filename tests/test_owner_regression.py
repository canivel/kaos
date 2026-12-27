import pytest
from kaos.harness import acceptance_examples as examples, owner_regression as owner
from kaos.harness.workspace import detect_sandbox
from tests import test_factory as fixtures
from tests.test_factory import Editor, VERIFY

setup = fixtures.setup


@pytest.mark.parametrize(
    "extra",
    [
        "advance=another",
        "assert advance(get(),2)==1",
        "assert advance(2,3)==(2,3)",
        "assert advance(1,2)=='a@b'",
        "assert advance(1,2)==4\nassert advance(1,2)==3",
        "if False:\n    assert advance(2,3)==1",
    ],
)
def test_ambiguous_and_sensitive(extra):
    assert not owner.candidates("test.py", "from resume import advance\n" + extra, ["resume.py"])


def test_node_only_strict():
    source = "import assert from 'node:assert'; import {go} from './ship.js'; assert.strictEqual(go(4),3);"
    assert owner.candidates("test.mjs", source, ["ship.js"])[0][0]["args"] == [4]
    assert not owner.candidates("test.mjs", source.replace("strictEqual", "equal"), ["ship.js"])
    assert not owner.candidates("test.mjs", source, ["different.js"])


@pytest.mark.skipif(detect_sandbox() == "none", reason="needs offline sandbox")
@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["auto", "review", "off"])
async def test_owner_proof_without_planner_and_later_replay(setup, mode):
    root, factory, agents = setup
    (root / "acceptance.py").write_text(
        "from resume import advance\nassert advance([('retry',2)],3)==3\n"
    )
    original = "def advance(a,b):return 7\n"
    (root / "resume.py").write_text(original)
    agents["a"] = Editor(
        {"resume.py": "def advance(a,b): return b if isinstance(a[0],tuple) else 0\n"}
    )
    run = factory.start(
        str(root),
        "Handle retries",
        [dict(task="Handle retries", model="a")],
        VERIFY,
        mode,
        acceptance="python -B acceptance.py",
    )
    await factory.wait(run["id"])
    assert run["state"] == "review", run["error"]
    assert not examples.library(factory.afs, run["scope"], False)
    await factory.apply(run["id"], mode)
    assert run["state"] == "applied" and not run["error"]
    if mode == "off":
        assert not run.get("owner_proof") and not examples.library(factory.afs, run["scope"], False)
        return
    assert run["owner_proof"] == dict(source="acceptance.py", tuples=[[[0, 0]]])
    import json
    from click.testing import CliRunner
    from kaos.cli.factory import factory as cli
    from kaos.harness.mcp_tools import dispatch

    summary = json.loads(
        dispatch(factory.afs, "harness_factory_show", dict(cwd=str(root), run_id=run["id"]))
    )
    output = CliRunner().invoke(
        cli, ["--db", str(root.parent / "k.db"), "show", run["id"], "--summary"]
    )
    assert output.exit_code == 0, output.output
    assert (
        summary["example_proof"]
        == json.loads(output.output)["example_proof"]
        == dict(count=1, source="project", status="pending" if mode == "review" else "active")
    )
    assert "qualified_examples" not in summary and "owner_proof" not in summary
    if mode == "review":
        assert not examples.library(factory.afs, run["scope"])
        examples.status(factory.afs, run["scope"], run["id"], "active")
    agents["b"] = Editor({"resume.py": original})
    later = factory.start(str(root), "Refactor", [dict(task="Refactor", model="b")], VERIFY, mode)
    await factory.wait(later["id"])
    assert later["state"] == "failed" and later["example_results"][0]["saved"]
    assert later["example_results"][0]["status"] == "failed"
