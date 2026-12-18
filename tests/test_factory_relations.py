from types import SimpleNamespace

import pytest

from kaos.harness import decision_cases as checks, decision_inputs

STATE = """step.py: move(x,e) returns the resulting position.
run.py: advance(start,actions) applies move(start,action) to each action in actions in order. Return the final state."""
FACTS = [("move", [0, "right"], 1), ("move", [1, "left"], 0)]
CHOICE = "select.mjs: winner(rows) takes [name,price] pairs. Return the name of the first row with the lowest price."
FLOW = """a.py: trim(x) returns a normalized value.
b.py: parse(s) returns an integer.
c.py: read(raw) returns parse(trim(raw))."""


def derive(doc, facts, *, bad=None, saved=(), proposals=()):
    files = {k: v[0] for k, v in decision_inputs.interfaces(doc).items()}
    imports = {k: {files.get(k, "ambiguous.py")} for k, _, _ in facts}
    if bad:
        imports[bad].add("wrong.py")
    unit = SimpleNamespace(files=list(files.values()), examples=list(proposals))
    count = checks.derived_examples(doc, facts, [unit], saved, imports)
    assert count <= 3
    return [(c["call"], c["args"], c["expect"]) for c in unit.examples]


def test_state_transitions():
    assert derive(STATE, FACTS)[:2] == [
        ("advance", [0, ["right", "left"]], 0),
        ("advance", [1, ["left", "right"]], 1),
    ]
    assert not derive(STATE, FACTS, bad="move")
    assert not derive(STATE + " Unless already done.", FACTS)
    assert not derive(STATE, FACTS + [("move", [1, "left"], -1)])
    assert not derive(STATE, FACTS + [("advance", [0, ["right", "left"]], 8)])
    saved = [dict(examples=[dict(file="step.py", call="move", args=[0, "right"], expect=7)])]
    assert not derive(STATE, FACTS, saved=saved)


def test_competing_rows():
    facts = [("winner", [[["j", 3], ["m", 1]]], "m")]
    assert derive(CHOICE, facts) == [
        ("winner", [[["m", 3], ["j", 3]]], "m"),
        ("winner", [[["j", 3], ["m", 3]]], "j"),
        ("winner", [[["m", 1], ["j", 3]]], "m"),
    ]
    assert derive(CHOICE.replace("first", "last"), facts)[0][2] == "j"
    assert not derive(CHOICE.replace("lowest", "highest"), facts)
    assert not derive(CHOICE + " Exclude expired entries.", facts)
    assert not derive(CHOICE.replace("price]", "name]"), facts)
    assert not derive(CHOICE, [("winner", [[["j", True], ["m", 1]]], "j")])


def test_pipeline_requires_unambiguous_grounded_calls():
    facts = [("trim", [" 1 "], "1"), ("parse", ["1"], 1)]
    assert derive(FLOW, facts) == [("read", [" 1 "], 1)]
    assert not derive(FLOW, facts[:1])
    assert not derive(FLOW.replace("b.py", "b.mjs"), facts)
    assert not derive(
        FLOW.replace("parse(trim(raw))", "read(trim(raw))"), facts + [("read", ["1"], 1)]
    )
    assert not derive(FLOW, facts, bad="parse")
    assert not derive(FLOW + "\nd.py: trim(x) other", facts)
    assert not derive(FLOW + " unless invalid.", facts)
    assert not derive(FLOW.replace("trim(raw)", "trim(other)"), facts)
    assert not derive(FLOW, [("trim", [1], True), ("parse", [1], 4)])
    assert not derive(FLOW, [("trim", [1], 1.0), ("parse", [1], 4)])


def test_hold_slots_and_grounded_proposal():
    facts = [("trim", [" 1 "], "1"), ("parse", ["1"], 1)]
    proposals = [dict(file="c.py", call="read", args=[x], expect=0) for x in (" a ", " b ", " c ")]
    assert derive(FLOW, facts, proposals=proposals)[-1] == ("read", [" 1 "], 1)
    assert proposals[-1]["args"] == [" c "]
    proposals[0]["args"] = [" 1 "]
    assert len(derive(FLOW, facts, proposals=proposals)) == 3


def test_no_generated_answers_or_copied_instructions():
    doc = "a.py: load(events) tracks cumulative state. PRIVATE\nb.py: result(events,n) uses load. Return result."
    facts = [("result", [["a", "b"], 3], "secret-output")]
    probe = checks.challenge(doc, facts)
    assert '["load",[["a","b","a"]]]' in probe and '["result",[["a","b","a"],3]]' in probe
    assert "secret-output" not in probe and "PRIVATE" not in probe
    assert not checks.challenge(doc.replace("cumulative state", "events"), facts)
    assert not checks.challenge(doc + "\nf.py: result(events,n) also returns state.", facts)
    assert not checks.challenge(doc, facts + [("result", [["a", "b", "a"], 3], 0)])


