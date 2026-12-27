"""Unrelated callers and changed wording must keep their original behavior."""

import pytest

from kaos.harness import flow_checks, neutral_changes as neutral
from kaos.harness.factory import Factory
from kaos.harness.workspace import detect_sandbox
from tests.test_factory import Editor
from tests import test_factory_review as fixture

project = fixture.project
RULE = "crop.py erase(doc, begin, end): Remove all highlights overlapping [begin, end) with positive length. begin <= end."
GOAL = "Editors for documents. Instances are isolated. Queries are read-only. " + RULE
TEST = """from editor import create
from markers import mark
from crop import erase
from viewer import render
a=create()
mark(a,4,12)
erase(a,15,20)
assert render(a)==[(4,12)]
b=create()
mark(b,-5,-1)
erase(b,-3,1)
assert render(b)==[]
"""


def test_equal_identities_are_not_ranges():
    traces = flow_checks.parse(TEST)
    assert ("crop", "erase", (8, 8)) in neutral.probes(RULE, traces)[0]
    contract = "erase(doc, src, dst): If src == dst, do nothing."
    assert neutral.probes(contract, traces)[0] == [("crop", "erase", (15, 15))]
    assert not any(neutral.probes(RULE.replace("crop.py", "shift.py"), traces))


@pytest.mark.parametrize(
    "text",
    [
        RULE.replace("<=", "<"),
        RULE.replace("positive", "non-negative"),
        RULE.replace("end)", "end]"),
        RULE.replace("begin, end)", "begin, length)"),
        RULE + " Also record the change.",
        RULE + " Unless the list is empty.",
        RULE + "\n" + RULE,
        RULE + "\nThis requires an audit.",
    ],
)
def test_uncertain_contract_abstains(text):
    assert not neutral.rules(text)


@pytest.mark.asyncio
@pytest.mark.skipif(detect_sandbox() == "none", reason="offline runner required")
@pytest.mark.parametrize(
    "example,bug",
    [("annotations", True), ("annotations", False), ("credits", True), ("credits", False)],
)
async def test_neutral_replay_after_clean_project_tests(project, example, bug):
    root, desk = project
    (root / "smoke.py").write_text("assert True\n")
    goal = GOAL
    if example == "annotations":
        (root / "acceptance.py").write_text(TEST)
        code = {
            "editor.py": "def create(): return []",
            "markers.py": "def mark(doc,lo,hi): doc.append((lo,hi))",
            "crop.py": "def erase(doc,begin,end): doc[:]=[(a,b) for a,b in doc if not ("
            + ("a<end and begin<b" if bug else "max(a,begin)<min(b,end)")
            + ")]",
            "viewer.py": "def render(doc): return list(doc)",
        }
    else:
        goal = "Accounts must be isolated. Reads are read-only.\ncredits.py add(account, amount): If amount is zero, leave state unchanged."
        (root / "acceptance.py").write_text("""from wallet import new
from credits import add
from reports import balance
x=new()
add(x,7)
assert balance(x)==7
y=new()
add(y,12)
assert balance(y)==12
""")
        code = {
            "wallet.py": "def new(): return [0]",
            "credits.py": "def add(x,n): x[0]+=" + ("(n or 1)" if bug else "n"),
            "reports.py": "def balance(x): return x[0]",
        }
    agents = {p: Editor({p: v + "\n"}) for p, v in code.items()}
    service = Factory(desk.afs, agents.__getitem__)
    job = service.start(
        str(root),
        goal,
        [dict(task=f"Implement {p}", model=p, after=[i] if i else []) for i, p in enumerate(code)],
        "python -B smoke.py",
        "review",
        acceptance="python -B acceptance.py",
    )
    run = await service.wait(job["id"])
    assert run["gates"][-1]["passed"]
    assert run["state"] == ("failed" if bug else "review"), run.get("error")
    (check,) = run["state_checks"]
    assert check["neutral_checks"] >= 2
    if bug:
        assert "no effect" in check["reason"]


def test_locality_clause_does_not_change_the_boundary():
    text = RULE.replace("overlapping", "intersecting") + " No effect on other annotations."
    assert neutral.rules(text) == neutral.rules(RULE)
    assert "equal endpoints" in neutral.hint(text, "crop.py")
    assert not neutral.hint(text, "viewer.py")
    assert not neutral.hint(text.replace("<=", "<"), "crop.py")
