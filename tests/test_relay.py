import asyncio
import json
import time

import httpx
import pytest
from cryptography.exceptions import InvalidTag

from benchmarks.factory.review_client import Device
from kaos.harness.companion import Review
from kaos.harness.relay import Broker, token
from kaos.harness.relay_host import Channel, headers, open_box, seal
from tests.test_companion import running, project, sandbox  # noqa: F401


@pytest.mark.asyncio
async def test_live_relay(running):  # noqa: F811
    service, run = running
    review = Review(service)
    rid = run["id"]
    try:
        args = dict(change="invite", approved=True, transport="relay")
        resp = await review.command(rid, args)
        prefix, client, key, invite = resp["invite"].split(".")
        assert prefix == "k4" and resp["port"] != resp["relay_port"]
        url = "http://127.0.0.1:" + str(resp["relay_port"])
        signer = Device()
        cipher = Channel(key, invite).cipher
        async with httpx.AsyncClient(base_url=url, trust_env=False) as c:
            assert (await c.get("/desk")).status_code == 404
            assert (await c.post("/v1/build")).status_code == 404

            async def exchange(auth, body, offset=0):
                packet = seal(
                    cipher,
                    str(int(time.time()) + offset).encode() + b"\n" + auth.encode() + b"\n" + body,
                    b"kaos-request-v1",
                )
                response = await c.post("/v1/relay/send", headers=headers(client), content=packet)
                assert response.status_code == 200
                with pytest.raises(InvalidTag):
                    open_box(cipher, response.content, b"kaos-response-v1" + b"0" * 12)
                return open_box(cipher, response.content, b"kaos-response-v1" + packet[:12])

            pair = json.dumps(dict(name="Phone", public=signer.public, action="pair")).encode()
            assert await exchange("Bearer " + invite, pair, -70) == b"\x00"
            peer = json.loads((await exchange("Bearer " + invite, pair))[1:])["device"]
            assert await exchange("Bearer " + invite, pair) == b"\x00"
            sig, body = signer.sign(dict(action="status", device=peer))
            assert json.loads((await exchange("Device " + sig, body))[1:])["state"] == "pending"
            await review.command(rid, dict(change="confirm", approved=True, device=peer))
            assert await exchange("Device " + sig, body) == b"\x00"
            sig, body = signer.sign(dict(action="status", device=peer))
            view = await exchange("Device " + sig, body)
            assert b"private" not in view and json.loads(view[1:])["state"] == "building"
            await review.command(rid, dict(change="revoke", approved=True, device=peer))
            sig, body = signer.sign(dict(action="status", device=peer))
            assert await exchange("Device " + sig, body) == b"\x00"
    finally:
        await review.close()
    assert review.host is None


@pytest.mark.asyncio
async def test_capacity_isolation_timeout_and_close():
    issuer = token()
    now = [100]
    broker = Broker(issuer, clock=lambda: now[0], limit=2)
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1/v1/relay/", transport=httpx.ASGITransport(app=broker.app())
    ) as c:

        async def call(op, key, data=b""):
            return await c.post(op, headers=headers(key), content=data)

        assert (await call("open", token())).status_code == 403
        w, a = (await call("open", issuer)).text.split(".")
        other, b = (await call("open", issuer)).text.split(".")
        assert (await call("open", issuer)).status_code == 429
        assert (await call("pull", a)).status_code == 403
        assert (await call("send", w)).status_code == 403
        assert (await call("send", a, b"x" * 5001)).status_code == 413
        pending = asyncio.create_task(call("send", a, b"x" * 30))
        packet = (await call("pull", w)).content
        assert packet[16:] == b"x" * 30
        assert (await call("send", a, b"x" * 30)).status_code == 409
        assert (await call("reply", other, packet)).status_code == 409
        assert (await call("reply", w, b"y" * 40)).status_code == 409
        assert (await call("close", w)).status_code == 204
        assert (await pending).status_code == 403
        now[0] += 3601
        assert (await call("send", b, b"x" * 30)).status_code == 403
        assert not broker.clients


def test_cli_and_readonly_mcp():
    from click.testing import CliRunner
    from kaos.cli.factory import relay_check
    from kaos.harness.mcp_tools import dispatch

    result = CliRunner().invoke(relay_check)
    assert result.exit_code == 0, result.exception
    report = json.loads(result.output)
    assert report.pop("exchange") == report.pop("revocation") == "passed"
    assert not report["hosted"] and not report["outbound_default"]
    assert json.loads(dispatch(None, "harness_factory_runs", dict(relay=True))) == {"relay": report}


@pytest.mark.asyncio
async def test_separate_host_trial_and_grant_cleanup(running, monkeypatch):  # noqa: F811
    from kaos.harness.relay import grant, trial
    from kaos.harness.relay_host import Bridge
    from kaos.harness.companion import Host
    import os

    if os.name != "posix":
        pytest.skip("Owner-only file grant trial")
    service, run = running
    async with trial(2) as (a, b):
        port, key = grant(a)
        assert grant(b)[0] == port and grant(b)[1] != key
        b.chmod(0o644)
        with pytest.raises(ValueError):
            grant(b)
        monkeypatch.setenv("KAOS_RELAY_GRANT", str(a))
        async with Bridge(Host(service, run["id"])) as bridge:
            assert bridge.port == port
            invitation = await bridge.invite("review")
            assert key not in invitation
    assert not a.exists() and not b.exists()


@pytest.mark.asyncio
async def test_revoking_a_workspace_does_not_cancel_another():
    from kaos.harness.relay import Pool

    pool = Pool(2, limit=1)
    a, b = pool.workspaces
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1/v1/relay/", transport=httpx.ASGITransport(app=pool.app())
    ) as c:

        async def call(op, key, data=b""):
            return await c.post(op, headers=headers(key), content=data)

        one, first = (await call("open", a)).text.split(".")
        assert (await call("open", a)).status_code == 429
        two, second = (await call("open", b)).text.split(".")
        request = asyncio.create_task(call("send", second, b"x" * 36))
        packet = (await call("pull", two)).content
        assert (await call("reply", one, packet)).status_code == 409
        pool.revoke(a)
        assert (await call("open", a)).status_code == 403
        assert (await call("send", first, b"x" * 30)).status_code == 403
        assert (await call("reply", two, packet)).status_code == 204
        assert (await request).content == b"x" * 36
