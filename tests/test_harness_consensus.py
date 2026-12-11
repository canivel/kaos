"""Consensus builder: selection rule, race, converge, second opinion."""
import json
import os
import subprocess
import sys

import pytest

from kaos import Kaos
from kaos.harness.consensus import (Candidate, ConsensusBuilder, _labels, select,
                                    win_rates)
from kaos.harness.session import ACPBackend, Permissions, Session
from kaos.harness.acp import AgentSpec
from kaos.harness.workspace import Workspace

FAKE = os.path.join(os.path.dirname(__file__), "fake_acp_agent.py")
GOOD = "def add(a, b):\n    return a + b\n"
BAD = "def add(a, b):\n    return a - b - 0\n"
VERIFY = f"{sys.executable} -c \"from calc import add; assert add(2, 3) == 5\""


def spec(name, **env):
    return AgentSpec(name, [sys.executable, FAKE],
                     env={k: json.dumps(v) for k, v in env.items()})


@pytest.fixture(autouse=True)
def _kaos_home(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "kaos-home"))


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run("git add -A && git -c user.name=t -c user.email=t@t commit -qm init",
                   shell=True, cwd=root, check=True)
    return root


@pytest.fixture
def afs(tmp_path):
    k = Kaos(str(tmp_path / "k.db"))
    yield k
    k.close()


def builder(afs, repo, specs: dict):
    return ConsensusBuilder(afs, Workspace(repo, sandbox="none"),
                            backend_factory=lambda name: ACPBackend(specs[name]))


def cand(label, passed=None, diff="x", errors=0, error=None):
    return Candidate(label, f"agent-{label}", diff=diff, passed=passed,
                     tool_errors=errors, error=error)


def test_select_passing_beats_judge_preference():
    a, b = cand("A", passed=False), cand("B", passed=True)
    w, reason = select([a, b], ["A", "B"])
    assert w is b and "only one to pass" in reason


def test_select_uses_judge_among_passing_then_tiebreaks():
    a, b = cand("A", passed=True, diff="xxxx"), cand("B", passed=True, diff="x")
    assert select([a, b], ["A", "B"])[0] is a
    a, b = cand("A", passed=True, diff="xxxx"), cand("B", passed=True, diff="x")
    assert select([a, b], [])[0] is b                       # smaller diff
    a, b = cand("A", passed=True, diff="x", errors=2), cand("B", passed=True, diff="xxxx")
    assert select([a, b], None)[0] is b                     # fewer tool errors first


def test_select_ignores_broken_and_empty_candidates():
    assert select([cand("A", error="boom"), cand("B", diff="  ")], [])[0] is None
    a, b = cand("A", passed=None), cand("B", error="x")
    assert select([a, b], [])[0] is a


def test_labels_are_reproducible_per_run():
    assert _labels("run-1", 3) == _labels("run-1", 3)
    assert sorted(_labels("run-1", 3)) == ["A", "B", "C"]


async def test_race_applies_the_only_passing_candidate(afs, repo):
    specs = {"good": spec("good", FAKE_ACTIONS=[{"write": ["calc.py", GOOD]}]),
             "bad": spec("bad", FAKE_ACTIONS=[{"write": ["calc.py", BAD]}])}
    result = await builder(afs, repo, specs).race("fix add", ["bad", "good"],
                                                  verify_cmd=VERIFY)
    assert result.winner.agent == "good" and result.applied
    assert "only one to pass" in result.reason
    assert (repo / "calc.py").read_text() == GOOD
    by_agent = {c.agent: c for c in result.candidates}
    assert by_agent["good"].passed is True and by_agent["bad"].passed is False
    # every candidate is journaled; its diff is kept in its own VFS
    assert b"return a + b" in afs.read(by_agent["good"].session_id, "/consensus/candidate.diff")
    row = afs.conn.execute("SELECT mode, winner, finished_at FROM consensus_runs "
                           "WHERE run_id = ?", (result.run_id,)).fetchone()
    assert row[0] == "race" and row[1] == "good" and row[2]
    linked = afs.conn.execute("SELECT COUNT(*) FROM harness_sessions WHERE consensus_run_id = ?",
                              (result.run_id,)).fetchone()[0]
    assert linked == 2
    # worktrees are gone, the project's git has no stray worktrees
    out = subprocess.run(["git", "worktree", "list"], cwd=repo, capture_output=True, text=True)
    assert len(out.stdout.strip().splitlines()) == 1
    rates = {w["agent"]: w for w in win_rates(afs)}
    assert rates["good"]["wins"] == 1 and rates["bad"]["wins"] == 0


