"""Forward fixed-size status packets in a disposable, network-free subprocess."""

import json
from multiprocessing import get_context
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter, time

from benchmarks.factory.review_client import Device
from benchmarks.factory.runners.relay import SIZE, Viewer, provision, respond
from kaos import Kaos
from kaos.harness.companion import Host
from kaos.harness.factory import Factory

WIRE = SIZE + 28 + 24


def forward(channel):
    # This process receives no signing keys, app data or session state.
    with channel:
        while True:
            frame = channel.recv_bytes(WIRE)
            if not frame:
                return
            if len(frame) != WIRE:
                raise ValueError("Unexpected frame size.")
            channel.send_bytes(frame)


def trial(db, channel, rounds=100):
    service = Factory(db, None)
    hosts = []
    for i in range(2):
        run = dict(
            id=db.spawn("fixture"), scope=f"workspace-{i}", generation="gen",
            pid=os.getpid(), state="building" if i else "verifying",
            workers=[dict(number=1, state="running", attempts=[], task="confidential")],
            goal="confidential",
        )
        service._save(run)
        host = Host(service, run["id"])
        signer = Device()
        device = host.redeem(host.invite(), "Phone", signer.public)["device"]
        host.manage("confirm", device)
        link = provision(host, device)
        hosts.append((host, link, Viewer(link, signer, time)))

    def deliver(route, packet):
        frame = route + packet
        assert len(frame) == WIRE and b"confidential" not in frame
        channel.send_bytes(frame)
        if not channel.poll(5):
            raise TimeoutError("No delivery.")
        frame = channel.recv_bytes(WIRE)
        assert frame[:24] == route
        return frame[24:]

    times = []
    for i in range(rounds):
        host, link, viewer = hosts[i % 2]
        start = perf_counter()
        request = deliver(link.route, viewer.request())
        other, wrong_link, _ = hosts[1 - i % 2]
        try:
            respond(other, wrong_link, request)
        except ValueError:
            pass
        else:
            raise AssertionError("Unexpected cross-project delivery.")
        reply = deliver(link.route, respond(host, link, request))
        view = viewer.receive(reply)
        assert view["state"] == ("building" if i % 2 else "verifying")
        assert set(view) == {"state", "checks", "passed", "assignments", "finished"}
        times.append(1000 * (perf_counter() - start))
    for host, link, _ in hosts:
        host.manage("revoke", link.device)
        host.disconnect()
    return dict(round_trips=rounds, wrong_route_refused=rounds, bytes_per_frame=WIRE,
                median_local_ms=round(median(times), 2))


if __name__ == "__main__":
    spawn = get_context("spawn")
    client, courier = spawn.Pipe()
    process = spawn.Process(target=forward, args=(courier,))
    process.start()
    courier.close()
    try:
        with TemporaryDirectory() as folder, Kaos(str(Path(folder) / "demo.db")) as db:
            report = trial(db, client)
    finally:
        try:
            client.send_bytes(b"")
        finally:
            client.close()
            process.join(5)
            if process.is_alive():
                process.terminate()
                process.join()
    assert process.exitcode == 0
    print(json.dumps(report))
