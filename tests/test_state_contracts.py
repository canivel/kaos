# ruff: noqa: F811
import pytest
from kaos.harness.contracts import StateProbe, Contracts
from kaos.harness.contract_probe import duplicates
from kaos.harness.incremental import Verification
from tests.test_delivery import setup, shell, reply, afs, repo, _kaos_home  # noqa:F401


def test_namespaces(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "x.py").write_text("""
class A:
    def fn(self): ...
    async def fn(self): ...
class B:
    def fn(self): ...
    @property
    def p(self): ...
    @p.setter
    def p(self,v): ...
@overload
def f(x:int): ...
@overload
def f(x:str): ...
def f(x): ...
""")
    assert duplicates(["x.py"]) == {"x.py:A.fn": [3, 4]}


def test_reject_untrusted_names():
    with pytest.raises(ValueError):
        Contracts(definition_files=("../other.py",))
    with pytest.raises(ValueError):
        StateProbe("a.b", (), (("__init__", (), None),), (("read", ()),))


@pytest.mark.parametrize(
    "change,expected",
    [
        ("self.n -= 1;return True", "view changed"),
        ("return False", "return"),
        ("raise ValueError", "exception"),
        ("self.remaining -= 1;return True", ""),
    ],
)
async def test_protected_query(afs, repo, change, expected):
    (repo / "record.py").write_text("""class Record:
    def __init__(self):
        self.n=self.remaining=8
    def view(self):
        return {'original': self.n}
""")
    spec = StateProbe("record.Record", (), (("use", (), True),), (("view", ()),))
    s, _ = setup(
        afs, repo, [shell(f"""echo '    def use(self): {change}' >> record.py"""), reply("done")]
    )
    async with s:
        r = await s.prompt(
            "update", verification=Verification("true", contracts=Contracts(transitions=(spec,)))
        )
        assert r.stop_reason == ("check_failed" if expected else "end_turn")
        assert expected in r.text


async def test_grandfather_and_repair(afs, repo):
    (repo / "testlib.py").write_text("def old():pass\ndef old():pass\n")
    s, router = setup(
        afs,
        repo,
        [
            shell("printf 'def f():pass\\ndef f():pass\\n' >> testlib.py"),
            shell("git add testlib.py"),
            shell("git -c user.name=t -c user.email=t@t commit -qm bad"),
            shell("printf 'def old():pass\\ndef old():pass\\ndef f():pass\\n' > testlib.py"),
            shell("git -c user.name=t -c user.email=t@t commit -qam fixed"),
            reply("done"),
        ],
    )
    async with s:
        r = await s.prompt(
            "fix and commit",
            verification=Verification(
                "true",
                require_commit=True,
                attempts=10,
                contracts=Contracts(definition_files=("testlib.py",)),
            ),
        )
        assert "Duplicate definition testlib.py:f" in str(router.seen[3])
        assert r.stop_reason == "end_turn"


def test_examples_use_only_trusted_literal_calls():
    def parse(text):
        return StateProbe.from_example(
            text, factory="a.Obj", setup_names={"add"}, step_names={"use"}, queries=(("read", ()),)
        )

    assert parse("Example: add(1), use(2) return True, False.").steps == (("use", [2], False),)
    assert len(parse("Example: add(1), use(2), use(3) all return True.").steps) == 2
    for text in [
        "use(other())",
        "os.remove(1)",
        "other(1)",
        "use(x=3)",
        "use(3), add(2)",
        "use(1), use(2)",
    ]:
        assert parse("Example: " + text + " return True.") is None


def test_diagnose_container_type_without_payload():
    from kaos.harness.contract_probe import fingerprints
    from kaos.harness.contracts import shape_change

    before = fingerprints({"f": {"private": [{"secret": 3}]}})["f"]
    after = fingerprints({"f": {"private": {"secret": 3}}})["f"]
    assert shape_change(before, after) == " (expected list, got dict)"
    assert shape_change(before, before) == ""
    assert "private" not in repr(before) and "secret" not in repr(after)
