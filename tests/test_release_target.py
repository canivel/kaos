"""Release previews, approval, crash recovery and no-clobber rollback."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from kaos.harness import release_target as target
from kaos.harness.actions_delivery import DeliveryError
from kaos.ui.releases import Releases, exclusive
from tests.test_actions_delivery import Host, BASE, PIN, HEAD, REVERT


def plan():
    return dict(
        repo="team/site",
        repo_id=77,
        main=PIN,
        source="release",
        revision="f" * 40,
        workflow="kaos.yml",
        tree="1" * 40,
        digest="1" * 64,
        origin=BASE,
        bases=dict.fromkeys(target.STAGES, BASE),
        changed=["site"],
        count=1,
    )


def desktop():
    return SimpleNamespace(stopping=False, prefs=lambda: dict(mode="ask"))


@pytest.mark.parametrize(
    "case",
    [
        "approved",
        "lost",
        "later",
        "failed",
        "closed",
        "drift",
        "recovery",
        "changed",
        "denied",
        "expired",
    ],
)
def test_releases(tmp_path, monkeypatch, case):
    source = tmp_path / "folder"
    source.mkdir()
    folder = str(source)
    repo = Host()
    desk = desktop()
    current = plan()
    monkeypatch.setattr(target, "inspect", lambda *args, **kwargs: current.copy())
    thrown = False

    class LostProcess(BaseException):
        pass

    def transport(path, method, data):
        nonlocal thrown
        result = repo(path, method, data)
        if method == "PATCH" and path.endswith("/prod") and not thrown:
            thrown = True
            if case == "lost":
                raise TimeoutError
            if case == "closed":
                desk.stopping = True
            if case == "failed":
                repo.failed = "prod"
            if case in ("later", "drift", "recovery"):
                raise LostProcess
        if method == "PATCH" and data["sha"] == REVERT:
            raise TimeoutError  # Even rollback acknowledgements can be lost
        return result

    home = tmp_path / "history"
    r = Releases(desk, api=transport, home=home)
    sent = r.command(folder, dict(action="release_check", repo="team/site", source="release"))
    assert not repo.writes
    start = dict(action="release_start", token=sent["token"], approved=True)
    if case in ("changed", "denied", "expired"):
        if case == "changed":
            current["revision"] = "2" * 40
        if case == "denied":
            start["approved"] = False
        if case == "expired":
            monkeypatch.setattr("kaos.ui.releases.time.monotonic", lambda: 10**15)
        with pytest.raises(DeliveryError):
            r.command(folder, start)
        assert not repo.writes
        return
    if case in ("later", "drift", "recovery"):
        with pytest.raises(LostProcess):
            r.command(folder, start)
        assert repo.refs["prod"] == HEAD
        if case == "drift":
            repo.refs["prod"] = "9" * 40
        if case == "later":
            repo.private = False
        new = Releases(desktop(), api=transport, home=home)
        with exclusive(home / "writing.lock"):
            new.recover()
            assert not repo.rollbacks
        new.recover()
        result = new.command(folder, dict(action="release_status"))
        if case == "drift":
            assert result["phase"] == "attention" and repo.refs["prod"] == "9" * 40
            assert repo.rollbacks == ["staging", "dev"]
            return
        if case == "later":
            assert result["phase"] == "attention" and not repo.rollbacks
            repo.private = True
            result = new.command(folder, dict(action="release_recover", approved=True))
    else:
        result = r.command(folder, start)
    if case == "approved":
        assert result["phase"] == "complete" and not repo.rollbacks
    else:
        assert result["phase"] == "restored"
        assert repo.rollbacks == ["prod", "staging", "dev"]
        assert all(repo.refs[stage] == REVERT for stage in target.STAGES)
    with pytest.raises(DeliveryError):
        r.command(folder, start)
    assert not r.command(str(tmp_path), dict(action="release_status"))


@pytest.mark.parametrize(
    "bad", ["prod", "kaos/test", "a..b", "../bad", "release?test", "a/", "/", "a.lock", None]
)
def test_disallow_ambiguous_refs(bad):
    with pytest.raises(DeliveryError):
        target.branch(bad)


def test_dispatch_contract():
    body = (
        Path(__file__).resolve().parents[1] / "scripts/private_booking_demo/actions/kaos.yml"
    ).read_bytes()
    target.check_workflow(body)
    for old, new in [
        (b"contents: read", b"contents: write"),
        (b"needs: staging", b"needs: ci"),
        (b"Verify candidate", b"skip"),
        (b"environment: prod", b"environment: dev"),
        (b"steps:", b"continue-on-error: true\n    steps:"),
    ]:
        with pytest.raises((DeliveryError, ValueError)):
            target.check_workflow(body.replace(old, new))


def test_drift_while_runner_waits(monkeypatch):
    host = Host()
    remote = target.client(plan(), api=host)
    remote.run_id = 6
    remote.commit = HEAD

    def wait(stage, permitted):
        host.refs["prod"] = "7" * 40

    monkeypatch.setattr(remote, "wait", wait)
    with pytest.raises(DeliveryError, match="branches changed"):
        remote.promote("dev", lambda: True)
    assert not host.moves and not remote.pending


def test_non_web_source_and_custom_workflow():
    import base64

    host = Host()
    source = "f" * 40
    tree = "2" * 40

    def api(path, method, data):
        assert method == "GET" and not data
        if path.endswith("team/site"):
            return dict(host(path, method, data), permissions={"push": True})
        if path.endswith("git/ref/heads/release"):
            return {"object": {"sha": source}}
        if path.endswith("actions/workflows/service.yaml"):
            return {"state": "active", "path": ".github/workflows/service.yaml"}
        if "contents/.github/workflows" in path:
            raw = (
                Path(__file__).resolve().parents[1]
                / "scripts/private_booking_demo/actions/kaos.yml"
            ).read_bytes()
            return dict(type="file", encoding="base64", content=base64.b64encode(raw))
        if "/environments?" in path:
            return {"environments": [dict(name=k) for k in ("dev", "staging", "prod")]}
        if path.endswith("git/commits/" + source):
            return {"tree": {"sha": tree}}
        if "/git/trees/" in path:
            return dict(truncated=False, tree=[dict(path="service", sha=path[-40:])])
        return host(path, method, data)

    result = target.inspect("team/site", "release", "service.yaml", api=api)
    assert result["tree"] == tree and result["changed"] == ["service"]
    assert result["workflow"] == "service.yaml" and not host.writes