def test_choice_probe_limits():
    doc = "a.py: lowest(rows) returns the minimum price."
    assert "competing records" in checks.challenge(doc, [("lowest", [[["abc", 2]]], 0)])
    assert not checks.challenge(doc + " Unique ids.", [("lowest", [[["abc", 2]]], 0)])
    assert not checks.challenge(doc, [("lowest", [[["abc", True]]], 0)])
    assert not checks.challenge(doc, [("lowest", [[["x" * 200, 2]]], 0)])


@pytest.mark.asyncio
@pytest.mark.parametrize("suffix", ["py", "mjs"])
async def test_state_end_to_end(tmp_path, monkeypatch, suffix):
    import json
    import shutil
    from kaos import Kaos
    from kaos.harness.session import NativeBackend
    from kaos.harness.factory import Factory
    from kaos.harness.workspace import detect_sandbox
    from tests.test_factory import Editor
    from tests.test_harness_session import ScriptedRouter, reply

    if detect_sandbox() == "none" or suffix == "mjs" and not shutil.which("node"):
        pytest.skip("Offline sandbox required")
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "project"
    root.mkdir()
    module = "run." + suffix
    (root / "README.md").write_text(STATE.replace(".py", "." + suffix))
    (root / module).write_text("")
    (root / "smoke.py").write_text(
        f"from pathlib import Path\nassert Path('{module}').stat().st_size\n"
    )
    if suffix == "py":
        (root / "step.py").write_text("def move(x,e):return x+(1 if e=='right' else -1)\n")
        owner = "from step import move\nassert move(0,'right')==1\nassert move(1,'left')==0\n"
        code = "from step import move\ndef advance(start,actions):\n    for e in actions:start=move(start,e)\n    return start\n"
        bug = code.replace("in actions:", "in actions[:1]:")
    else:
        (root / "step.mjs").write_text("export function move(x,e){return x+(e==='right'?1:-1)}")
        script = """import assert from 'node:assert/strict';import {move} from './step.mjs';assert.equal(move(0,"right"),1);assert.equal(move(1,"left"),0);"""
        owner = f"import subprocess\nsubprocess.run(['node','--input-type=module','-e',{script!r}],check=True)\n"
        code = "import {move} from './step.mjs';export function advance(s,events){return events.reduce(move,s)}"
        bug = code.replace("events.reduce", "events.slice(0,1).reduce")
    (root / "owner.py").write_text(owner)
    router = ScriptedRouter([reply(json.dumps(dict(units=[dict(brief="batch", files=[module])])))])
    db = Kaos(str(tmp_path / "test.db"))
    try:
        service = Factory(db, lambda _: NativeBackend(router, model="local"))
        goal = "Implement all contracts in README.md."
        command = "python3 -B owner.py"
        plan = await service.plan(str(root), goal, "local", "auto", acceptance=command)
        assert len(router.seen) == 1
        assert plan["example_audit"]["derived"] == 3
        for patch, expected in [(bug, "failed"), (code, "review")]:
            service.backend = lambda _, patch=patch: Editor({module: patch})
            run = service.start(
                str(root),
                goal,
                plan["assignments"],
                "python3 -B smoke.py",
                "auto",
                acceptance=command,
            )
            await service.wait(run["id"])
            assert run["state"] == expected, run.get("error")
            assert all(g["passed"] for g in run["gates"])
            assert not run.get("disputed_examples")
    finally:
        db.close()


def test_generated_checks_against_independent_evaluators():
    from random import Random

    rng = Random(2451)
    for i in range(100):
        start, x, y = rng.sample(range(-200, 201), 3)
        facts = [("move", [start, x], start + x), ("move", [start + x, y], start + x + y)]
        checks = derive(STATE, facts)
        assert any(len(args[1]) == 2 for _, args, _ in checks)
        for _, (state, events), expected in checks:
            assert state + sum(events) == expected

        order = "first" if i % 2 else "last"
        direction = "highest" if i % 4 < 2 else "lowest"
        choice = CHOICE.replace("first", order).replace("lowest", direction)
        rows = [[str(k), n] for k, n in enumerate([start, x, y])]

        def solve(items):
            rank = sorted(v for _, v in items)[-1 if direction == "highest" else 0]
            return [k for k, v in items if v == rank][0 if order == "first" else -1]

        checks = derive(choice, [("winner", [rows], solve(rows))])
        assert len(checks) == 3
        for _, (items,), expected in checks:
            assert solve(items) == expected

        raw = f" {x} "
        facts = [("trim", [raw], str(x)), ("parse", [str(x)], x)]
        assert derive(FLOW, facts) == [("read", [raw], int(raw.strip()))]


