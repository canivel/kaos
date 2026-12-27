import os
from pathlib import Path

import httpx
import pytest

from kaos.harness import browser
from kaos.harness.factory import Factory
from kaos.harness.rollout import Delivery
from tests.test_factory import Editor, VERIFY
from tests.test_factory38 import project, sandbox, SPEC  # noqa: F401


@sandbox
async def test_delivery_approval_scope_and_rollback(project, monkeypatch):  # noqa: F811
    root, db = project
    original = (root / "upload.js").read_text()

    def replay(ws, commit, spec):
        return dict(passed=True, steps=[dict(action="uploads", passed=True, requests=2, saved=1)])

    if os.environ.get("KAOS_BROWSER_TEST"):
        monkeypatch.setattr(browser, "_package", lambda: Path(os.environ["KAOS_BROWSER_TEST"]))
        original = original.replace("      const key = crypto.randomUUID();", "").replace(
            "  for (", "  const key = crypto.randomUUID();\n  for ("
        )
    else:
        monkeypatch.setattr(browser, "run", replay)
    f = Factory(db, lambda _: Editor({"upload.js": source}))
    d = Delivery(f)
    bundles = []
    for version in ["first", "second"]:
        source = original + "\n// " + version
        run = f.start(
            str(root),
            "Adjust interface",
            [dict(model="a", task="Adjust upload")],
            VERIFY,
            "off",
            scenario=dict(SPEC, services=[]),
        )
        await f.wait(run["id"])
        assert run["state"] == "review", run["error"]
        with pytest.raises(ValueError):
            d.stage(run["id"])
        await f.apply(run["id"], "off")
        bundles.append(d.stage(run["id"])["id"])
    a, b = bundles
    scope = run["scope"]
    with pytest.raises(ValueError):
        d.change("other", 0, "promote", a)
    assert d.change(scope, 0, "promote", a)["stable"] == a
    with pytest.raises(ValueError):
        d.change(scope, 0, "canary", b, 10)
    with pytest.raises(ValueError):
        d.change(scope, 1, "promote", b)
    assert d.change(scope, 1, "canary", b, 10)["percent"] == 10
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=d.app(scope)), base_url="http://127.0.0.1"
    ) as client:
        seen = set()
        for i in range(80):
            client.cookies.set("kaos_preview", str(i))
            seen.add((await client.get("/upload.js")).headers["x-kaos-bundle"])
        assert seen == {a, b}
        assert (await client.get("/resume.py")).status_code == 404
        assert d.change(scope, 2, "promote", b)["stable"] == b
        assert (await client.get("/upload.js")).text.endswith("second")
        assert d.change(scope, 3, "rollback", b)["stable"] == a
        assert (await client.get("/upload.js")).text.endswith("first")


@sandbox
async def test_desktop_preview_requires_exact_approval(project, monkeypatch):  # noqa: F811
    from kaos.ui.desk import Desk, create_app

    root, db = project

    def replay(*args):
        return dict(passed=True, steps=[dict(action="uploads", passed=True, requests=2, saved=1)])

    monkeypatch.setattr(browser, "run", replay)
    desk = Desk(db, token="local")
    f = desk.factory
    source = (root / "upload.js").read_text() + "\n// stage test"
    f.backend = lambda name: Editor({"upload.js": source})
    run = f.start(
        str(root),
        "Update interface",
        [dict(model="test", task="Edit upload")],
        VERIFY,
        "off",
        scenario=SPEC,
    )
    await f.wait(run["id"])
    assert run["state"] == "review", run["error"]
    await f.apply(run["id"], "off")
    assert run["state"] == "applied"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(desk)),
        base_url="http://127.0.0.1",
        headers={"X-Kaos-Token": "local"},
    ) as client:

        async def post(action, **options):
            return await client.post(
                "/api/desk/factory", json=dict(action=action, id=run["id"], **options)
            )

        assert (await post("delivery")).json()["id"] is None
        assert (await post("stage")).status_code == 400
        result = await post("stage", approved=True)
        assert result.status_code == 200, result.text
        bundle = result.json()["id"]
        assert (await post("delivery")).json()["files"] == result.json()["files"]
        change = dict(change="promote", revision=0, bundle=bundle)
        assert (await post("delivery_change", **change)).status_code == 400
        assert (
            await post("delivery_change", **dict(change, bundle="other"), approved=True)
        ).status_code == 400
        promoted = await post("delivery_change", **change, approved=True)
        assert promoted.json()["target"]["stable"] == bundle
        assert (await post("delivery_change", **change, approved=True)).status_code == 400
        assert (await post("delivery_open", revision=1)).status_code == 400
        assert (await post("delivery_open", revision=0, approved=True)).status_code == 400
        served = await post("delivery_open", revision=1, approved=True)
        assert served.status_code == 200, served.text
        try:
            async with httpx.AsyncClient(base_url=served.json()["url"], trust_env=False) as web:
                assert (await web.get("/upload.js")).text.endswith("stage test")
                assert (
                    await web.get("/upload.js", headers={"Host": "invalid.test"})
                ).status_code == 400
        finally:
            assert (await post("delivery_end", approved=True)).status_code == 200
        assert not desk.workspace.url("delivery")
