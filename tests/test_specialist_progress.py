"""Local evolution controls, end-to-end contribution controls and public redaction."""

import json
from pathlib import Path
import time
import sys

import pytest
from click.testing import CliRunner

from kaos import Kaos
from kaos.cli.factory import factory
from kaos.harness import checks, evolution, evolution_policy as policy, evolution_repair as repair
from kaos.harness import evolution_cases as cases
from kaos.harness.factory import Factory
from kaos.harness.mcp_tools import dispatch
from kaos.harness.session import NativeBackend
from kaos.harness.workspace import detect_sandbox
from tests.test_component_agents import proposal
from tests.test_evolving_specialists import VERIFY, check, deliver, job
from tests.test_factory import Editor
from tests.test_harness_session import ScriptedRouter

isolated = pytest.mark.skipif(detect_sandbox() == "none", reason="requires offline sandbox")


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    folder = tmp_path / "work"
    folder.mkdir()
    (folder / "calc.py").write_text("def old():return 0\ndef new():return 3\n")
    (folder / "one.py").write_text("import calc\ndef price():\n    return calc.old()\n")
    db = Kaos(str(tmp_path / "local.db"))
    try:
        yield Factory(db, None), str(folder)
    finally:
        db.close()


def configure(project, mode, limit=8):
    return evolution.manage(*project, "configure", mode=mode, limit=limit, approved=True)


def test_folder_consent_daily_limit_and_stale_plans(project, tmp_path, monkeypatch):
    service, root = project
    assert not evolution.dashboard(*project)["policy"]["configured"]
    with pytest.raises(ValueError, match="Approve"):
        evolution.manage(*project, "configure", mode="auto", limit=10)
    for limit in [-1, 0, 3.14, True, 101, "auto"]:
        with pytest.raises(ValueError, match="daily limit"):
            configure(project, "auto", limit)
    with pytest.raises(ValueError):
        configure(project, "unbounded")
    old = evolution.select(*project, [job("one")], VERIFY, check("one"), "review")["assignments"]
    p = configure(project, "review", 2)["policy"]
    assert p["configured"] and p["used"] == 0
    assert policy.read(service, tmp_path)["mode"] == "off"
    with pytest.raises(ValueError, match="limits"):
        evolution.select(*project, [job("one")], VERIFY, check("one"), "auto")
    with pytest.raises(ValueError, match="selection changed"):
        evolution.validate(*project, old, VERIFY, check("one"))
    jobs = evolution.select(*project, [job("one")], VERIFY, check("one"), "review")["assignments"]
    with pytest.raises(ValueError, match="limit reached"):
        policy.reserve(service, root, jobs * 3, p["revision"])
    assert policy.read(*project)["used"] == 0
    policy.reserve(*project, jobs * 2, p["revision"])
    assert policy.read(*project)["used"] == 2
    with pytest.raises(ValueError, match="limit reached"):
        policy.reserve(*project, jobs, p["revision"])
    configure(project, "off")
    with pytest.raises(ValueError, match="limits"):
        evolution.validate(*project, jobs, VERIFY, check("one"))
    with pytest.raises(ValueError, match="settings changed"):
        policy.reserve(*project, jobs, p["revision"])
    assert configure(project, "review", 2)["policy"]["used"] == 2
    tomorrow = time.time() + 86400
    monkeypatch.setattr(time, "time", lambda: tomorrow)
    assert policy.read(*project)["used"] == 0


