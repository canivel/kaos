# ruff: noqa: F811
from copy import deepcopy
import asyncio
import pytest

from kaos import Kaos
from kaos.harness import machines, checks, check_catalog, factory_insights
from kaos.harness.factory import Factory, KEY
from kaos.harness.slack_host import Hub, DENIED, AllowanceExceeded
from kaos.harness.slack_factory import Engine
from kaos.harness.workspace import scope_key
from tests.test_slack_host import hub, T, VERIFY, ACCEPT  # noqa:F401


async def test_shared_call_limits_atomic_and_scoped(hub):
    cfg = deepcopy(hub.cfg)
    cfg["pool"] = 2
    cfg["projects"]["board"]["pool"] = 1
    hub = Hub(hub.home, cfg, hub.engine, clock=lambda: T)
    hub.engine.ask.return_value = "ok"
    for u in ["UMIA", "ULEO"]:
        await hub.handle(u, "project board")
    answers = await asyncio.gather(
        *(hub.handle(u, "ask how") for u in ["UMIA", "ULEO"]), return_exceptions=True
    )
    assert sum(isinstance(x, AllowanceExceeded) for x in answers) == 1
    assert "1/2" in await hub.handle("UMIA", "usage")
    assert "1/1" in await hub.handle("UMIA", "usage")
    assert "ok" in await hub.handle("UOUT", "ask other")
    with pytest.raises(AllowanceExceeded):
        await hub.handle("UOUT", "ask more")
    hub.clock = lambda: T + 86400
    assert "ok" in await hub.handle("UMIA", "ask today")
    assert hub.engine.ask.await_count == 3


async def test_inheritance_and_apps(hub):
    cfg = deepcopy(hub.cfg)
    cfg["roles"] = {"UREV": "viewer", "ULEO": "viewer"}
    cfg["apps"] = {"fix": "Edit only core.py. {{request}}"}
    hub = Hub(hub.home, cfg, hub.engine)
    for u in ["UMIA", "ULEO", "UREV"]:
        await hub.handle(u, "project board")
    assert DENIED in await hub.handle("UREV", "build hi")
    assert DENIED in await hub.handle("UREV", "read note")
    assert DENIED in await hub.handle("UREV", "app fix hi")
    assert DENIED in await hub.handle("UREV", "approve hi")
    assert "fix" in await hub.handle("ULEO", "apps")
    assert "awaits" in await hub.handle("UMIA", "app fix hi")
    assert hub.engine.prepare.await_args.args[2] == "Edit only core.py. hi"
    hub.engine.run.assert_not_awaited()
    for bad in (dict(pool=-1), dict(roles={"UHACK": "builder"}), dict(apps={"fix": "missing"})):
        with pytest.raises(ValueError):
            Hub(hub.home, dict(cfg, **bad), None)


