# ruff: noqa: F811
from types import SimpleNamespace as S
import pytest
from kaos.harness.contracts import boundaries, Contracts, Review
from kaos.harness.incremental import Verification
from kaos.harness.delivery import Delivery, Tracker
from tests.test_delivery import setup, shell, reply, afs, repo, _kaos_home  # noqa:F401

RULE = "In policy.py, eligible(age) returns true when age is at least 12, otherwise false."
TARGET = ("policy.eligible",)


@pytest.mark.parametrize(
    "op,expected",
    [
        ("at least", [False, True, True]),
        ("above", [False, False, True]),
        ("below", [True, False, False]),
        ("at most", [True, True, False]),
    ],
)
def test_edges(op, expected):
    assert boundaries(RULE.replace("at least", op), TARGET) == [
        ("policy", "eligible", 11 + i, v) for i, v in enumerate(expected)
    ]


def test_ignore_conflicts_code_and_unapproved():
    for text in (
        RULE + "\n" + RULE.replace("12", "16"),
        RULE + " unless on holiday",
        RULE.replace("age is", "weight is"),
        RULE.replace("12", "1;print(7)"),
    ):
        assert not boundaries(text, TARGET)
    assert not boundaries(RULE, ())
    with pytest.raises(ValueError):
        Contracts("../test.py")


async def test_drift_and_boundary_repair(afs, repo):
    (repo / "check.py").write_text("from policy import record\nassert record()['x']==1")
    (repo / "policy.py").write_text("def record():return dict(x=1, other=3)")
    session, router = setup(
        afs,
        repo,
        [
            shell(
                """printf 'def record():return dict(x=1)\\ndef eligible(age):return age>12\\n' > policy.py"""
            ),
            shell("git -c user.name=t -c user.email=t@t commit -qam bad"),
            shell(
                """printf 'def record():return dict(x=1,other=3,added=9)\\ndef eligible(age):return age>=12\\n' > policy.py"""
            ),
            shell("git -c user.name=t -c user.email=t@t add policy.py check.py"),
            shell("git -c user.name=t -c user.email=t@t commit -qm good"),
            reply("done"),
        ],
    )
    async with session:
        result = await session.prompt(
            RULE,
            verification=Verification(
                "true",
                attempts=12,
                require_commit=True,
                contracts=Contracts("check.py", TARGET, True),
            ),
        )
        assert "eligible(12)" in str(router.seen[2])
        assert "Legacy return changed" in str(router.seen[2])
        assert result.stop_reason == "end_turn" and session._incremental.ok


async def test_denied_does_not_execute():
    async def deny(*a, **kw):
        return False

    check = S(s=S(_decide=deny), blocked=False)
    assert "denied" in await Review(Contracts("check.py"), "").run(check, True)
    assert check.blocked


def test_repeat_only_on_identical_successful_reads():
    tracker = Tracker(Delivery(milestones=True, retention="guided"), S(todo=[], usage_total={}))

    def read(path, body):
        tracker.observe([S(name="read_file", input={"path": path})], [{"content": body}])
        return tracker.redundant

    assert not read("a", "123") and read("a", "123")
    assert not read("a", "456") and not read("b", "123")
    assert not read("a", "Error: denied") and not read("a", "Error: denied")


async def test_review_runs_once_per_verified_revision(afs, repo, monkeypatch):
    runs = []
    old = Review.run

    async def record(self, check, baseline=False):
        runs.append(baseline)
        return await old(self, check, baseline)

    monkeypatch.setattr(Review, "run", record)
    s, _ = setup(
        afs, repo, [shell("echo 'def eligible(age):return age>=12' > policy.py"), reply("done")]
    )
    async with s:
        result = await s.prompt(
            RULE, verification=Verification("true", contracts=Contracts(targets=TARGET))
        )
        assert result.stop_reason == "end_turn"
        await s._incremental.validate_project()
        await s._incremental.validate_project()
        assert runs == [True, False]


@pytest.mark.parametrize("strict", [True, False])
async def test_additions_require_explicit_exact_fields(strict, afs, repo):
    (repo / "check.py").write_text("from policy import record\nassert record()['id']==1")
    (repo / "policy.py").write_text("def record():return dict(id=1)")
    s, _ = setup(
        afs,
        repo,
        [shell("echo 'def record():return dict(id=1,extra=3)' > policy.py"), reply("done")],
    )
    async with s:
        result = await s.prompt(
            "change",
            verification=Verification(
                "true",
                contracts=Contracts(
                    "check.py",
                    preserve=True,
                    exact_fields=("policy.record",) if strict else ("policy.other",),
                ),
            ),
        )
        assert result.stop_reason == ("check_failed" if strict else "end_turn")


def test_case_sensitive_argument_and_zero_padded_decimal():
    assert boundaries(RULE.replace("age is", "AGE is"), TARGET) == []
    assert boundaries(RULE.replace("12", "012"), TARGET) == boundaries(RULE, TARGET)


async def test_changed_script_not_executed(afs, repo):
    (repo / "check.py").write_text("from policy import record\nassert record()==1")
    (repo / "policy.py").write_text("def record():return 1")
    s, _ = setup(
        afs, repo, [shell("""echo 'open("touched","w").close()' > check.py"""), reply("done")]
    )
    async with s:
        result = await s.prompt(
            "change", verification=Verification("true", contracts=Contracts("check.py"))
        )
        assert result.stop_reason == "check_failed" and "script changed" in result.text
        assert not (repo / "touched").exists()


async def test_advisory_and_unsupported_rule_visible(afs, repo):
    (repo / "check.py").write_text("from policy import record\nrecord()")
    (repo / "policy.py").write_text("def record():return 1")
    s, _ = setup(afs, repo, [shell("echo 'def record():return 2' > policy.py"), reply("done")])
    async with s:
        result = await s.prompt(
            "change", verification=Verification("true", contracts=Contracts("check.py", TARGET))
        )
        assert result.stop_reason == "end_turn"
        assert "No unambiguous" in result.text and "Legacy return changed" in result.text
