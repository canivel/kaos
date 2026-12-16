"""Replay approved revisions in disposable project copies. No network or model."""

import hashlib
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace

from kaos import Kaos
from kaos.harness import checks
from kaos.harness.bank import MemoryBank
from kaos.harness.runner_store import Coordinator
from kaos.harness.runner_sync import export_selection, for_review
from kaos.harness.workspace import Workspace


def replay(root):
    store = Coordinator(root / "coordinator.db")
    pins = {}
    with Kaos(str(root / "source.db")) as db:
        bank = MemoryBank(db._get_conn)
        keys = [
            bank.add(
                "origin", "record", checks.canonical(checks.Rule(".", "call", f"old_{i}")),
                kind="check", subject="private origin note",
            ).entry_id
            for i in range(32)
        ]
        for n in (0, 8, 16, 24, 32):
            pin, rows = export_selection(bank, "origin", keys[:n])
            assert "private origin note" not in str(rows)
            pins[n] = pin, json.dumps(rows).encode()
    store.provision("orchard", "inventory", "owner", 80, pins[0][0])
    owner, author, reviewer = [
        store.bind("orchard", "inventory", name) for name in ("owner", "author", "reviewer")
    ]
    owner.grant("author", ["submit"])
    owner.grant("reviewer", ["review"])
    copies = ["east", "west", "south", "north"]
    for name in copies:
        owner.grant(name, ["run"])
        (root / name).mkdir()
        (root / name / "example.py").write_text("".join(f"old_{i}()\n" for i in range(32)))
    timings, transfers, counts = [], [], {}
    for parent, count in enumerate([8, 16, 24, 32, 8, 0, 32], start=1):
        pin, payload = pins[count]
        request = dict(
            revision=parent, checks=pin, evidence=hashlib.sha256(payload).hexdigest()
        )
        proposal = author.propose(**request, rollback={5: 2, 6: 1, 7: 5}.get(parent))
        reviewer.decide(proposal["id"], **request, accept=True)
        for i, name in enumerate(copies):
            if parent not in (1, 7) and parent % (i + 1):
                continue
            worker = Coordinator(root / "coordinator.db").bind("orchard", "inventory", name)

            def fetch(org, project, revision, digest):
                assert (org, project, revision, digest) == ("orchard", "inventory", parent+1, pin)
                transfers.append(len(payload))
                return json.loads(payload)

            with Kaos(str(root / (name + ".db"))) as db, Workspace(root / name) as ws:
                bank = MemoryBank(db._get_conn)
                callback = for_review(worker, ws.scope, enabled=True, fetch=fetch)
                start = perf_counter()
                result = callback(bank, ws.scope)
                timings.append(1000 * (perf_counter() - start))
                assert result["revision"] == parent + 1
                size = len(transfers)
                assert callback(bank, ws.scope)["added"] == 0 and size == len(transfers)
                session = SimpleNamespace(workspace=ws, bank=bank, scope=ws.scope)
                report = checks.scan(session, ["example.py"])
                assert sorted(r["line"] for r in report["hits"]) == list(range(1, count + 1))
                assert len(list(checks.entries(bank, ws.scope, None))) <= 32
                counts[name] = len(report["hits"])
    assert set(counts.values()) == {32} and owner.status()["spent"] == 0
    return dict(
        copies=len(copies), revisions=7, reconnects=len(timings), transfers=len(transfers),
        bytes=sum(transfers), cached_repeats=len(timings), final_hits=counts,
        median_local_refresh_ms=round(median(timings), 2), model_calls=0,
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(replay(Path(tmp))))