async def test_review_catalog(hub, tmp_path):
    cfg = deepcopy(hub.cfg)
    second = tmp_path / "other"
    second.mkdir()
    cfg["projects"]["api"] = dict(cfg["projects"]["board"], root=str(second.resolve()))
    cfg["curators"] = ["ULEO"]
    cfg["personal"]["UMIA"]["sharing"] = True
    for spec in cfg["projects"].values():
        spec["sharing"] = True
    engine = Engine(hub.home, {}, "local", None)
    hub = Hub(hub.home, cfg, engine, clock=lambda: T)
    key = scope_key(cfg["personal"]["UMIA"]["root"])
    rule = checks.canonical(checks.Rule(".", "call", "legacy"))
    token = check_catalog.fingerprint(rule)
    with Kaos(str(engine.path("personal:UMIA"))) as db:
        Factory(db, None).bank.add(key, "record", rule, kind="check", subject="private-note")
    assert token in await hub.handle("UMIA", "rules")
    assert DENIED in await hub.handle("UMIA", "offer " + token + " organization")
    draft = (
        (await hub.handle("UMIA", "offer " + token + " board")).split("Offered ")[1].split(".")[0]
    )
    for u in ["UMIA", "ULEO", "UREV"]:
        await hub.handle(u, "project board")
    assert DENIED in await hub.handle("UMIA", "adopt " + draft)
    assert DENIED in await hub.handle("UREV", "adopt " + draft)
    assert "inspect-check" in await hub.handle("ULEO", "adopt " + draft)
    inspect = await hub.handle("ULEO", "inspect-check " + draft)
    assert token in inspect and "private-note" not in inspect
    assert "No change" in await hub.handle("ULEO", "adopt " + draft)
    proof = dict(path="core.py", broken="legacy()", valid=["new()", "alternate()"])
    # An admin adding a proof must not discard the offer. A failed DM
    # delivery must not create permission to adopt the unseen rule.
    cfg["projects"]["board"]["proofs"] = {token: proof}
    hub = Hub(hub.home, cfg, engine, clock=lambda: T)
    from tests.test_slack_host import event
    from unittest.mock import AsyncMock

    hub.recover()
    hub.prune()
    assert draft in await hub.handle("ULEO", "catalog")
    assert hub.accept(event(21, "ULEO", "inspect-check " + draft))
    assert await hub.once(AsyncMock(return_value=False))
    assert "inspect-check" in await hub.handle("ULEO", "adopt " + draft)
    await hub.handle("ULEO", "inspect-check " + draft)
    assert "installed" in await hub.handle("ULEO", "adopt " + draft)
    org = (
        (await hub.handle("UMIA", "offer " + token + " organization"))
        .split("Offered ")[1]
        .split(".")[0]
    )
    await hub.handle("ULEO", "inspect-check " + org)
    assert "Approved" in await hub.handle("ULEO", "adopt " + org)
    await hub.handle("ULEO", "project api")
    assert token not in await hub.handle("ULEO", "rules")
    assert org in await hub.handle("ULEO", "catalog")
    hub.cfg["projects"]["api"]["proofs"] = {token: dict(proof, valid=["new()", "legacy()"])}
    await hub.handle("ULEO", "inspect-check " + org)
    assert "No change" in await hub.handle("ULEO", "adopt " + org)
    hub.cfg["projects"]["api"]["proofs"] = {token: proof}
    await hub.handle("ULEO", "inspect-check " + org)
    assert "installed" in await hub.handle("ULEO", "adopt " + org)
    assert "withdrawn" in await hub.handle("UMIA", "withdraw " + org)
    assert org not in await hub.handle("ULEO", "catalog")


async def test_machine_dispatch_and_revocation(hub, monkeypatch):
    root = hub.cfg["projects"]["board"]["root"]
    machines.enable("app", root, "fake", VERIFY, ACCEPT, 5)

    async def loop(host, request):
        return await machines.respond(None, request)

    monkeypatch.setattr(machines, "exchange", loop)
    await machines.register("lab", "somehost", "app")
    assert (await machines.contact("lab"))["status"] == "reachable"
    assert "somehost" not in str(machines.directory())
    machines.remove("app", station=True)
    with pytest.raises(ValueError):
        await machines.contact("lab", "No build")
    machines.enable("app", root, "fake", VERIFY, ACCEPT, 5)
    with pytest.raises(ValueError):
        await machines.contact("lab", "No build")
    with pytest.raises(ValueError):
        await machines.respond(None, {"project": "app", "action": "ping", "cwd": "/tmp"})
    machines.remove("lab")
    assert not machines.directory()


def test_insights_no_prompts(tmp_path):
    with Kaos(str(tmp_path / "db")) as db:
        for name in ("project", "project", "other"):
            rid = db.spawn("test")
            db.set_state(
                rid,
                KEY,
                dict(
                    id=rid,
                    scope=name,
                    exit=0,
                    state="review",
                    goal="private",
                    workers=[dict(attempts=[{}, {}], hits=1, repaired=1)],
                    acceptance="hidden",
                    gates=[dict(worker=0, passed=True)],
                    usage=dict(tokens=123, calls=4),
                ),
            )
        report = factory_insights.summary(db, "project")
        assert report["accepted"] == 2 and report["retries"] == 2 and report["tokens"] == 246
        assert "hidden" not in str(report) and "private" not in str(report)