def test_levels_use_evidence_and_two_windows(monkeypatch):
    now = time.time()
    ok = dict(verdict="verified", repeat=True, control=True, efficient=True, feedback=None, at=now)
    failed = dict(
        verdict="failed", repeat=False, control=False, efficient=False, feedback=None, at=now
    )
    assert policy.progress([ok] * 5)["level"] == 0
    assert policy.progress([ok] * 6)["level"] == 1
    assert policy.progress([ok] * 26)["level"] == 3
    assert policy.progress([ok] * 70)["level"] == 4
    assert policy.progress([dict(ok, feedback="accept")] * 51)["level"] == 5
    assert policy.progress([failed] * 3 + [ok] * 26)["level"] == 3
    assert policy.progress([failed] * 9 + [ok] * 26)["level"] < 3
    assert policy.progress([dict(ok, repeat=False, control=False)] * 10)["level"] == 0
    monkeypatch.setattr(time, "time", lambda: now + policy.MAX_AGE + 1)
    assert policy.progress([ok] * 60) == dict(score=None, level=0, levels=[], stale=True)


@pytest.mark.parametrize("path", ["a.py", "a.ts", "a.java", "a.rb", "a.go", "a.rs", "a.swift"])
def test_decline_uncertain_corrections(path):
    from kaos.harness.repeated import replacement

    before = "x = calc.old(1)\n"
    after = "x = calc.new(1)\n"
    rule = replacement(path, before, after)
    assert repair.rewrite(rule, path, before) == after
    for example in [
        after,
        before * 2,
        before + after,
        'msg="calc.old(1)"',
        "x=calc.old(1",
        "calc.old(1))",
        "foo.calc.old(1)",
        "calc.old(\n",
    ]:
        assert repair.rewrite(rule, path, example) is None
    assert (
        repair.rewrite(checks.Rule("lib", "call", "calc.old", replacement="calc.new"), path, before)
        is None
    )


@isolated
@pytest.mark.asyncio
async def test_revocation_and_recovery(project):
    service, root = project
    configure(project, "review")
    run = await deliver(project, "one", "review")
    assert run["state"] == "review", run["error"]
    assert policy.read(*project)["used"] == 1
    configure(project, "off")
    with pytest.raises(ValueError, match="settings changed"):
        await service.apply(run["id"], "auto")
    assert "calc.old()" in (Path(root) / "one.py").read_text()
    assert not evolution.overview(*project)


@isolated
@pytest.mark.asyncio
async def test_failed_approval_only_restores_this_project(project, tmp_path):
    service, root = project
    configure(project, "evaluate")
    cmd = check("one")
    plan = evolution.select(*project, [job("one")], VERIFY, cmd, "evaluate")
    service.backend = lambda _: Editor({"one.py": "def price(): return 7\n"})
    run = service.start(root, "Calculate", plan["assignments"], VERIFY, "review", acceptance=cmd)
    await service.wait(run["id"])
    item = evolution.overview(*project)[0]
    assert item["rollback"] and item["failed"] == 1
    with pytest.raises(ValueError):
        evolution.manage(service, tmp_path, "restore", key=item["id"], approved=True)
    with pytest.raises(ValueError, match="verified delivery"):
        evolution.manage(*project, "accept", key=item["id"], run=run["id"], approved=True)
    state = evolution.manage(*project, "restore", key=item["id"], approved=True)
    assert state["specialists"][0]["status"] == "evaluating"


