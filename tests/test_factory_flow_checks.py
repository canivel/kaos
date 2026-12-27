"""Dependent workers must preserve the state of each independent project instance."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from kaos.harness import flow_checks as flow
from kaos.harness.factory import Factory
from kaos.harness.workspace import detect_sandbox
from tests.test_factory import Editor
from tests import test_factory_review as fixture

project = fixture.project
GOAL = "Update the editor. Sessions must remain isolated. Queries are read-only."
SOURCE = """from buffer import start as new
from write import add
from remove import undo
from display import show
a = new()
add(a, ('one', -1))
add(a, ('three', 3))
undo(a)
assert show(a) == [('one', -1)]
b = new()
add(b, ('two', 2))
assert show(b) == [('two', 2)]
"""
CODE = {
    "buffer.py": "def start(): return []\n",
    "write.py": "def add(a,v): a.append(v)\n",
    "remove.py": "def undo(a): a.pop()\n",
    "display.py": "def show(a): return a.copy()\n",
}
GRAPH = [[], [1], [1], [2, 3]]
WORKERS = [
    dict(number=i, files=[name], inputs=inputs)
    for i, (name, inputs) in enumerate(zip(CODE, [[], [1], [1], [1, 2, 3]], strict=True), 1)
]


@pytest.mark.parametrize(
    "change",
    [
        "a = new(unknown)",
        "a = new(*args)",
        "a = new()\nif True: pass",
        "a = new()\na = new()",
        "a = new()\nadd(a, b)",
        "a = new()\nprint(a)",
        "a = new()\nassert False",
        "a = new()\nexec(a)",
        "a = new()\nadd = new()",
    ],
)
def test_no_dynamic_setup_or_ambiguous_names(change):
    assert flow.plan(SOURCE.replace("a = new()", change), WORKERS) is None


def test_requires_an_explicit_contract_and_two_linked_owner_traces():
    assert flow.requirements(GOAL) == (True, True)
    assert flow.requirements("Sessions are isolated except on restore.")[0] is False
    assert not flow.requirements("Do not isolate instances.")[0]
    assert flow.plan(SOURCE.partition("b = new()")[0], WORKERS) is None
    assert flow.plan(SOURCE, [dict(w, inputs=[]) for w in WORKERS]) is None
    assert flow.plan(SOURCE, WORKERS[:-1]) is None
    assert flow.plan(SOURCE, WORKERS)[1] == sorted(CODE)


@pytest.mark.asyncio
@pytest.mark.skipif(detect_sandbox() == "none", reason="offline runner required")
@pytest.mark.parametrize("defect", ["clean", "leak", "mutate", "optout"])
async def test_joined_state_after_green_acceptance(project, defect):
    root, desk = project
    (root / "smoke.py").write_text("assert 1\n")
    (root / "acceptance.py").write_text(SOURCE)
    code = CODE.copy()
    if defect in ("leak", "optout"):
        code["buffer.py"] = "def start(cache=[]): cache.clear(); return cache\n"
    if defect == "mutate":
        code["display.py"] = "def show(a): old=a.copy(); a.clear(); return old\n"
    agents = {p: Editor({p: v}) for p, v in code.items()}
    service = Factory(desk.afs, agents.__getitem__)
    job = service.start(
        str(root),
        GOAL if defect != "optout" else "Update the editor.",
        [
            dict(task=f"Implement {p}", model=p, after=parents)
            for p, parents in zip(code, GRAPH, strict=True)
        ],
        "python -B smoke.py",
        "review",
        acceptance="python -B acceptance.py",
    )
    run = await service.wait(job["id"])
    assert run["state"] == ("review" if defect in ("clean", "optout") else "failed"), run.get(
        "error"
    )
    assert run["gates"][-1]["passed"]
    assert not (root / "buffer.py").exists() and not (root / ".kaos_flow.py").exists()
    if defect == "optout":
        assert not run.get("state_checks")
        return
    (check,) = run["state_checks"]
    assert "three" not in repr(check)
    assert check["traces"] == 2 and check["files"] == sorted(CODE)
    assert check["status"] == ("passed" if defect == "clean" else "failed")
    if defect == "clean":
        import json
        from click.testing import CliRunner
        from kaos.cli.factory import show
        from kaos.harness.mcp_tools import dispatch

        cli = CliRunner().invoke(show, [run["id"], "--summary"], obj=(service, "review"))
        assert cli.exit_code == 0, cli.exception
        mcp = dispatch(desk.afs, "harness_factory_show", dict(cwd=str(root), run_id=run["id"]))
        for data in (json.loads(cli.output), json.loads(mcp)):
            assert data["state_checks"] == [check]
            assert "patch" not in data
    else:
        assert check["scenario"] == 1
    if defect == "mutate":
        assert "read-only" in check["reason"]


@pytest.mark.asyncio
async def test_no_permission_or_changed_test(monkeypatch):
    session = SimpleNamespace(hooks=None, workspace=None, permissions=None)
    run = dict(
        goal=GOAL,
        workers=WORKERS,
        files=list(CODE),
        acceptance="python acceptance.py",
        gates=[dict(worker=0, passed=True, exit=0)],
    )
    read = AsyncMock(return_value=SOURCE)
    monkeypatch.setattr(flow.factory_inputs, "_read", read)
    monkeypatch.setattr(flow.regression, "_permit", AsyncMock(return_value=False))
    await flow.verify(session, dict(run, files=["acceptance.py"]), None, lambda: None)
    await flow.verify(session, dict(run, gates=[]), None, lambda: None)
    read.assert_not_awaited()
    with pytest.raises(ValueError, match="permissions"):
        await flow.verify(session, run, None, lambda: None)
    assert run["state_checks"][0]["status"] == "unverified"
