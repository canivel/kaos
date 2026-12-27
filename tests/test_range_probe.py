# ruff: noqa: F811, F401
from types import SimpleNamespace
import shutil
import pytest
from kaos.harness import range_probe as probe
from kaos.harness.incremental import Verification
from tests.test_delivery import setup, reply, shell, repo, afs, _kaos_home
from tests.test_delivery_evidence import COMMIT

REQ = "trim(records, left, right) returns spans within [left, right). Records may extend beyond the requested range."
PYTHON = """from pixels import trim
assert trim([(4,6)],3,10)==[(4,6)]
"""
JS = """import {trim} from './pixels.mjs'
import assert from 'node:assert/strict'
assert.deepEqual(trim([[4,6]],3,10),[[4,6]])
"""
BAD = "def trim(records,left,right): return records\n"
GOOD = "def trim(records,left,right): return [(max(a,left),min(b,right)) for a,b in records if b>left and a<right]\n"


@pytest.mark.parametrize(
    "request_text",
    [
        REQ.replace("Records", "Files"),
        REQ.replace("may", "may not"),
        REQ.replace("may", "can only"),
        REQ.replace("[left, right)", "[left, right]"),
        REQ.replace("within", "overlapping"),
        REQ.replace("right) returns", "wrong) returns"),
        REQ + " " + REQ,
        "Keep timestamps in range. Data may extend outside the range.",
    ],
)
def test_no_guesses(request_text):
    assert probe.extract(request_text) is None


@pytest.mark.parametrize(
    "source",
    [
        PYTHON.replace("[(4,6)]", "[]"),
        PYTHON.replace("4,6", "4,False"),
        PYTHON.replace("4,6", "0,13"),
        PYTHON.replace("4,6", "a(),b()"),
        PYTHON.replace("pixels", "a.b"),
        PYTHON.replace("import trim", "import trim as other"),
        PYTHON.replace("4,6", "4,4"),
        PYTHON.replace("[(4,6)]", "[[1,2,3]]"),
    ],
)
def test_literal_shape_only(source):
    assert not probe.derive(probe.extract(REQ), "test.py", source, "python3")


@pytest.mark.parametrize("js", [False, True])
@pytest.mark.parametrize("broken", [False, True])
async def test_both_languages(afs, repo, js, broken):
    if js and not shutil.which("node"):
        pytest.skip("node missing")
    file = "pixels.mjs" if js else "pixels.py"
    command = "node verify.mjs" if js else "python3 -B verify.py"
    (repo / command.split()[-1]).write_text(JS if js else PYTHON)
    (repo / file).write_text("export const trim=()=>[]\n" if js else "def trim(*args):return []\n")
    if js:
        code = (
            "export const trim=(rows,l,r)=>rows"
            + (
                ""
                if broken
                else ".filter(([a,b])=>b>l&&a<r).map(([a,b])=>[Math.max(l,a),Math.min(r,b)])"
            )
            + "\n"
        )
    else:
        code = BAD if broken else GOOD
    s, r = setup(
        afs, repo, [reply(calls=[("write_file", dict(path=file, content=code))]), reply("done")]
    )
    async with s:
        result = await s.prompt(
            REQ, verification=Verification(command, interval_checks=True, attempts=6)
        )
        assert bool(s._incremental.range_probe)
        assert result.stop_reason == ("check_failed" if broken else "end_turn"), result.text
        assert ("exceeds the requested bounds" in str(r.seen[1])) == broken


async def test_failed_probe_holds_commit_and_allows_repair(afs, repo):
    (repo / "verify.py").write_text(PYTHON)
    (repo / "pixels.py").write_text("def trim(*args):return []\n")
    import subprocess

    subprocess.run(["git", "add", "pixels.py", "verify.py"], check=True, cwd=repo)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@test", "commit", "-qm", "baseline"],
        check=True,
        cwd=repo,
    )

    def write(body):
        return reply(calls=[("write_file", dict(path="pixels.py", content=body))])

    s, r = setup(afs, repo, [write(BAD), shell(COMMIT), write(GOOD), shell(COMMIT), reply("done")])
    async with s:
        res = await s.prompt(
            REQ,
            verification=Verification(
                "python3 -B verify.py",
                attempts=10,
                interval_checks=True,
                concise_delivery=True,
                require_commit=True,
            ),
        )
        assert "Commit held" in str(r.seen[2])
        assert res.stop_reason == "end_turn" and s._incremental.ok
        assert (
            subprocess.check_output(["git", "rev-list", "--count", "HEAD"], cwd=repo).strip()
            == b"3"
        )


async def test_denied_probe_never_runs():
    async def deny(*args, **kwargs):
        return False

    gate = SimpleNamespace(s=SimpleNamespace(_decide=deny), blocked=False)
    issue = await probe.Probe("x.py", ("python", "-B")).check(gate)
    assert gate.blocked and "denied" in issue