@isolated
@pytest.mark.asyncio
@pytest.mark.parametrize("automatic", [False, True])
async def test_rule_discovery_holdout_promotion_and_rejection(project, automatic):
    service, root = project
    configure(project, "auto", limit=10)
    final = f'"{sys.executable}" -B gate.py'

    def report():
        return {r["path"]: r for r in evolution.dashboard(*project)["specialists"]}

    async def correction(name, index, case=None):
        old = f"import calc\ndef price(item):\n    x = {index}\n    return calc.old() + x + item\n"
        if case is None:
            case = index
        (Path(root) / "gate.py").write_text(
            f"import {name}\nassert {name}.price({case}) == {3 + index + case}\n"
        )
        path = name + ".py"
        (Path(root) / path).write_text(old)
        plan = evolution.select(*project, [job(name)], VERIFY, final, "auto")
        service.backend = lambda _: Editor({path: old.replace("calc.old", "calc.new")})
        run = service.start(
            root, "Update price", plan["assignments"], VERIFY, "auto", acceptance=final
        )
        await service.wait(run["id"])
        assert run["state"] == "review", run["error"]
        await service.apply(run["id"], "auto")
        assert not run["error"], run["error"]
        return run

    await correction("one", 1)
    second = await correction("two", 2)
    assert not report()["one.py"]["candidate"]
    assert second["learned"][0]["status"] == "active"
    await correction("one", 3, case=1)
    assert not report()["one.py"]["candidate"], "New source and expected value, same case"
    third = await correction("one", 4)
    item = report()["one.py"]
    assert item["candidate"] and not item["active"]
    assert item["rule"]["target"] == "calc.old"
    key = item["id"]

    def act(name, **kwargs):
        return evolution.manage(*project, name, key=key, approved=True, **kwargs)

    with pytest.raises(ValueError):
        act("promote", candidate="outdated")
    if automatic:
        for index in (5, 6):
            await correction("one", index)
            assert not report()["one.py"]["active"]
        await correction("one", 7)
        agent = report()["one.py"]
        assert agent["level"] == 1 and agent["status"] == "active" and agent["confirmations"] >= 2
        return
    owner = Path(root) / "gate.py"
    original = owner.read_text()
    owner.write_text("assert True\n")
    with pytest.raises(ValueError, match="eligible revision"):
        act("promote", candidate=item["candidate"])
    owner.write_text(original)
    act("promote", candidate=item["candidate"])
    assert report()["one.py"]["status"] == "active"
    data = dispatch(
        service.afs, "harness_factory_workflow", {"goal": "inspect", "cwd": root, "evolution": True}
    )
    assert "calc" not in data and root not in data and "one.py" not in data
    assert json.loads(data)["policy"]["used"] == 4
    (Path(root) / "one.py").write_text(
        "# original\nimport calc\ndef price():\n    return calc.old()\n"
    )
    router = ScriptedRouter(
        [proposal("import calc\ndef price(item):\n    return calc.old()+item+4\n")]
    )
    service.backend = lambda _: NativeBackend(router)
    plan = evolution.select(*project, [job("one")], VERIFY, final, "auto")
    run = service.start(root, "Fix", plan["assignments"], VERIFY, "auto", acceptance=final)
    await service.wait(run["id"])
    assert run["state"] == "review", run["error"]
    assert len(router.seen) == 1 and "calc.new()" in run["patch"]
    assert "calc.old()" in (Path(root) / "one.py").read_text()
    act("accept", run=third["id"])
    assert report()["one.py"]["feedback"] == "accept"
    act("withdraw", run=third["id"])
    assert not report()["one.py"]["feedback"]
    act("reject", run=third["id"])
    assert report()["one.py"]["status"] == "rollback"
    act("restore")
    assert not report()["one.py"]["candidate"]
    act("retire")
    assert report()["one.py"]["status"] == "retired"
    act("restore")
    assert report()["one.py"]["status"] == "evaluating"


