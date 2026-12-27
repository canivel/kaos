# ruff: noqa: F401,F811
import json
import shlex
import subprocess
from pathlib import Path
import pytest
from kaos.harness import behavior_probes as bp
from kaos.harness.acceptance_replay import observed
from kaos.harness.incremental import Verification
from kaos.harness.workspace import detect_sandbox
from tests.test_delivery import afs, repo, _kaos_home, setup, shell, reply
from tests.test_factory import setup as factory_setup, Editor

RULE = "catalog.select(data) For any single item in data, return a nonempty list."
TEST = "from catalog import select\nassert select([1,2])==[1,2]\n"
GOOD = "def select(data):return data\n"
BAD = "def select(data):return data if len(data)>1 else []\n"


def run(tmp, source, doc, body, lang="py", module="catalog"):
    (tmp / ("case." + lang)).write_text(source)
    (tmp / (module + "." + lang)).write_text(body)
    (tmp / "rules.md").write_text(doc)
    probe = bp.derive(
        doc, "python3 -B case.py" if lang == "py" else "node case.js", source, "rules.md"
    )
    assert probe
    result = subprocess.run(
        shlex.split(probe.command), cwd=tmp, capture_output=True, text=True, timeout=8
    )
    return not result.returncode and observed(probe, result.stdout) == list(probe.names)


def test_singleton_with_field(tmp_path):
    assert run(tmp_path, TEST, RULE, GOOD)
    assert not run(tmp_path, TEST, RULE, BAD)
    rule = "catalog.py: select(data) When data has exactly one row, result.ids must be nonempty."
    code = TEST.replace("==[1,2]", "=={'ids':[1,2]}")
    assert run(tmp_path, code, rule, "def select(data):return {'ids':data}")
    assert not run(tmp_path, code, rule, "def select(data):return {'ids':[]}")


@pytest.mark.parametrize("lang", ["py", "js"])
def test_choice_precedence_using_whole_records(tmp_path, lang):
    js = lang == "js"
    doc = f"pool.{lang}: award(entries) Among entries, choose the code of the record with the highest rate, then lowest delay, then last position."
    data = '[{"code":"a","rate":2,"delay":1},{"code":"b","rate":2,"delay":3},{"code":"c","rate":1,"delay":0}]'
    source = (
        f"const {{award}}=require('./pool.js');assert.strictEqual(award({data}),'a');"
        if js
        else f"from pool import award\nassert award({data})=='a'"
    )
    bad = "exports.award=x=>x[0].code" if js else "def award(x):return x[0]['code']"
    good = (
        "exports.award=x=>x.sort((a,b)=>b.rate-a.rate||a.delay-b.delay)[0].code"
        if js
        else "def award(x):return min(x,key=lambda r:(-r['rate'],r['delay']))['code']"
    )
    assert not run(tmp_path, source, doc, bad, lang, "pool")
    assert run(tmp_path, source, doc, good, lang, "pool")


def test_ties_recompute_output(tmp_path):
    src = "from catalog import select\nassert select([{'k':2,'id':0},{'k':2,'id':1}])==1"
    text = "catalog.select(rows) From rows, return the id of the row with highest k, then last position."
    assert not run(tmp_path, src, text, "def select(data):return 1")
    assert run(tmp_path, src, text, "def select(data):return data[-1]['id']")
    assert not bp.cases(text.replace(", then last position", ""), "a.py", src)


@pytest.mark.parametrize("bug", ["bool", "fraction", "minimum", "maximum", "correct"])
def test_nested_integer_domain(tmp_path, bug):
    doc = "catalog.select(rows) rows[].limit must be a strict integer in [1, 8], otherwise raise ValueError."
    src = "from catalog import select\nassert select([{'limit':2}])==2"
    body = """def select(rows):
 x=rows[-1]['limit']
 if type(x)!=int or not 1<=x<=8:raise ValueError
 return x"""
    before, after = {
        "bool": ("type(x)!=int", "not isinstance(x,int)"),
        "minimum": ("1<=", "0<="),
        "maximum": ("<=8", "<=9"),
        "fraction": ("type(x)!=int or not 1<=x", "type(x)==bool or not 0.5<=x"),
        "correct": ("x", "x"),
    }[bug]
    assert run(tmp_path, src, doc, body.replace(before, after)) == (bug == "correct")


