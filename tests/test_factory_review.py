"""Local business review cannot grant its own write authority."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from kaos import Kaos
from kaos.harness import factory_review as review
from kaos.harness.factory import Factory
from kaos.harness.workspace import detect_sandbox
from tests.test_factory import Editor
from tests.test_harness_session import ScriptedRouter, reply

GOOD = dict(
    correct="yes",
    goal="Readable labels",
    kpi="Formatting errors",
    risk="low",
    effect="none",
    reason="Only trims display text.",
    check="Inspect spacing.",
)
OLD = "def tidy(text): return text\n"
NEW = "def tidy(text): return text.strip()\n"


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    root = tmp_path / "project"
    root.mkdir()
    (root / "label.py").write_text(OLD)
    (root / "smoke.py").write_text('from label import tidy\nassert tidy("a")=="a"\n')
    (root / "acceptance.py").write_text('from label import tidy\nassert tidy(" a ")=="a"\n')
    prefs = dict(mode="auto", learning="review")
    with Kaos(str(tmp_path / "db")) as db:
        yield root, SimpleNamespace(afs=db, prefs=lambda: prefs)


def save(db, root, **edits):
    return review.save(
        db,
        str(root),
        dict(
            dict(
                approved=True,
                automatic=True,
                revision="",
                goals="Help readers",
                kpis="Misread rate",
            ),
            **edits,
        ),
    )


def test_folder_owner_revision_and_manual_override(project):
    root, d = project
    first = save(d.afs, root)
    assert review.profile(d.afs, str(root)) == first
    assert not review.profile(d.afs, str(root.parent))["automatic"]
    with pytest.raises(ValueError, match="changed"):
        save(d.afs, root)
    with pytest.raises(ValueError, match="Confirm"):
        save(d.afs, root, approved=False)
    with pytest.raises(ValueError, match="relative"):
        save(d.afs, root, protected="../another")
    assert review.desktop(d, str(root), {"allow_routine": True}) is None
    with pytest.raises(ValueError, match="changed"):
        review.desktop(d, str(root), dict(business_review=True, review_revision="old"))
    data = dict(business_review=True, review_revision=first["revision"])
    assert not review.desktop(d, str(root), data).automatic
    d.prefs()["mode"] = "ask"
    assert not review.desktop(d, str(root), dict(data, allow_routine=True)).automatic
    root.rename(root.parent / "old")
    root.mkdir()
    assert review.profile(d.afs, str(root)) == review.DEFAULT


@pytest.mark.parametrize(
    "bad",
    [
        reply('{"risk":"low",' + json.dumps(GOOD)[1:]),
        reply(json.dumps(GOOD), stop="max_tokens"),
        reply(json.dumps(GOOD), calls=[("edit_file", {})]),
        reply(json.dumps(dict(GOOD, correct=True))),
        reply(json.dumps(dict(GOOD, automatic=True))),
        reply("no problems"),
    ],
)
def test_model_cannot_grant_access_or_send_partial_answers(bad):
    with pytest.raises(ValueError):
        review.parse(bad)


def fixture_run(**changes):
    return dict(
        dict(
            goal="Tidy titles",
            files=["src/label.py"],
            patch="+return title.strip()",
            verify="python smoke.py",
            acceptance="python acceptance.py",
            mode="review",
            exit=0,
            gates=[dict(worker=0, passed=True, exit=0)],
        ),
        **changes,
    )


@pytest.mark.parametrize(
    "changes",
    [
        dict(files=["src/roles.ts"]),
        dict(files=["stripe/payment.go"]),
        dict(files=[".github/actions.js"]),
        dict(files=["settings.yaml"]),
        dict(patch="deleted file mode 100644"),
        dict(patch="+changePassword(id)"),
        dict(patch="+send_refund(order)"),
        dict(patch="new file mode 100755"),
        dict(goal="Update checkout"),
        dict(mode="off"),
        dict(result={"skipped": ["types"]}),
        dict(disputed_examples=1),
        dict(issue={"id": 1}),
        dict(gates=[]),
        dict(acceptance="python smoke.py"),
        dict(simple={"generated_test": True}),
        dict(patch="x" * 6001),
    ],
)
def test_guard_is_independent_of_opinion(changes):
    assert review.blockers(fixture_run(**changes), review.DEFAULT)


def test_custom_folder_and_pattern_protect_nested_paths():
    assert not review.blockers(fixture_run(), review.DEFAULT)
    for example in ("src/", "SRC/lab*.py", "*.py", "something_else\nsrc/label.py"):
        assert review.blockers(fixture_run(), dict(protected=example))


@pytest.mark.asyncio
@pytest.mark.skipif(detect_sandbox() == "none", reason="offline verifier required")
@pytest.mark.parametrize(
    "case",
    [
        "pass",
        "manual",
        "material",
        "defect",
        "unknown",
        "invalid",
        "protected",
        "missing",
        "weak",
        "revoked",
        "changed",
        "broken",
        "disabled",
        "repeat",
    ],
)
async def test_verified_factory_decisions(project, case, monkeypatch):
    root, d = project
    p = save(d.afs, root, protected="label.*" if case == "protected" else "")
    ticket = review.desktop(
        d,
        str(root),
        dict(
            business_review=case != "disabled",
            allow_routine=case != "manual",
            review_revision=p["revision"],
        ),
    )
    answer = dict(GOOD)
    if case == "material":
        answer.update(risk="material", effect="possible")
    if case == "defect":
        answer.update(correct="no")
    if case == "unknown":
        answer.update(effect="unknown")
    router = ScriptedRouter([reply("bad" if case == "invalid" else json.dumps(answer))])
    router.models = {"m": object()}
    worker = Editor({"label.py": NEW})
    worker.router = router
    f = Factory(d.afs, lambda m: worker)
    if case == "weak":
        (root / "acceptance.py").write_text('from label import tidy\nassert tidy("a")=="a"\n')
    if case == "broken":
        (root / "acceptance.py").write_text("assert False\n")
    if case in ("revoked", "changed", "repeat"):
        accept = f._accept
        calls = []

        async def late(*args):
            evidence = await accept(*args)
            calls.append(evidence)
            if len(calls) == 4:
                if case == "revoked":
                    save(d.afs, root, revision=p["revision"], automatic=False)
                if case == "changed":
                    (root / "label.py").write_text("user edit\n")
                if case == "repeat":
                    return dict(passed=False, exit=1, output="AssertionError")
            return evidence

        monkeypatch.setattr(f, "_accept", late)
    run = f.start(
        str(root),
        "Trim outer spaces from display labels",
        [dict(task="Tidy the preview", model="m")],
        "python -B smoke.py",
        "review",
        acceptance="" if case == "missing" else "python -B acceptance.py",
        _review=ticket,
    )
    saved = await f.wait(run["id"])
    expected = (
        "applied"
        if case == "pass"
        else "failed"
        if case in ("broken", "changed", "repeat")
        else "review"
    )
    assert saved["state"] == expected, (saved.get("error"), saved.get("impact"))
    assert (root / "label.py").read_text() == (
        NEW if case == "pass" else "user edit\n" if case == "changed" else OLD
    )
    assert len(router.seen) == saved["usage"]["calls"] == int(case not in ("broken", "disabled"))
    if router.seen:
        assert "Misread rate" in router.seen[0][1]["content"]
        assert "Misread rate" not in worker.prompts[0]
    if case == "pass":
        assert saved["impact"]["action"] == "applied" and saved["impact"]["proof"]
    if case == "manual":
        assert (await f.apply(run["id"], "review"))["impact"]["action"] == "manual"


@pytest.mark.asyncio
async def test_budget_and_secrets_do_not_send_a_review(project):
    root, d = project
    p = save(d.afs, root)
    ticket = review.Review(p, d.prefs, True)
    agent = AsyncMock()
    factory = SimpleNamespace(backend=agent)
    ledger = SimpleNamespace(gate=lambda: False, lines=lambda: [("daily", "tokens", 900, 1000)])
    run = fixture_run(workers=[dict(model="m")], id="1")
    assert "budget" in (await review.assess(factory, run, ticket, ledger))["reason"]
    ledger.lines = lambda: []
    run["patch"] = "+" + "-----BEGIN PRIVATE KEY-----"
    assert "sensitive" in (await review.assess(factory, run, ticket, ledger))["reason"]
    agent.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["length", "max_tokens"])
async def test_truncated_business_review_requires_decision_even_when_json_looks_complete(
    project, reason
):
    root, desk = project
    policy = save(desk.afs, root)
    ticket = review.Review(policy, desk.prefs, True)
    router = ScriptedRouter([reply(json.dumps(GOOD), stop=reason)])
    router.models = {"m": object()}
    factory = SimpleNamespace(backend=lambda _: SimpleNamespace(router=router))
    ledger = SimpleNamespace(gate=lambda: False, lines=lambda: [], record=lambda *_: None)
    run = fixture_run(workers=[dict(model="m")], id="1", cwd=str(root))
    result = await review.assess(factory, run, ticket, ledger)
    assert result["action"] == "ask" and result["required"]
    assert "response limit" in result["reason"]
    assert "assessment" not in result and len(router.seen) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("available", [479, 480, 644, 2048])
async def test_review_uses_only_available_headroom(project, available):
    root, desk = project
    policy = save(desk.afs, root)
    ticket = review.Review(policy, desk.prefs, True)
    run = fixture_run(workers=[dict(model="m")], id="1", cwd=str(root))
    data = json.dumps(
        dict(
            goals=policy["goals"],
            kpis=policy["kpis"],
            request=run["goal"],
            patch=run["patch"],
            independent=True,
        ),
        ensure_ascii=False,
    )
    reserve = len(review.SYSTEM.encode()) + len(data.encode()) + 120
    route = AsyncMock(return_value=reply(json.dumps(GOOD)))
    router = SimpleNamespace(models={"m": object()}, route=route)
    factory = SimpleNamespace(backend=lambda _: SimpleNamespace(router=router))
    records = []
    ledger = SimpleNamespace(
        gate=lambda: False,
        lines=lambda: [
            ("daily", "tokens", 1000, 1000 + reserve + available),
            ("total", "tokens", 0, 100000),
        ],
        record=lambda rid, value: records.append(value),
    )
    result = await review.assess(factory, run, ticket, ledger)
    if available < 480:
        route.assert_not_awaited()
        assert not records and "budget" in result["reason"]
    else:
        route.assert_awaited_once()
        assert route.await_args.kwargs["config"] == {
            "force_model": "m",
            "max_tokens": min(1024, available),
        }
        assert records == [route.return_value] and result["assessment"] == GOOD
