"""A disputed answer alone must never authorize a repair."""

import pytest

from kaos.harness import acceptance_examples as checks, decision_cases
from tests.test_factory import Editor
from tests.test_factory_probes import sandbox
from tests.test_factory import setup  # noqa: F401

DOC = """source.py: history(xs) Return the sequence of visited ids.
report.py: names(xs) Uses history. Return distinct ids in order of last appearance."""


@pytest.mark.parametrize("order", ["first", "last"])
def test_relation_requires_matching_interfaces_and_an_exact_permutation(order):
    doc = DOC.replace("last", order)
    case = dict(file="report.py", call="names", args=[[1, 2, 1]], expect=[2, 1])
    source = decision_cases.order_source
    assert source(doc, case, [1, 2]) == ("source.py", "history", order)
    for modified in (
        doc + " Unless reset.",
        doc.replace("history(xs)", "history(other)"),
        doc.replace("Uses history", "Uses other"),
        doc + "\n" + doc,
    ):
        assert not source(modified, case, [1, 2])
    for invalid in ([1, 1], [1], [1, 3], [True, 2], [2, 1], [[1], 2], None):
        assert not source(doc, case, invalid)
    expected = [1, 2] if order == "first" else [2, 1]
    assert decision_cases.violates_order([1, 2, 1], order, expected)
    assert not decision_cases.violates_order([1, 2, 1], order, expected[::-1])
    assert not decision_cases.violates_order([1, 2], order, expected)


@sandbox
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode", ["retry", "disabled", "wrong_prediction", "manual", "mutates"]
)
async def test_probe_retries_the_caller_alone_and_only_with_verified_order(setup, mode):  # noqa: F811
    root, factory, agents = setup
    (root / "README.md").write_text(DOC)
    (root / "source.py").write_text("def history(xs):return []\n")
    (root / "report.py").write_text("def names(xs):return []\n")
    (root / "accept.py").write_text(
        "from source import history\nassert history([4]) == [4]\n"
    )
    helper = "def history(xs):return xs.copy()\n"
    if mode == "mutates":
        helper = "def history(xs):\n    out=xs.copy()\n    if len(xs)>2:xs.clear()\n    return out\n"
    expected = [2, 1, 3] if mode != "wrong_prediction" else [3, 1, 2]
    case = dict(file="report.py", call="names", args=[[1, 2, 1, 3]], expect=expected)
    impl = "from source import history\ndef names(xs):return "
    agents["a"] = Editor({"source.py": helper})
    agents["b"] = Editor(
        {"report.py": impl + "list(dict.fromkeys(history(xs)))\n"},
        {"report.py": impl + "list(dict.fromkeys(history(xs)[::-1]))[::-1]\n"},
    )
    jobs = [
        dict(
            task="Edit only source.py.",
            model="a",
            examples=[
                dict(file="source.py", call="history", args=[[2, 3]], expect=[2, 3])
            ],
        ),
        dict(
            task="Edit only report.py.",
            model="b",
            after=[1],
            examples=[case],
            prediction_ids=[] if mode == "manual" else [checks.prediction_id(case)],
        ),
    ]
    run = factory.start(
        str(root),
        "Implement all contracts in README.md.",
        jobs,
        "python3 -B -c 'import source'",
        "auto",
        acceptance="python3 -B accept.py",
        retry_acceptance=mode != "disabled",
    )
    await factory.wait(run["id"])
    assert len(agents["a"].prompts) == 1
    if mode == "retry":
        assert run["state"] == "review", run.get("error")
        assert run["recovery"]["rerun"] == [2]
        assert len(agents["b"].prompts) == 2
        assert "wrong order" in agents["b"].prompts[-1]
        assert "[2,1,3]" not in agents["b"].prompts[-1].replace(" ", "")
    else:
        assert len(agents["b"].prompts) == 1
        assert not run.get("recovery")