async def test_race_judge_ranks_blind_when_several_pass(afs, repo):
    alt = "def add(a, b):\n    result = a + b\n    return result\n"
    # the judge is the fake too: it ranks by letter, never seeing agent names
    for first in ("A", "B"):
        subprocess.run("git checkout -q -- .", shell=True, cwd=repo, check=True)
        order = [first, "B" if first == "A" else "A"]
        specs = {"one": spec("one", FAKE_ACTIONS=[{"write": ["calc.py", GOOD]}],
                             FAKE_JUDGE={"ranking": order, "reason": "cleaner"}),
                 "two": spec("two", FAKE_ACTIONS=[{"write": ["calc.py", alt]}])}
        r = await builder(afs, repo, specs).race("fix add", ["one", "two"], verify_cmd=VERIFY)
        assert r.winner.label == first and "blind judge" in r.reason and "cleaner" in r.reason
        assert all(c.passed for c in r.candidates)


async def test_race_no_apply_leaves_workspace_alone_and_survives_a_broken_agent(afs, repo):
    specs = {"good": spec("good", FAKE_ACTIONS=[{"write": ["calc.py", GOOD]}]),
             "ghost": AgentSpec("ghost", ["definitely-not-installed-xyz"])}
    r = await builder(afs, repo, specs).race("fix add", ["ghost", "good"],
                                             verify_cmd=VERIFY, apply=False)
    assert r.winner.agent == "good" and not r.applied
    assert "a - b" in (repo / "calc.py").read_text()
    assert [c.error for c in r.candidates if c.agent == "ghost"][0]


async def test_same_agent_twice_is_allowed(afs, repo):
    specs = {"solo": spec("solo", FAKE_ACTIONS=[{"write": ["calc.py", GOOD]}])}
    r = await builder(afs, repo, specs).race("fix add", ["solo", "solo"], verify_cmd=VERIFY)
    assert r.winner.passed and len(r.candidates) == 2
    with pytest.raises(ValueError):
        await builder(afs, repo, specs).race("fix add", ["solo"])


async def test_converge_revises_after_seeing_the_other_attempt(afs, repo):
    specs = {"slow": spec("slow", FAKE_ACTIONS=[{"write": ["calc.py", BAD]}],
                          FAKE_REVISE=[{"write": ["calc.py", GOOD]}]),
             "stuck": spec("stuck", FAKE_ACTIONS=[{"write": ["calc.py", BAD + "# x\n"]}])}
    r = await builder(afs, repo, specs).converge("fix add", ["slow", "stuck"],
                                                 verify_cmd=VERIFY, rounds=3)
    assert r.winner.agent == "slow" and r.winner.rounds == 2 and r.winner.passed
    assert (repo / "calc.py").read_text() == GOOD
    assert afs.conn.execute("SELECT rounds, mode FROM consensus_runs WHERE run_id = ?",
                            (r.run_id,)).fetchone() == (2, "converge")


async def test_second_opinion_revises_on_real_issues(afs, repo):
    author = spec("author", FAKE_ACTIONS=[{"write": ["calc.py", BAD]}],
                  FAKE_REVISE=[{"write": ["calc.py", GOOD]}])
    specs = {"reviewer": spec("reviewer", FAKE_REVIEW={
        "verdict": "revise", "issues": ["add subtracts instead of adding (calc.py:2)"]})}
    session = Session(afs, Workspace(repo, sandbox="none"), ACPBackend(author),
                      permissions=Permissions("auto"))
    async with session:
        r = await builder(afs, repo, specs).second_opinion(
            session, "fix add", "reviewer", verify_cmd=VERIFY)
    assert r.review["verdict"] == "revise" and "revised once" in r.reason
    assert r.winner.passed and r.winner.rounds == 2
    assert (repo / "calc.py").read_text() == GOOD


async def test_second_opinion_approval_keeps_the_change(afs, repo):
    author = spec("author", FAKE_ACTIONS=[{"write": ["calc.py", GOOD]}])
    specs = {"reviewer": spec("reviewer")}
    session = Session(afs, Workspace(repo, sandbox="none"), ACPBackend(author),
                      permissions=Permissions("auto"))
    async with session:
        r = await builder(afs, repo, specs).second_opinion(session, "fix add", "reviewer")
    assert r.review["verdict"] == "approve" and "approved" in r.reason
    assert r.winner.rounds == 1
