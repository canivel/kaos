"""Race independent host processes against a single approved pool. No model calls."""

import argparse
from collections import Counter
import concurrent.futures
import json
import multiprocessing
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from kaos.harness.runner_store import Coordinator

PINS = dict(plan="a" * 64, base="b" * 64, checks="c" * 64)


def serve(path, index, start):
    host = Coordinator(path)
    worker = host.bind("pilot", "sample", f"process-{index}")
    start.wait(timeout=30)
    receipts = []
    while True:
        claim = worker.claim(**PINS)
        if not claim:
            return receipts
        lease = claim["id"], claim["token"]
        worker.start(*lease, **PINS)
        worker.authorize_call(*lease)
        worker.finish(*lease, calls=1, evidence="e" * 64, passed=True)
        receipts.append(claim["id"])


def race(jobs, workers):
    if not 1 <= jobs <= 500 or not 1 <= workers <= 16:
        raise ValueError("Use 1 to 500 jobs and 1 to 16 processes.")
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "host.db"
        host = Coordinator(path)
        host.provision("pilot", "sample", "admin", jobs, PINS["checks"])
        owner, author, reviewer = (
            host.bind("pilot", "sample", user) for user in ("admin", "submit", "review")
        )
        for user in ("submit", "review"):
            owner.grant(user, [user])
        for n in range(workers):
            owner.grant(f"process-{n}", ["run"])
        expected = set()
        for n in range(jobs):
            job = author.submit(str(n), limit=1, **PINS)
            reviewer.approve(job["id"], **PINS)
            expected.add(job["id"])
        start = time.monotonic()
        ctx = multiprocessing.get_context("spawn")
        with (
            ctx.Manager() as manager,
            concurrent.futures.ProcessPoolExecutor(workers, mp_context=ctx) as pool,
        ):
            barrier = manager.Barrier(workers)
            futures = [pool.submit(serve, path, n, barrier) for n in range(workers)]
            results = [f.result(timeout=180) for f in futures]
        elapsed = time.monotonic() - start
        done = Counter(k for keys in results for k in keys)
        state = owner.status()
        audit = owner.audit()
        starts = Counter(e["job"] for e in audit if e["action"] == "started")
        assert set(done) == expected and done == starts and max(done.values()) == 1
        assert state["spent"] == jobs and state["available"] == state["reserved"] == 0
        assert all(j["state"] == "finished" and j["passed"] for j in state["jobs"])
        assert [e["sequence"] for e in audit] == list(range(1, len(audit) + 1))
        return dict(
            processes=workers,
            jobs=jobs,
            delivered=len(done),
            duplicates=sum(done.values()) - len(done),
            events=len(audit),
            per_process=list(map(len, results)),
            elapsed_seconds=round(elapsed, 3),
            model_requests=0,
            simulated_inference_slots=state["spent"],
        )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Keep assertions enabled.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--jobs", type=int, default=40)
    parser.add_argument("--workers", type=int, default=4)
    print(json.dumps(race(**vars(parser.parse_args()))))