def test_js_rejection_and_nonempty(tmp_path):
    src = "const {scan}=require('./catalog.js');assert.deepStrictEqual(scan([2,3],2),[2,3]);"
    doc = "catalog.scan(items, count) For a single item in items, return a nonempty array. count must be a positive integer, otherwise throw RangeError."
    body = "exports.scan=(x,n)=>{if(!Number.isInteger(n)||n<1)throw new RangeError();return x}"
    assert run(tmp_path, src, doc, body, "js")
    assert not run(tmp_path, src, doc, body.replace("!Number.isInteger(n)||", ""), "js")
    assert not run(tmp_path, src, doc, body.replace("return x", "return x.length===1?[]:x"), "js")


@pytest.mark.parametrize(
    "doc,source",
    [
        (RULE + " Unless the item is filtered.", TEST),
        (RULE + "\n" + RULE, TEST),
        (RULE, TEST.replace("catalog", "other")),
        (RULE, TEST.replace("[1,2]", "[new()]")),
        (RULE, TEST + "assert select([1])==[]"),
        ("catalog.select(data) May return a nonempty list.", TEST),
        ("catalog.select(data) data is a positive integer.", TEST),
        (
            RULE,
            TEST.replace(
                "from catalog import select", "from catalog import select\nfrom other import select"
            ),
        ),
    ],
)
def test_unsupported_or_contradictory_contracts_abstain(doc, source):
    assert not bp.derive(doc, "python3 case.py", source)


def test_pin_both_sources(tmp_path):
    assert run(tmp_path, TEST, RULE, GOOD)
    cmd = bp.derive(RULE, "python3 -B case.py", TEST, "rules.md").command
    for name in ("rules.md", "case.py"):
        p = tmp_path / name
        saved = p.read_text()
        p.write_text(saved + " ")
        assert subprocess.run(shlex.split(cmd), cwd=tmp_path).returncode
        p.write_text(saved)


@pytest.mark.parametrize("direct", [False, True])
async def test_public_green_is_insufficient(afs, repo, monkeypatch, direct):
    from kaos.harness import hostos

    if direct:
        monkeypatch.setattr(hostos, "is_powershell", lambda: True)
    (repo / "rules.md").write_text(RULE)
    (repo / "catalog.py").write_text("pass")
    (repo / "case.py").write_text(TEST)

    def change(code):
        return reply(calls=[("write_file", {"path": "catalog.py", "content": code})])

    s, r = setup(afs, repo, [change(BAD), change(GOOD), reply("ok")])
    async with s:
        await s.prompt(
            "Read rules.md and implement catalog.py.",
            verification=Verification("python3 -B case.py", attempts=8, behavior_checks=True),
        )
        assert "nonempty" in str(r.seen[1])
        assert s._incremental.behavior and s._incremental.ok


@pytest.mark.skipif(detect_sandbox() == "none", reason="requires isolation")
@pytest.mark.parametrize("broken", [True, False])
async def test_assembled_gate(factory_setup, broken):
    root, factory, agents = factory_setup
    for name, src in [("case.py", TEST), ("catalog.py", "pass"), ("rules.md", RULE)]:
        (root / name).write_text(src)
    factory.config["factory_behavior_checks"] = True
    agents["a"] = Editor({"catalog.py": BAD if broken else GOOD})
    agents["b"] = Editor({"client.py": "from catalog import select\n"})
    job = factory.start(
        str(root),
        "Read rules.md and build the catalog.",
        [
            dict(task="Write catalog.py", model="a"),
            dict(task="Write client.py", model="b", after=[1]),
        ],
        "python3 -B case.py",
        "off",
    )
    await factory.wait(job["id"])
    assert job["state"] == ("failed" if broken else "review"), str(job.get("error"))
    assert job["behavior_evidence"]["passed"] is not broken
    assert (root / "catalog.py").read_text() == "pass"