@pytest.mark.parametrize("answer,expected", [(1, "failed"), (2, "review")])
async def test_machine_real_gate_never_applies(hub, answer, expected):
    from tests.test_factory import Editor
    from kaos.harness.workspace import detect_sandbox
    from pathlib import Path

    if detect_sandbox() == "none":
        pytest.skip("Requires an offline sandbox.")
    root = hub.cfg["projects"]["board"]["root"]
    machines.enable("project", root, "local", VERIFY, ACCEPT, 8)
    with Kaos(str(hub.home / "station.db")) as db:
        service = Factory(db, lambda _: Editor({"core.py": f"def value():return {answer}\n"}))
        ping = await machines.respond(service, dict(action="ping", project="project"))
        result = await machines.respond(
            service, dict(action="build", project="project", goal="Fix the return value", **ping)
        )
        run = service.get(result["run"])
        assert result["state"] == expected, run.get("error")
        assert "-1" in (Path(root) / "core.py").read_text()
        assert "goal" not in result and "patch" not in result


def test_station_cli_protocol(hub, tmp_path):
    import json
    from click.testing import CliRunner
    from kaos.cli.factory import factory

    machines.enable("board", hub.cfg["projects"]["board"]["root"], "fake", VERIFY, ACCEPT, 5)
    r = CliRunner().invoke(
        factory,
        ["--db", str(tmp_path / "cli.db"), "station-request"],
        input='{"project":"board","action":"ping"}\n',
    )
    assert r.exit_code == 0, r.output
    assert json.loads(r.output) == dict(revision=machines.station("board")[0])


async def test_station_approval_is_bound_to_detected_tests(hub, tmp_path):
    from kaos.ui.workspace import handle, Workspace
    from types import SimpleNamespace
    from pathlib import Path

    with Kaos(str(tmp_path / "desk.db")) as db:
        desk = SimpleNamespace(
            workspace=Workspace(), afs=db, config={}, models=lambda: [dict(name="fake")]
        )
        root = Path(hub.cfg["projects"]["board"]["root"])
        for script in ("smoke.py", "acceptance.py"):
            (root / script).write_text("pass")
        options = await handle(desk, dict(action="station_options", cwd=str(root)), "ask")
        packet = dict(
            options, action="station_enable", name="board", model="fake", calls=2, approved=True
        )
        for cfg, mode in (
            ({}, "plan"),
            (dict(approved=False), "ask"),
            (dict(verify="unknown"), "ask"),
            (dict(model="other"), "ask"),
            (dict(identity=[-1, 0]), "ask"),
        ):
            with pytest.raises(ValueError):
                await handle(desk, dict(packet, **cfg), mode)
        assert not machines.enabled()
        assert (await handle(desk, packet, "ask"))["enabled"]
        with pytest.raises(ValueError):
            await handle(desk, packet, "ask")
        await handle(desk, dict(action="station_disable", approved=True, name="board"), "readonly")
        assert not machines.enabled()


def test_project_cost_and_mcp(tmp_path):
    import json
    from kaos.harness.mcp_tools import dispatch
    from kaos.harness.budget import Ledger
    from types import SimpleNamespace

    with Kaos(str(tmp_path / "money.db")) as db:
        rid = db.spawn("build")
        ledger = Ledger(db, rid)
        for model in ("claude:local", "paid"):
            ledger.record(
                rid,
                SimpleNamespace(
                    model=model,
                    usage={
                        "prompt_tokens": 100,
                        "completion_tokens": 10,
                        "detail": {"cache_read": 42},
                        "cost_usd": 0.25,
                    },
                ),
            )
        db.set_state(
            rid,
            KEY,
            dict(
                id=rid,
                scope=scope_key(str(tmp_path)),
                exit=0,
                state="review",
                gates=[dict(worker=0, passed=True)],
                acceptance="secret test",
                usage=ledger.spent,
            ),
        )
        reply = dispatch(db, "harness_factory_runs", dict(cwd=str(tmp_path), insights=True))
        result = json.loads(reply)["insights"]
        assert result["reported_usd"] == 0.25 and result["plan_calls"] == 1
        assert result["cached_input"] == 84 and result["calls_per_acceptance"] == 2
        assert result["models"]["paid"]["tokens"] == 110 and "secret test" not in reply


