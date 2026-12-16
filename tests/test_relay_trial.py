"""Opaque local transport to the existing single-build observer."""

import pytest

from benchmarks.factory.review_client import Device
from benchmarks.factory.runners.relay import Viewer, provision, respond, _seal
from kaos.harness.companion import Host
from tests.test_companion import running, project, sandbox  # noqa: F401


def _link(host, clock):
    key = Device()
    code = host.invite()
    device = host.redeem(code, "Reader", key.public)["device"]
    with pytest.raises(PermissionError):
        provision(host, device)
    host.manage("confirm", device)
    link = provision(host, device)
    return link, Viewer(link, key, clock)


def test_bound_status_only_and_reconnect(running):  # noqa: F811
    service, run = running
    now = [100]
    host = Host(service, run["id"], clock=lambda: now[0])
    link, viewer = _link(host, host.clock)
    second, _ = _link(host, host.clock)
    packet = viewer.request()
    for bad in [packet[:-1], packet[:20]+bytes([packet[20]^1])+packet[21:]]:
        with pytest.raises(ValueError):
            respond(host, link, bad)
    with pytest.raises(ValueError):
        respond(host, second, packet)
    result = respond(host, link, packet)
    assert len(result) == len(packet)
    assert all(x.encode() not in result+packet for x in (link.device, "private", "building"))
    with pytest.raises(ValueError):
        respond(host, link, packet)
    with pytest.raises(ValueError):
        viewer.receive(packet)
    assert viewer.receive(result) == dict(
        assignments=1, finished=0, passed=0, checks=0, state="building"
    )
    with pytest.raises(ValueError):
        viewer.receive(result)
    lost = respond(host, link, viewer.request())
    now[0] += 2
    fresh = viewer.request()
    with pytest.raises(ValueError):
        viewer.receive(lost)
    assert viewer.receive(respond(host, link, fresh))["state"] == "building"
    old = viewer.request()
    now[0] += 15
    with pytest.raises(ValueError, match="Expired"):
        respond(host, link, old)
    delayed = respond(host, link, viewer.request())
    now[0] += 15
    with pytest.raises(ValueError, match="live"):
        viewer.receive(delayed)
    last = viewer.request()
    host.manage("revoke", link.device)
    with pytest.raises(PermissionError):
        respond(host, link, last)


def test_relay_is_not_a_new_authority(running):  # noqa: F811
    service, run = running
    host = Host(service, run["id"])
    link, viewer = _link(host, host.clock)
    for name in ("leave", "pause", "note", "cancel", "endorse"):
        sig, body = viewer.signer.sign(dict(device=link.device, action=name))
        with pytest.raises(PermissionError):
            respond(host, link, _seal(link, [int(host.clock()), sig, body.decode()]))
    other = Viewer(link, Device(), host.clock)
    with pytest.raises(ValueError):
        respond(host, link, other.request())
    assert viewer.receive(respond(host, link, viewer.request()))["state"] == "building"
    host.disconnect()
    with pytest.raises(ValueError):
        respond(host, link, viewer.request())


@pytest.mark.parametrize("mode", ["account", "generation", "idle", "reordered"])
def test_link_rechecks_current_context(running, mode):  # noqa: F811
    service, run = running
    now, session = [100], ["local"]
    host = Host(service, run["id"], clock=lambda: now[0], session=lambda: session[0])
    link, viewer = _link(host, host.clock)
    packet = viewer.request()
    if mode == "account":
        session[0] = "another"
    if mode == "generation":
        service._save(run, generation="new")
    if mode == "idle":
        now[0] += 91
        packet = viewer.request()
    if mode == "reordered":
        viewer.receive(respond(host, link, viewer.request()))
    with pytest.raises((PermissionError, ValueError)):
        respond(host, link, packet)