def test_keep_both_tie_directions_without_displacing_another_export():
    facts = [("winner", [[["b", 4], ["a", 7]]], "b")]
    separate = dict(file="helper.mjs", call="helper", args=[12], expect=7)
    same = dict(file="select.mjs", call="winner", args=[[["c", 2]]], expect="c")
    other = dict(same, args=[[["d", 5]]], expect="d")
    proposals = [separate, same, other]
    cases = derive(
        CHOICE + "\nhelper.mjs: helper(n) returns an integer.",
        facts,
        proposals=proposals,
    )
    assert cases == [
        ("helper", [12], 7),
        ("winner", [[["a", 4], ["b", 4]]], "a"),
        ("winner", [[["b", 4], ["a", 4]]], "b"),
    ]
    assert derive(CHOICE, facts, proposals=proposals, saved=[dict(examples=[same])])[1] == (
        "winner",
        same["args"],
        "c",
    )


def test_reuse_a_duplicate_planner_slot_without_changing_project_or_saved_tests():
    facts = [("trim", [" 1 "], "1"), ("parse", ["1"], 1)]
    proposals = [
        dict(file=f, call=n, args=["0"], expect=e)
        for f, n, e in (("a.py", "trim", "0"), ("b.py", "parse", 0), ("c.py", "read", 0))
    ]
    assert derive(FLOW, facts, proposals=proposals)[-1] == ("read", ["0"], 0)
    facts.append(("read", ["0"], 0))
    assert derive(FLOW, facts, proposals=proposals) == [
        ("trim", ["0"], "0"),
        ("parse", ["0"], 0),
        ("read", [" 1 "], 1),
    ]
    assert derive(FLOW, facts, proposals=proposals, saved=[dict(examples=[proposals[-1]])])[-1] == (
        "read",
        ["0"],
        0,
    )


def test_join_across_branches_requires_shared_inputs_and_exact_intermediates():
    doc = """a.py: left(item) returns one identifier.
b.py: right(item) returns another identifier.
c.py: pair(a,b,region) joins two identifiers in the given region.
d.py: route(region,item) Return pair(left(item), right(item), region)."""
    facts = [("left", ["x"], 1), ("left", ["y"], 1), ("right", ["y"], 2),
             ("pair", [1, 2, "eu"], "ok")]
    assert derive(doc, facts) == [("route", ["eu", "y"], "ok")]
    assert not derive(doc, facts[::2] + facts[-1:])
    assert not derive(doc, facts, bad="right")
    assert not derive(doc, facts + [("right", ["y"], 3)])
    assert not derive(doc, facts[:-1] + [("pair", [True, 2, "eu"], "ok")])
    assert not derive(doc.replace("region,item", "region,item,extra"), facts)
    assert not derive(doc.replace("pair(left", "pair(other.left"), facts)
    assert not derive(doc.replace("right(item),", "right(item) or 0,"), facts)
    assert not derive(doc.replace("region).", "region). Unless invalid."), facts)


def test_only_project_facts_may_close_a_long_chain():
    doc = FLOW.replace("parse(trim(raw))", "format_id(parse(trim(raw)))")
    doc += "\nd.py: format_id(n) formats the identifier."
    facts = [("trim", [" a "], "a"), ("parse", ["a"], 7), ("format_id", [7], "ref-7")]
    assert derive(doc, facts) == [("read", [" a "], "ref-7")]
    guess = dict(file="b.py", call="parse", args=["a"], expect=7)
    assert derive(doc, facts[::2], proposals=[guess]) == [("parse", ["a"], 7)]
    assert not derive(doc, facts, saved=[dict(examples=[dict(guess, expect=8)])])


def test_steps_can_carry_nested_state_beyond_the_second_transition():
    facts = [("move", [{"pos": i}, ["step", i]], {"pos": i+1}) for i in range(3)]
    assert ("advance", [{"pos": 0}, [["step", i] for i in range(3)]], {"pos": 3}) in derive(STATE, facts)
    broken = facts[:2] + [("move", [{"pos": 2.0}, ["step", 2]], {"pos": 3})]
    assert not any(len(a[1]) > 2 for _, a, _ in derive(STATE, broken))