async def test_packaged_host_fallback_and_no_retry(monkeypatch, hub):
    from kaos import setup_check
    from pathlib import Path

    root = hub.home.parent
    monkeypatch.setenv("KAOS_HOME", str(root / ".kaos"))
    monkeypatch.setattr(Path, "home", lambda: root)
    program = root / "test-binary"
    program.touch()
    monkeypatch.setattr(setup_check, "packaged", lambda: True)
    monkeypatch.setattr(setup_check, "cli_binary", lambda: program)
    machines.prepare_desktop()
    machines.prepare_desktop()
    launcher = root / ".kaos/factory-station"
    if machines.os.name == "posix":
        assert launcher.resolve() == program
    else:
        assert not launcher.is_symlink() and not launcher.exists()
    calls = []

    async def transport(host, packet, *, bundled=False):
        calls.append((packet["action"], bundled))
        if not bundled or packet["action"] == "build":
            raise ValueError
        return dict(revision="a" * 32)

    monkeypatch.setattr(machines, "exchange", transport)
    await machines.register("desk", "lab", "board")
    with pytest.raises(ValueError):
        await machines.contact("desk", "Make a change")
    assert calls == [("ping", False), ("ping", True), ("build", True)]


def test_overview_is_folder_specific_even_in_a_shared_scope(tmp_path):
    from types import SimpleNamespace

    with Kaos(str(tmp_path / "desk.db")) as db:
        folder = str(tmp_path / "one")
        for scope, name in (("shared", "one"), ("shared", "two"), ("other", "one")):
            rid = db.spawn("test")
            db.set_state(
                rid,
                KEY,
                dict(
                    id=rid,
                    state="review",
                    updated=10,
                    cwd=str(tmp_path / name),
                    scope=scope,
                    goal=scope + name,
                    files=["private.txt"],
                    workers=[],
                    usage=dict(tokens=24),
                    patch="private changes",
                ),
            )
        factory = SimpleNamespace(afs=db, get=lambda i: db.get_state_or(i, KEY))
        info = factory_insights.overview(factory, "shared", folder)
        assert info["latest"]["goal"] == "sharedone"
        assert info["latest"]["files"] == 1
        assert "private" not in str(info) and "sharedtwo" not in str(info)
        assert info["stats"] == factory_insights.summary(db, "shared")
        assert info["stats"]["tokens"] == 48
        assert factory_insights.overview(factory, "shared", "missing")["latest"] is None


def test_active_build_can_be_opened_without_counting_it_as_finished(tmp_path):
    from types import SimpleNamespace

    with Kaos(str(tmp_path / "desk.db")) as db:
        rid = db.spawn("test")
        run = dict(id=rid, state="building", goal="repair", updated=12, scope="app", cwd="here")
        db.set_state(rid, KEY, run)
        factory = SimpleNamespace(afs=db, get=lambda i: run)
        info = factory_insights.overview(factory, "app", "here")
        assert info["latest"]["id"] == rid and info["stats"]["builds"] == 0
        factory.get = lambda i: dict(run, scope="different")
        assert factory_insights.overview(factory, "app", "here")["latest"] is None


def test_failed_overview_shows_shared_file_without_publishing_worker_details(tmp_path):
    from types import SimpleNamespace

    with Kaos(str(tmp_path / "desk.db")) as db:
        rid = db.spawn("test")
        run = dict(
            id=rid,
            state="failed",
            goal="fix",
            updated=8,
            scope="app",
            cwd="here",
            workers=[dict(files=["shared.py", "other.py"]), dict(files=["shared.py"])],
            error="private failure details",
        )
        db.set_state(rid, KEY, run)
        factory = SimpleNamespace(afs=db)
        latest = factory_insights.overview(factory, "app", "here")["latest"]
        assert latest["shared_file"] == "shared.py"
        assert "other.py" not in str(latest) and "private" not in str(latest)
        db.set_state(rid, KEY, dict(run, write_attempted=True))
        assert "shared_file" not in factory_insights.overview(factory, "app", "here")["latest"]
