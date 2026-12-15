"""Local coordinator contention. No paid models, remote services or real projects."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import statistics
import tempfile
import time
from pathlib import Path

import httpx
import uvicorn

from kaos.harness.team_pool import Pool


async def main(jobs=100, runners=8):
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["KAOS_HOME"] = str(Path(tmp) / "pool")
        pool = Pool()
        pool.create("studio", jobs * 5)
        submit = pool.register("studio", "pm", "submitter")
        review = pool.register("studio", "lead", "reviewer")
        clients = [pool.register("studio", "worker" + str(i), "runner") for i in range(runners)]
        outsider = pool.register("studio", "guest", "observer")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            config = uvicorn.Config(
                pool.app(), log_level="error", access_log=False, proxy_headers=False
            )
            server = uvicorn.Server(config)
            task = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                while not server.started:
                    if task.done():
                        raise RuntimeError("Loopback server failed")
                    await asyncio.sleep(0.01)
                url = f"http://127.0.0.1:{sock.getsockname()[1]}"
                async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=15) as c:

                    async def send(token, action, **data):
                        result = await c.post(
                            "/v1/pool",
                            json=dict(action=action, **data),
                            headers={"Authorization": "Bearer " + token},
                        )
                        result.raise_for_status()
                        return result.json()

                    latencies = []
                    for i in range(jobs):
                        spec = dict(manifest=f"{i:064x}", calls=5)
                        entry = await send(submit, "submit", **spec)
                        await send(review, "approve", **entry, **spec)
                        start = time.perf_counter()
                        batch = await asyncio.gather(
                            *(send(key, "claim", **spec) for key in clients)
                        )
                        latencies.append(1000 * (time.perf_counter() - start))
                        [(winner, lease)] = [(k, v) for k, v in zip(clients, batch) if v]
                        assert entry["job"] == lease["job"]
                        await send(winner, "finish", **lease, run="demo", state="review")
                    state = await send(outsider, "status")
                    assert state["budget"]["spent"] == jobs * 5
                    assert all(x["state"] == "review" for x in state["jobs"])
                    return dict(
                        jobs=jobs,
                        contenders=runners,
                        claims=jobs * runners,
                        winners=jobs,
                        duplicate_winners=0,
                        reserved_calls=state["budget"]["spent"],
                        median_batch_ms=round(statistics.median(latencies), 2),
                        p95_batch_ms=round(sorted(latencies)[int(jobs * 0.95) - 1], 2),
                    )
            finally:
                server.should_exit = True
                await task


if __name__ == "__main__":
    print(json.dumps(asyncio.run(main())))
