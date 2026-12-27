# ruff: noqa: F401, F811
import pytest
from kaos.harness.assertion_feedback import examples, Examples
from kaos.harness.incremental import Verification
from tests.test_delivery import setup, shell, reply, afs, repo, _kaos_home

SOURCE = """from calc import combine
assert combine((2,3)) == 5
assert combine((-1,1)) == 0
"""


@pytest.mark.parametrize(
    "text",
    [
        "",
        "from calc import *\nassert f() == 1",
        SOURCE + "print(1)",
        SOURCE.replace("(2,3)", "call()"),
        SOURCE.replace("2,3", "1,'secret'"),
        SOURCE.replace("== 5", "!= 5"),
        SOURCE.replace("== 5", "== 5, 'comment'"),
        SOURCE.replace("calc", "nested.calc"),
        SOURCE.replace("combine\n", "combine as f\n"),
        SOURCE.replace("(-1,1)", "(a,1)"),
        SOURCE.replace("3)", "3**999)"),
    ],
)
def test_does_not_replay_dynamic_or_unrelated_code(text):
    assert examples(text) is None


def test_show_only_differences_and_drop_untrusted_strings():
    item = Examples("test.py", SOURCE, *examples(SOURCE), "python3")
    assert "combine((2, 3),) expected 5, returned 6" in item.compare("[6,0]")
    assert "(-1, 1)" not in item.compare("[6,0]")
    for value in ("[5,0]", "['secret',0]", "[6]", "bad", "0" * 1100):
        assert not item.compare(value)


def edit(body):
    return reply(
        calls=[("write_file", {"path": "calc.py", "content": f"def combine(t): return {body}\n"})]
    )


@pytest.mark.parametrize("enabled", [False, True])
async def test_replay_cannot_override_failing_suite(afs, repo, enabled):
    (repo / "test.py").write_text(SOURCE)
    (repo / "calc.py").write_text("def combine(t): return -4\n")
    s, r = setup(afs, repo, [edit("9"), reply("done")])
    async with s:
        result = await s.prompt(
            "repair", verification=Verification("python3 -B test.py", explain_assertions=enabled)
        )
        assert result.stop_reason == "check_failed"
        assert ("expected 5, returned 9" in str(r.seen[-1])) == enabled
        assert "returned 9" not in str(s.backend.conversation)


async def test_changing_actual_results_can_continue(afs, repo):
    (repo / "test.py").write_text(SOURCE)
    (repo / "calc.py").write_text("def combine(t): return -4\n")
    s, r = setup(afs, repo, [edit(str(i)) for i in range(1, 5)] + [edit("sum(t)"), reply("done")])
    async with s:
        result = await s.prompt(
            "repair",
            verification=Verification(
                "python3 -B test.py", attempts=10, recovery="guard", explain_assertions=True
            ),
        )
        assert result.stop_reason == "end_turn" and s._incremental.ok
        assert all(f"returned {n}" in str(r.seen[n]) for n in range(1, 5))
        assert "returned 4" not in str(r.seen[-1][-1])


async def test_denied_replay_does_not_weaken_gate(afs, repo):
    (repo / "test.py").write_text(SOURCE)
    (repo / "calc.py").write_text("def combine(t): return -4\n")
    s, r = setup(afs, repo, [edit("9"), reply("done")])
    async with s:
        original = s._decide
        decisions = []

        async def deny(title, *a, **kw):
            if title == "Inspect failed project examples":
                decisions.append(title)
                return False
            return await original(title, *a, **kw)

        s._decide = deny
        result = await s.prompt(
            "repair", verification=Verification("python3 -B test.py", explain_assertions=True)
        )
        assert decisions and result.stop_reason == "check_failed"
        assert "returned 9" not in str(r.seen[-1])


async def test_unstable_feedback_does_not_change_diagnostic(monkeypatch):
    values = iter(("one", "other"))

    async def observe(self, gate):
        return next(values)

    monkeypatch.setattr(Examples, "_observe", observe)
    item = Examples("test.py", SOURCE, *examples(SOURCE), "python3")
    assert await item.explain(None) == ""


async def test_repeating_same_values_still_stops(afs, repo):
    (repo / "test.py").write_text(SOURCE)
    (repo / "calc.py").write_text("def combine(t): return -4\n")
    s, r = setup(afs, repo, [edit(f"9 # revision {i}") for i in range(4)] + [reply("done")])
    async with s:
        res = await s.prompt(
            "repair",
            verification=Verification(
                "python3 -B test.py", attempts=10, recovery="guard", explain_assertions=True
            ),
        )
        assert res.stop_reason == "repair_stalled" and not s._incremental.ok
