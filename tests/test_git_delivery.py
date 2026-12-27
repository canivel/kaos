"""The rehearsal has no apply capability and cannot touch user Git branches."""

from hashlib import sha256
import subprocess

import pytest

from kaos.harness.git_delivery import GitRehearsal

FILES = {"value.py": b"value=1\n", "check.py": b"assert True\n"}
PATCH = """diff --git a/value.py b/value.py
--- a/value.py
+++ b/value.py
@@ -1 +1 @@
-value=1
+value=2
"""


def make(tmp_path, fail="", **updates):
    folder = tmp_path / "source"
    folder.mkdir()
    for k, v in FILES.items():
        (folder / k).write_bytes(v)
    evidence = []

    def pack(files, run):
        assert files == dict(FILES, **{"value.py": b"value=2\n"})
        if fail == "ci":
            raise ValueError("Broken build")
        return b"new", "Passed"

    def probe(stage, sha):
        assert pipeline.serve(stage) == (sha256(b"new").hexdigest(), b"new")
        evidence.append(stage)
        if fail == "drift" and stage == "dev":
            pipeline._git("update-ref", "refs/heads/prod", pipeline.candidate)
        if fail == "tamper" and stage == "staging":
            pipeline.payloads[pipeline.candidate] = (sha, b"wrong")
        return fail != stage

    pipeline = GitRehearsal(
        folder, tmp_path / "private.git", FILES, ["value.py"], pack, probe, revision="owner"
    )
    pipeline.seed(b"old")
    run = dict(
        id="demo",
        cwd=str(folder),
        mode="review",
        state="review",
        patch=PATCH,
        exit=0,
        files=["value.py"],
        impact=dict(assessment=dict(correct="yes", risk="material"), action="ask"),
        acceptance="python check.py",
        verify="python smoke.py",
        report=dict(problems=[]),
        gates=[dict(passed=True, worker=0, exit=0)],
    )
    run.update(updates)
    return pipeline, run, evidence


def test_real_git(tmp_path):
    pipeline, run, evidence = make(tmp_path)
    pipeline.deliver(run, lambda: True)
    result = pipeline.status("demo")
    assert result["phase"] == "complete", result
    assert evidence == ["dev", "staging", "prod"]
    assert set(result["refs"].values()) == {result["candidate"]}
    assert pipeline._git("rev-parse", "prod^") == pipeline.base
    assert pipeline._git("remote") == ""
    assert pipeline.status("other") is None
    pipeline.deliver(run, lambda: True)
    assert len(evidence) == 3
    assert (pipeline.folder / "value.py").read_bytes() == FILES["value.py"]
    assert not (pipeline.folder / ".git").exists()
    subprocess.run(["git", "fsck", "--strict"], check=True, cwd=pipeline.repo)


@pytest.mark.parametrize("step", ["ci", "dev", "staging", "prod", "tamper", "drift", "revoked"])
def test_failed_promotion(tmp_path, step):
    p, run, calls = make(tmp_path, step)
    p.deliver(run, lambda: step != "revoked" or not calls)
    status = p.status("demo")
    assert status["phase"] == "blocked"
    if step == "drift":
        assert calls == ["dev"] and status["refs"]["staging"] == p.base
        assert status["refs"]["prod"] == p.candidate
    else:
        assert status["refs"]["prod"] == p.base and p.serve("prod")[1] == b"old"
        if step in p.stages:
            assert calls[-1] == step and p.serve(step)[1] == b"old"
            assert status["history"][-2]["phase"] == "rollback"


@pytest.mark.parametrize(
    "change",
    [
        {"state": "failed"},
        {"files": ["check.py"]},
        {"disputed_examples": 1},
        {"exit": 1},
        {"impact": {}},
        {"impact": {"assessment": {"correct": "uncertain"}}},
        {"gates": []},
        {"patch": PATCH.replace("value.py", "check.py")},
        {"acceptance": ""},
        {"report": {"problems": ["failed"]}},
        {"result": {"skipped": ["a"]}},
    ],
)
def test_missing_evidence_stops_before_dev(tmp_path, change):
    p, run, calls = make(tmp_path, **change)
    p.deliver(run, lambda: True)
    assert not calls and p.status("demo")["phase"] == "blocked"
    assert set(p.status("demo")["refs"].values()) == {p.base}
