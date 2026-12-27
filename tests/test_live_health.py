import socket
import pytest
from kaos.harness import live_health as health, release_target
from kaos.harness.actions_delivery import DeliveryError
from kaos.ui.releases import Releases
from tests.test_release_target import plan, desktop, Host, BASE, HEAD, REVERT

URLS = {k: f"https://{k}.example.org/health" for k in ("dev", "staging", "prod")}
CONFIG = dict(urls=URLS, metric="errors", direction="max", limit=1.5)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org",
        "https://localhost",
        "https://169.254.169.254",
        "https://a.example.com:444",
        "https://a.com?a=2",
        "https://a.com/#secret",
        "https://danilo@a.test",
        "https://a.com\n",
        "https://a.com/../x?access_token=aa",
    ],
)
def test_unsafe(url):
    with pytest.raises(DeliveryError):
        health.endpoint(url)


@pytest.mark.parametrize(
    "ip",
    [
        "::1",
        "fe80::1",
        "127.0.0.1",
        "10.1.2.3",
        "::ffff:127.0.0.1",
        "169.254.169.254",
        "ff02::1",
        "100.64.0.1",
    ],
)
def test_mixed_dns(monkeypatch, ip):
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, None, (x, 443)) for x in ["8.8.8.8", ip]]
    )
    with pytest.raises(DeliveryError, match="Private network"):
        health.fetch(URLS["prod"])


def test_signals():
    assert health.providers(["index.html"]) == []
    assert health.providers(["wrangler.jsonc", "vercel.json", "amplify.yml"]) == [
        "Vercel",
        "Cloudflare",
        "AWS",
    ]
    for config in [
        {},
        dict(CONFIG, limit=False),
        dict(CONFIG, limit=float("nan")),
        dict(CONFIG, urls=dict(URLS, dev=URLS["prod"])),
    ]:
        with pytest.raises(DeliveryError):
            health.configuration(config)


@pytest.mark.parametrize(
    "problem", ["none", "stale", "drift", "kpi", "missing", "baseline", "rollback", "permission"]
)
def test_release(tmp_path, monkeypatch, problem):
    folder = tmp_path / "project"
    folder.mkdir()
    host = Host()
    desk = desktop()
    releases = Releases(desk, api=host, home=tmp_path / "history")
    monkeypatch.setattr(release_target, "inspect", lambda *a, **k: plan())
    samples = []

    def probe(url):
        stage = next(k for k in URLS if URLS[k] == url)
        rev = host.refs[stage]
        samples.append((stage, rev))
        if rev == BASE:
            return dict(revision=rev, ok=problem != "baseline", errors=1)
        if rev == REVERT:
            return dict(revision=rev, ok=problem != "rollback", errors=1)
        if stage == "prod":
            if problem == "permission":
                desk.stopping = True
            if problem == "stale" or problem == "drift" and samples.count((stage, HEAD)) > 1:
                return dict(revision=BASE, ok=True, errors=0)
            if problem == "missing":
                return dict(revision=rev, ok=True)
            if problem in ("kpi", "rollback"):
                return dict(revision=rev, ok=True, errors=1.6)
        return dict(revision=rev, ok=True, errors=1.5)

    observe = health.observe
    monkeypatch.setattr(
        health, "observe", lambda *args: observe(*args, read=probe, sleep=lambda n: None)
    )
    approved = releases.command(
        str(folder), dict(action="release_check", repo="team/site", source="release", health=CONFIG)
    )
    assert not samples and not host.writes
    result = releases.command(
        str(folder),
        dict(action="release_start", token=approved["token"], approved=True, health=None),
    )
    assert result["plan"]["health"] == CONFIG
    if problem == "none":
        assert result["phase"] == "complete"
        assert samples.count(("prod", HEAD)) == 3
        assert result["health"]["prod"]["release"]["passed"]
    elif problem == "baseline":
        assert result["phase"] == "stopped" and not host.writes
    else:
        assert host.rollbacks == ["prod", "staging", "dev"]
        if problem in ("rollback", "permission"):
            assert result["phase"] == "attention"
            desk.stopping = False
            problem = "none"
            assert releases.recover_one(releases.key(str(folder)))["phase"] == "restored"
        else:
            assert result["phase"] == "restored" and result["health"]["prod"]["rollback"]["passed"]


def test_propagation_and_sampling():
    samples = iter([BASE, HEAD, HEAD, HEAD])
    saved = []
    delays = []
    health.observe(
        CONFIG,
        "prod",
        HEAD,
        "release",
        saved.append,
        lambda: True,
        read=lambda url: dict(ok=True, revision=next(samples), errors=1),
        sleep=delays.append,
    )
    assert delays == [5, 15, 15] and saved[-1]["passed"]


@pytest.mark.parametrize(
    "code,body,ok",
    [
        (200, b'{"ok":true}', True),
        (302, b'{"ok":true}', False),
        (200, b'{"ok":false,"ok":true}', False),
        (200, b" " * 9000, False),
    ],
)
def test_transport_pins_destination_and_limits_response(monkeypatch, code, body, ok):
    import io
    from unittest.mock import MagicMock

    tls = MagicMock()
    tls.makefile.return_value = io.BytesIO(
        f"HTTP/1.1 {code} Test\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: {len(body)}\r\n\r\n".encode()
        + body
    )
    raw = MagicMock()
    raw.__enter__.return_value = raw
    ctx = MagicMock()
    ctx.wrap_socket.return_value.__enter__.return_value = tls
    dns = MagicMock(return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, None, ("8.8.8.8", 443))])
    monkeypatch.setattr(health.socket, "getaddrinfo", dns)
    monkeypatch.setattr(health.socket, "socket", lambda *a: raw)
    monkeypatch.setattr(health.ssl, "create_default_context", lambda: ctx)
    if ok:
        assert health.fetch(URLS["prod"]) == dict(ok=True)
    else:
        with pytest.raises(DeliveryError):
            health.fetch(URLS["prod"])
    assert dns.call_count == 1
    raw.connect.assert_called_once_with(("8.8.8.8", 443))
    ctx.wrap_socket.assert_called_once_with(raw, server_hostname="prod.example.org")
    assert b"Host: prod.example.org" in tls.sendall.call_args[0][0]
