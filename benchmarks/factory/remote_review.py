"""Time a real loopback listener against an isolated Factory record. No external calls."""

import asyncio
import json
import statistics
import tempfile
import time
from pathlib import Path

import httpx

from benchmarks.factory.review_client import Device
from kaos import Kaos
from kaos.harness.companion import Review
from kaos.harness.factory import Factory, KEY


async def measure(db, count=200):
    rid = db.spawn("local-measurement")
    run = dict(
        id=rid,
        scope="benchmark",
        state="review",
        generation="test",
        workers=[dict(number=i, state="finished", attempts=[{}]) for i in range(1, 5)],
        exit=0,
        usage={"calls": 4, "tokens": 5300},
        updated=1,
        gates=[dict(worker=i, passed=True) for i in range(1, 5)],
        patch="+example\n" * 8192,
        files=["example.txt"],
        tree="test",
    )
    db.set_state(rid, KEY, run)
    panel = Review(Factory(db, None))
    results = {}
    try:
        for role in ("observe", "review"):
            offer = await panel.command(rid, dict(change="invite", approved=True, role=role))
            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{offer['port']}", trust_env=False
            ) as client:

                async def post(key, **data):
                    return await client.post(
                        "/v1/build", headers={"Authorization": f"Bearer {key}"}, json=data
                    )

                signer = Device()
                peer = (
                    (await post(offer["invite"], action="pair", name="test", public=signer.public))
                    .raise_for_status()
                    .json()
                )
                device = peer["device"]
                assert (await signer.send(client, dict(device=device))).json()["state"] == "pending"
                await panel.command(rid, dict(change="confirm", approved=True, device=device))
                timings = []
                for i in range(count + 10):
                    start = time.perf_counter()
                    response = await signer.send(client, dict(device=device))
                    elapsed = (time.perf_counter() - start) * 1000
                    body = response.raise_for_status().json()
                    assert body["verified"] and ("patch" in body) == (role == "review")
                    if i >= 10:
                        timings.append(elapsed)
                await panel.command(rid, dict(change="revoke", approved=True, device=device))
                assert (await signer.send(client, dict(device=device))).status_code == 403
                results[role] = dict(
                    samples=count,
                    bytes=len(response.content),
                    median_ms=round(statistics.median(timings), 3),
                    p95_ms=round(statistics.quantiles(timings, n=100)[94], 3),
                )
        return results
    finally:
        await panel.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        store = Kaos(str(Path(folder) / "bench.db"))
        try:
            print(json.dumps(asyncio.run(measure(store)), indent=2))
        finally:
            store.close()
