"""A focused worker can produce a runnable check with a pair of literal examples."""

import ast

import pytest

from kaos.harness import contract_examples as examples, focused, regression
from tests.test_focused_fixes import COMMAND, offline, project, session  # noqa: F401
from tests.test_harness_harbor import ScriptedRouter, reply

FILE = focused.Target("tally.py", "", "test_tally.py")
STUB = "def total(start, change): return None\n"
GOOD = "def total(start, change): return start + change\n"
CONTRACT = examples.contract(FILE, STUB, COMMAND)
CASES = "assert total(4, 2) == 6\nassert total(1, -1) == 0\n"


def proposal(cases=CASES, code=GOOD):
    return f"```python\n{code}```\n```python\n{cases}```"


def test_literals_become_labeled_examples():
    code, cases = CONTRACT.parse([GOOD, CASES])
    assert code == GOOD.encode()
    rendered = CONTRACT.render(cases)
    ast.parse(rendered)
    assert b"KAOS_EXPECT:total_contract" in rendered
    assert b"from tally import total as subject" in rendered


@pytest.mark.parametrize(
    "bad",
    [
        "assert total(1, 2) == 1+2",
        "assert other(1, 2) == 3",
        "assert total(1, 2) is True",
        "assert total(1, 2) == arbitrary()",
        "assert total(1, 2) == 1e999",
        "assert total(1, 2) == 3 == 3",
        "assert total(1) == 4",
        "assert total(1, 2, 3) == 4",
        "assert total(4, 2) == 7",
        "print(total(1, 2))",
    ],
)
def test_cannot_inject_test_statements_or_ambiguous_examples(bad):
    with pytest.raises(ValueError):
        CONTRACT.parse([GOOD, CASES + bad])


def test_compact_path_is_limited_to_explicit_simple_templates():
    for code in [
        GOOD,
        "def f(x=4): pass",
        "class A: pass",
        "def total(a,b): return [1]",
        "@other\ndef total(a,b): pass",
        "def f(): pass",
        "def f(x): yield 9",
    ]:
        assert examples.contract(FILE, code, COMMAND) is None
    assert examples.contract(FILE, STUB, "pytest") is None
    for new in ("def total(start, delta): pass", "def different(start, change): return 0"):
        with pytest.raises(ValueError):
            CONTRACT.parse([new, CASES])


@pytest.mark.asyncio
@pytest.mark.parametrize("retry", ["none", "recalculate", "contradiction", "drop", "invalid"])
async def test_verified_assignment_or_safe_stop(project, retry):  # noqa: F811
    offline(project)
    ws = project[1]
    ws.write_text(FILE.path, STUB)
    bad = CASES.replace("== 6", "== 5")
    prompts = [reply(proposal(CASES if retry == "none" else bad))]
    if retry != "none":
        second = {
            "recalculate": CASES,
            "contradiction": bad,
            "invalid": "not_a_test()\n",
            "drop": CASES.replace("4, 2", "3, 3"),
        }[retry]
        prompts.append(reply(proposal(second)))
    router = ScriptedRouter(prompts)
    async with session(project, router) as s:
        s.factory_assignment = (
            "Fix tally.py. Add the signed change to start. Add a unittest in test_tally.py."
        )
        result = await s.prompt(s.factory_assignment)
        assert router.tools_seen == ([[]] if retry == "none" else [[], []])
        if retry in {"none", "recalculate"}:
            assert result.stop_reason == "end_turn"
            assert ws.read_text(FILE.path) == GOOD
            assert "KAOS_EXPECT:total_contract" in ws.read_text(FILE.test)
            assert len(regression.active(s)) == 1
        else:
            assert result.stop_reason == "check_failed"
            assert ws.read_text(FILE.path) == STUB
            assert not (ws.root / FILE.test).exists()
            assert not regression.active(s)


def test_repair_reports_only_failed_indices():
    _, cases = CONTRACT.parse([GOOD, CASES])
    advice = CONTRACT.repair(cases, "Traceback: fixture detail (args=(1, -1))\n70 != 0")
    assert "numbers 2." in advice and "70" not in advice and "fixture" not in advice
    assert "distinguishing" in CONTRACT.repair(cases, "New test did not fail")


def test_none_and_boolean_results_use_the_same_equality_grammar():
    _, cases = CONTRACT.parse([GOOD, "assert total(1, 2) == None\nassert total(2, 3) == False"])
    assert list(cases.values()) == ["None", "False"]
    with pytest.raises(ValueError, match="=="):
        CONTRACT.parse([GOOD, "assert total(1, 2) is None\nassert total(2, 3) is False"])
