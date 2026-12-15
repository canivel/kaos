"""Time conflict checks for a batch of local active and proposed rules.

The baseline does one bank read per rule, as in the original preview. The
candidate builds an index once per review. No model, network or user data.
"""

import json
import statistics
import tempfile
from pathlib import Path
from time import perf_counter

from kaos import Kaos
from kaos.harness import checks
from kaos.harness.bank import MemoryBank


def measure(size, samples=5):
    with tempfile.TemporaryDirectory() as tmp:
        db = Kaos(str(Path(tmp) / "test.db"))
        bank = MemoryBank(db._get_conn)
        try:
            for i in range(size):
                rule = checks.Literal("literal", "api", ".ts", f"client.old{i}(", f"client.new{i}(")
                assert bank.add(
                    "fixture", "record", checks.canonical(rule), kind="check", subject="api"
                ).accepted
            active = list(checks.entries(bank, "fixture"))
            assert len(active) == size
            requests = [(r, e["entry_id"]) for r, e in active] + [
                (checks.Literal("literal", "api/clients", ".ts", r.target, "other("), None)
                for r, _ in active[::4]
            ]

            def previous():
                return [checks.conflicts(bank, "fixture", rule, eid) for rule, eid in requests]

            def current():
                index = checks.ConflictIndex(checks.entries(bank, "fixture"))
                return [index.find(rule, eid) for rule, eid in requests]

            elapsed = {"previous": [], "current": []}
            methods = dict(previous=previous, current=current)
            for i in range(samples):
                outputs = {}
                for k in list(methods) if i % 2 == 0 else reversed(methods):
                    start = perf_counter()
                    outputs[k] = methods[k]()
                    elapsed[k].append(round(1000 * (perf_counter() - start), 3))
                assert outputs["current"] == outputs["previous"]
                assert sum(map(len, outputs["current"])) == len(active[::4])
            return dict(
                active=size,
                queries=len(requests),
                conflicts=len(active[::4]),
                samples_ms=elapsed,
                median_ms={k: statistics.median(v) for k, v in elapsed.items()},
            )
        finally:
            db.close()


if __name__ == "__main__":
    print(json.dumps([measure(n) for n in [32, 128, 256]], indent=2))