def test_mixed_priority_and_bounds_do_not_conflict():
    a = "catalog.select(rows) From rows, return the id of the row with the lowest k."
    b = " rows[].k is a positive integer, otherwise raise ValueError."
    src = "from catalog import select\nassert select([{'k':2,'id':0},{'k':1,'id':1}])==1"

    def kinds(doc):
        return {c[2] for c in bp.cases(doc, "case.py", src)}

    assert kinds(a + b) == {"priority", "reject"}
    assert kinds(a + b + " Rows must be sorted by k.") == {"reject"}
    assert kinds(a + b + b.replace("ValueError", "TypeError")) == {"priority"}
    assert not kinds(a.replace("lowest", "highest"))
    assert not kinds(a + " This is not guaranteed.")


def test_nonempty_wording_and_inert_data(tmp_path):
    rule = "catalog.select(data) When data is nonempty, return a non-empty list."
    source = TEST.replace("[1,2]", repr(["$HOME", "'; echo unexpected"]))
    assert run(tmp_path, source, rule, GOOD)
    assert not run(tmp_path, source, rule, BAD)
    assert bp.derive(rule, "python3 case.py", source) == bp.derive(rule, "python3 case.py", source)
    assert not bp.derive(rule, "python3 case.py && echo hi", source)


@pytest.mark.parametrize("kind", ["jsdoc", "denied", "symlink", "untrusted_doc", "untrusted_test"])
async def test_only_location_of_implementation_is_needed(afs, repo, kind):
    (repo / "rules.md").write_text(RULE + (" @file" if kind == "untrusted_doc" else ""))
    (repo / "case.py").write_text(TEST + ("# @file" if kind == "untrusted_test" else ""))
    target = repo / "catalog.py"
    if kind == "symlink":
        (repo / "other.py").write_text(GOOD)
        target.symlink_to(repo / "other.py")
    else:
        target.write_text("# @param data\n" + GOOD)
    s, _ = setup(afs, repo, [])
    async with s:
        original = s.permissions.decide

        async def permission(title, category, args, **kwargs):
            if kind == "denied" and args.get("path") == "catalog.py":
                return False
            return await original(title, category, args, **kwargs)

        from unittest.mock import patch

        with patch.object(s.permissions, "decide", permission):
            probe = await bp.prepare(s, "Read rules.md and implement.", "python3 -B case.py")
        assert bool(probe) == (kind == "jsdoc")
        if probe:
            assert "@param" not in probe.command


@pytest.mark.parametrize("shape", ["numbers", "records", "rows"])
def test_project_wide_types_reach_collection_elements(tmp_path, shape):
    spec = "All numeric inputs are strict integers. Invalid inputs raise ValueError.\n## Processing\ncatalog.select(entries) Sum the input."
    data, exp = {
        "numbers": ("[1,2]", "x"),
        "records": ("[{'n':1},{'n':2}]", "x['n']"),
        "rows": ("[['a',1],['b',2]]", "x[1]"),
    }[shape]
    src = f"from catalog import select\nassert select({data})==3"
    code = f"def select(entries):\n values=[{exp} for x in entries]\n if any(type(x) is not int for x in values):raise ValueError\n return sum(values)"
    assert run(tmp_path, src, spec, code)
    assert not run(tmp_path, src, spec, code.replace("type(x) is not int", "not isinstance(x,int)"))


def test_project_wide_types_abstain_on_unclear_scope():
    doc = "All numeric inputs are strict integers. Invalid inputs raise ValueError.\ncatalog.select(data) Sum the values."
    for change in [
        "All values are integers.",
        "All numeric inputs are integers.",
        "All numeric inputs are strict integers unless otherwise specified.",
    ]:
        assert not bp.cases(change + doc[doc.index(".") + 1 :], "case.py", TEST)
    assert not bp.cases(doc, "case.py", TEST.replace("[1,2]", "[True,2]"))
    assert not bp.cases(doc.replace("numeric inputs", "prices"), "case.py", TEST)
