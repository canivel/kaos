"""Fresh branch changes, alternate valid implementations and revised requirements.

Scripts stand in for the agents. Real unittest discovery, snapshots and Kaos
sessions decide whether a repair is necessary. No model scores are inferred.
"""
import pytest

from kaos.harness import checks, regression
from tests.test_regression_checks import configured, project  # noqa: F401


@pytest.mark.asyncio
@pytest.mark.parametrize("cases,baseline,broken,solution,equivalent", [
    # Highlight clips. Keep the left boundary, exclude the right.
    ([(0, False), (3, True), (9, False)],
     "x <= 9", "3 < x <= 9", "3 <= x < 9", "x in range(3, 9)"),
    # Count the cardboard tubes needed for posters, four per tube.
    ([(0, 0), (1, 1), (5, 2)],
     "max(1, (x + 3) // 4)", "x // 4", "(x + 3) // 4", "-(-x // 4)"),
    # Add a suffix only after the first repeated name.
    ([(0, 'clip'), (1, 'clip-2'), (2, 'clip-3')],
     "f'clip-{x+1}'", "'clip' if not x else f'clip-{x}'",
     "'clip' if not x else f'clip-{x+1}'", "'clip' + ('-' + str(x+1) if x else '')"),
])
async def test_stable_alternates_and_changed_requirements(
        project, cases, baseline, broken, solution, equivalent):
    _, ws = project

    def write(expr):
        return {"feature.py": f"def render(x):\n    return {expr}\n"}

    test = "import unittest\nfrom feature import render\nclass Feature(unittest.TestCase):\n"
    for i, (x, expected) in enumerate(cases):
        test += (f"    def test_case_{i}(self):\n"
                 f"        self.assertEqual(render({x}), {expected!r}, 'KAOS_EXPECT:case_{i}')\n")
    ws.write_text("feature.py", write(baseline)["feature.py"])
    ws.write_text("test_other.py", "import unittest\nclass Smoke(unittest.TestCase):\n"
                                  "    def test_math(self): self.assertEqual(1 + 1, 2)\n")
    async with configured(project, {**write(solution), "test_feature.py": test}) as s:
        await s.prompt("Fix the rendering bug.")
        [(rule, item)] = regression.active(s)
        assert rule.label == "case_0"
    (ws.root / rule.test).unlink()
    async with configured(project, write(equivalent)) as s:
        assert (await s.prompt("Simplify rendering.")).stop_reason == "end_turn"
        assert len(s.backend.prompts) == 1 and "case_" not in s.backend.prompts[0]
        assert s._replay_receipt
    async with configured(project, write(broken), write(solution)) as s:
        assert (await s.prompt("Refactor the implementation.")).stop_reason == "end_turn"
        assert len(s.backend.prompts) == 2 and "case_" not in s.backend.prompts[0]
        assert "test_feature.py" in s.backend.prompts[1]
        assert regression.active(s)[0][0] == rule
        assert checks.timeline(s.afs, s.scope)[0]["recent"][0]["fixed"]
        assert not (ws.root / rule.test).exists()
    # A deliberate revision of the contract requires review. A stale test
    # must never overwrite the new file or send the agent back to the old API.
    revision = test.replace("render(", "render_v2(").replace("import render", "import render_v2")
    async with configured(project, {rule.test: revision}) as s:
        assert (await s.prompt("Change the interface.")).stop_reason == "check_failed"
        assert len(s.backend.prompts) == 1
        assert (ws.root / rule.test).read_text() == revision
        s.bank.set_status(s.scope, item["entry_id"], "rejected")
    async with configured(project, {"feature.py": "def render_v2(x):\n    return " + equivalent + "\n"}) as s:
        assert (await s.prompt("Adapt the renderer.")).stop_reason == "end_turn"
        assert not regression.active(s) and len(s.backend.prompts) == 1