def test_cli_project_modes(tmp_path):
    runner = CliRunner()
    args = ["--db", str(tmp_path / "cli.db"), "evolution", "--cwd", str(tmp_path)]
    assert not json.loads(runner.invoke(factory, args).output)["policy"]["configured"]
    opts = ["--mode", "evaluate", "--limit", "3"]
    assert runner.invoke(factory, args + opts).exit_code != 0
    result = runner.invoke(factory, args + opts + ["--approve"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["policy"]["mode"] == "evaluate"
    assert json.loads(runner.invoke(factory, args).output)["policy"]["limit"] == 3


@pytest.mark.parametrize(
    "path,before,changed",
    [
        (
            "owner.py",
            "assert score(1)==5",
            "import math\n# other changes\nassert other( 1 ) == 10, 'message'",
        ),
        (
            "owner.mjs",
            "assert.deepEqual(score(1),5)",
            "// comment\nconst count=9; assert.strictEqual( other( 1 ), 10)",
        ),
        ("owner.ts", "expect(foo(1)).toEqual(2)", "expect( foo (1) ).toEqual(5);"),
    ],
)
def test_case_identity_excludes_layout_comments_and_expected_answers(path, before, changed):
    assert cases.case_id(path, before) and cases.case_id(path, before) == cases.case_id(
        path, changed
    )
    assert cases.case_id(path, before) != cases.case_id(path, before.replace("1", "2"))
    assert cases.case_id(path, before + "\n" + before) is None
    assert cases.case_id(path, before.replace("1", "x")) is None


def test_changed_evaluator_invalidates_proof(monkeypatch):
    from kaos.harness import regression

    prediction = dict(
        case="abc",
        test=regression.digest(b"assert foo(1)"),
        drafts={"rule": regression.digest(b"new")},
    )
    w = {"prediction": prediction}
    r = {"acceptance": "python -B decision.py"}
    monkeypatch.setattr(checks, "_source", lambda *a: "assert foo(1)")
    assert cases.verify(w, r, None, "after", "rule", "new") == dict(
        case="abc", predicted=True, evaluator=None
    )
    assert not cases.verify(w, r, None, "after", "rule", "other")["predicted"]
    monkeypatch.setattr(checks, "_source", lambda *a: "assert foo(2)")
    assert cases.verify(w, r, None, "after", "rule", "new") == {}
    assert cases.structural("x.js", "x = foo(1)") == cases.structural(
        "x.js", "// ignore\nx= foo(1)"
    )
    assert cases.structural("x.py", "x = foo(1)") == cases.structural("x.py", "x=foo(1) # ignore")
    for cmd in ["test", "python ../other.py", "python /external/root.py", "python C:/external/root.py", "python //server/share/root.py", "python x.py y.py"]:
        assert cases.test_path(cmd) is None


def test_approved_nested_call_without_learning_arbitrary_expressions():
    from kaos.harness.repeated import replacement

    rule = replacement("a.py", "api.old(1)\n", "api.new(1)\n")
    for code in ["return max(9, api.old(q))", "return 0 if n==0 else api.old(n)+6"]:
        before = f"def f(n, q):\n    {code}\n"
        after = before.replace("api.old", "api.new")
        assert replacement("a.py", before, after) is None
        assert repair.rewrite(rule, "a.py", before) == after
    for text in [
        "return x.api.old(q)",
        "return max(9, current.api.old(q))",
        "return max(9, 'api.old(1)')",
        "value = 1  # max(9, api.old(q))",
        "z = max(9, api.old(q))  # api.old",
        "z = max(9, api.old(q), api.new(q))",
        "from api import old as other\nx = other(2) + api.old(1)",
        "from api import new as other\nx = other(2) + api.old(1)",
        "from api import old as other\nz = other(9) # api.old(q)",
        "z = max(9, api.old(q)",
    ]:
        assert repair.rewrite(rule, "a.py", text) is None


def test_repair_confirmation_requires_a_direct_test_script():
    for cmd, path in [
        ("python3 -B tests/owner.py", "tests/owner.py"),
        ("/usr/bin/python3.13 owner.py", "owner.py"),
        ("node --test owner.mjs", "owner.mjs"),
        ("deno run owner.ts", "owner.ts"),
        ("go test owner.go", "owner.go"),
        ("./owner.py", "owner.py"),
    ]:
        assert cases.test_path(cmd) == path
    for cmd in [
        "python -c 'print(1)' owner.py",
        "python -O owner.py",
        "python -B owner.py extra",
        "python -m runner owner.py",
        "echo owner.py",
        "node -e test owner.js",
        "node owner.py",
        "python unrelated && cat owner.py",
    ]:
        assert cases.test_path(cmd) is None
    assert cases.case_id("owner.py", "if False: assert calc(9) == 17") is None
