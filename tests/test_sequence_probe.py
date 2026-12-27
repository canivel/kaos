"""Independent operation counters, ordinary workspace dispatch and prefix behavior."""

# ruff: noqa: F811, F401
from types import SimpleNamespace as S
from pathlib import Path
import subprocess
import shutil
import pytest

from kaos.harness.sequence_probe import extract, derive, assess
from kaos.harness.efficiency import WorkingSet
from kaos.harness.incremental import Verification
from tests.test_delivery_evidence import setup, shell, reply, _kaos_home, afs, repo, note, COMMIT

TASK = (
    "unique(xs) accepts any list of integers. Use linear time. Run python3 -B public.py and commit."
)
CHECK = "from sample import unique\nassert unique([2,1,2])==[2,1]\n"
SLOW = "def unique(xs):\n    out=[]\n    for item in xs:\n        if item not in out:out.append(item)\n    return out\n"
FAST = "def unique(xs):return list(dict.fromkeys(xs))\n"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "x(a) accepts any list of integers except zero.",
        "need linear time",
        TASK + TASK,
        "a(x) accepts any list of integers or strings.",
    ],
)
def test_decline_ambiguous_inputs(text):
    assert not extract(text)


@pytest.mark.parametrize(
    "command,source",
    [
        ("python3 -B public.py; exit 0", CHECK),
        ("node public.js", CHECK),
        ("python3 public.py", CHECK.replace("sample", "..sample")),
        ("python3 public.py", CHECK.replace("unique", "other")),
        (
            "python3 public.py",
            "from sample import unique\nfrom second import unique\nassert unique([0])==[0]",
        ),
    ],
)
def test_unsupported_or_ambiguous_import(command, source):
    assert not derive(extract(TASK), command, source)


@pytest.mark.parametrize(
    "bad", ["[]", "[[[0,0],[0,true]],[[0,0],[0,0]]]", "unexpected", "x" * 999, "[[[1,0],[1,0]]]"]
)
def test_counts_fail_closed(bad):
    assert assess(bad, extract(TASK), True) is None


@pytest.mark.parametrize("js", [True, False])
@pytest.mark.parametrize("slow", [True, False])
@pytest.mark.parametrize("strings", [True, False])
def test_count_growth_from_real_programs(tmp_path, js, slow, strings):
    if js and not shutil.which("node"):
        pytest.skip("requires node")
    if js:
        src = "const {unique} = require('./sample');\nunique([1,2,1]);"
        body = "exports.unique = xs => " + (
            "xs.filter((x,i)=>xs.indexOf(x)===i)" if slow else "[...new Set(xs)]"
        )
        name, cmd = "sample.js", "node public.js"
    else:
        src, body, name, cmd = CHECK, SLOW if slow else FAST, "sample.py", "python3 -B public.py"
    (tmp_path / name).write_text(body)
    rule = extract(TASK.replace("integers", "strings") if strings else TASK)
    probe = derive(rule, cmd, src)
    output = subprocess.check_output(probe.argv, cwd=tmp_path, text=True)
    assert assess(output, rule, not js).startswith("Possible repeated scan") == slow


def test_prefix_is_append_only_then_falls_back():
    task = dict(role="user", content="Do this")
    w = WorkingSet(S(_incremental=S(policy=Verification("true", stable_prefix=True))))
    t = S(plan=S(retention="guided"), open_steps=lambda: "", footprint="")
    m = [task]
    for i in range(6):
        m.extend(
            [
                dict(
                    role="assistant",
                    content="",
                    tool_calls=[dict(id=str(i), function=dict(name="bash", arguments="{}"))],
                ),
                dict(role="tool", tool_call_id=str(i), content=str(i)),
            ]
        )
        assert w.view(m, task, t, 32768) is m
    m[2] = dict(m[2], content="X" * 40000)
    assert len(str(w.view(m, task, t, 32768))) < 20000
    assert len(m[2]["content"]) == 40000


@pytest.mark.parametrize("deny", [True, False])
async def test_native_permission_and_commit(afs, repo, deny, monkeypatch):
    (repo / "sample.py").write_text("def unique(xs):return xs\n")
    (repo / "public.py").write_text(CHECK)
    subprocess.run(["git", "add", "sample.py", "public.py"], cwd=repo, check=True)
    subprocess.run(
        ["git", "-c", "user.name=a", "-c", "user.email=b@c", "commit", "-qm", "init"],
        cwd=repo,
        check=True,
    )

    def edit(body):
        return reply(calls=[("write_file", {"path": "sample.py", "content": body})])

    s, r = setup(afs, repo, [edit(SLOW), edit(FAST), shell(COMMIT), reply("ok")])
    decisions = []
    orig = s._decide

    async def decide(title, *args, **kw):
        if title.startswith("Sample sequence"):
            decisions.append(title)
            if deny:
                return False
        return await orig(title, *args, **kw)

    monkeypatch.setattr(s, "_decide", decide)
    async with s:
        res = await s.prompt(
            TASK,
            verification=Verification(
                "python3 -B public.py",
                attempts=8,
                require_commit=True,
                concise_delivery=True,
                verification_receipts=True,
                brief_probes=True,
                sequence_checks=True,
            ),
        )
        assert res.stop_reason == "end_turn"
        assert len(decisions) == (2 if deny else 3)
        assert ("Possible repeated scan" in note(r.seen[1])) != deny
        assert ("singleton" in note(r.seen[2])) != deny
        assert "one short assertion" in note(r.seen[2])
        assert "Possible repeated scan" not in note(r.seen[2])
        assert s._incremental.remaining == 4
