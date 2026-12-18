"""The physical iPhone trial exposes only one encrypted send capability."""

import base64
import ipaddress

from cryptography import x509
import httpx
import pytest

from mobile.phone_trial import PATH, certificate, ingress, private_address


def test_trial_network_and_identity(tmp_path):
    for value in ["0.0.0.0", "127.0.0.1", "203.0.113.15", "172.32.0.1", "localhost", "::1"]:
        with pytest.raises(ValueError):
            private_address(value)
    ip = private_address("192.168.1.9")
    cert = x509.load_der_x509_certificate(base64.b64decode(certificate(ip, tmp_path)))
    assert cert.extensions.get_extension_for_class(
        x509.SubjectAlternativeName
    ).value.get_values_for_type(x509.IPAddress) == [ipaddress.ip_address("192.168.1.9")]
    assert not cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    assert cert != x509.load_der_x509_certificate(base64.b64decode(certificate(ip, tmp_path)))


@pytest.mark.asyncio
async def test_trial_rejects_other_capabilities_and_paths():
    calls = []

    async def relay(request):
        calls.append(request)
        return httpx.Response(200, content=b"encrypted reply")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(relay), base_url="http://127.0.0.1:8765"
    ) as local:
        app = ingress(local, "only-this-phone")
        headers = {
            "Authorization": "Relay only-this-phone",
            "Content-Type": "application/octet-stream",
        }
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://192.168.1.9", headers=headers
        ) as c:
            for path in [
                "/desk",
                "/api/desk/phone",
                "/v1/build",
                "/v1/relay/pull",
                "/v1/relay/reply",
                "/v1/relay/open",
            ]:
                assert (await c.post(path, content=b"a" * 100)).status_code == 404
            assert (await c.get(PATH)).status_code == 405
            for extra in [
                {"Authorization": "Relay other"},
                {"Origin": "https://example.org"},
                {"Content-Type": "text/plain"},
            ]:
                assert (await c.post(PATH, headers=extra, content=b"a" * 100)).status_code == 403
            assert (await c.post(PATH + "?next=/desk", content=b"a" * 100)).status_code == 403
            for bad in [b"", b"a" * 27, b"a" * 5001]:
                assert (await c.post(PATH, content=bad)).status_code == 413
            assert not calls
            result = await c.post(PATH, content=b"b" * 100, headers={"Cookie": "private"})
            assert result.content == b"encrypted reply"
            assert result.headers["cache-control"] == "no-store"
            assert len(calls) == 1
            assert calls[0].headers["authorization"] == headers["Authorization"]
            assert "cookie" not in calls[0].headers
            assert str(calls[0].url) == "http://127.0.0.1:8765/v1/relay/send"


@pytest.mark.asyncio
async def test_loopback_trial_tls_to_desk(tmp_path, monkeypatch):
    import json
    import ssl
    import time
    from benchmarks.factory.review_client import Device
    from kaos.harness.relay_host import Channel, headers, open_box, seal
    from mobile import phone_trial
    from tests.test_remote_chat import make_desk

    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("KAOS_RELAY_GRANT", raising=False)
    monkeypatch.setattr(phone_trial, "private_address", ipaddress.IPv4Address)
    data = {}
    monkeypatch.setattr(
        phone_trial, "deliver", lambda _, path: data.update(json.loads(path.read_text()))
    )
    desk, root = make_desk(tmp_path)
    try:
        conv = await desk.open(str(root))
        async with phone_trial.connect(desk, conv, "127.0.0.1", "test") as host:
            url = f"https://127.0.0.1:{data['port']}"
            trust = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            trust.load_verify_locations(cadata=base64.b64decode(data["certificate"]))
            async with httpx.AsyncClient(base_url=url, verify=trust, trust_env=False) as client:
                _, token, key, invite = data["code"].split(".")
                cipher = Channel(key, invite).cipher

                async def call(auth, body):
                    packet = seal(
                        cipher, f"{int(time.time())}\n{auth}\n".encode() + body, b"kaos-request-v1"
                    )
                    result = await client.post(
                        PATH,
                        content=packet,
                        headers={**headers(token), "Content-Type": "application/octet-stream"},
                    )
                    assert result.status_code == 200
                    return open_box(cipher, result.content, b"kaos-response-v1" + packet[:12])

                signer = Device()
                pair = await call(
                    "Bearer " + invite,
                    json.dumps(dict(action="pair", name="iPhone", public=signer.public)).encode(),
                )
                device = json.loads(pair[1:])["device"]

                async def status():
                    sig, body = signer.sign(dict(action="status", device=device))
                    return await call("Device " + sig, body)

                assert json.loads((await status())[1:])["state"] == "pending"
                host.manage("confirm", device)
                assert json.loads((await status())[1:])["state"] == "ready"
                host.manage("revoke", device)
                assert await status() == b"\x00"
        assert desk.phone.host is None
    finally:
        await desk.shutdown()
        desk.afs.close()
