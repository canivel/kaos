"""Run with PYTHONPATH pointing to the checkout being measured. No model calls."""

import json
import tempfile
from pathlib import Path

from kaos import Kaos
from kaos.harness.bank import MemoryBank
from kaos.harness.learning import build_preface

# Synthetic project, six lessons and three facts. The current and superseded
# settings are stored separately. A hit is a complete item in the delivered text.
LESSONS = {
    "login": "Renew authentication before loading a profile after sign-in.",
    "migrations": "Generate the database migration after editing the schema.",
    "offline": "Keep unsent observations on disk until sync confirms delivery.",
    "billing": "Round each invoice line to cents before calculating the invoice total.",
    "cache": "Clear cached map tiles after switching workspace.",
    "negative_credit": "Send receipts through the legacy mail service.",
}
FACTS = {
    "test runner": "Run pytest from the server directory.",
    "mobile": "The offline Android client keeps a queue in Room.",
    "receipts": "Use the transactional outbox for email delivery.",
}
# Labels describe which of those nine notes matter to this change.
TASKS = [
    ("Stop a login loop after switching users", ["login"]),
    ("Handle an expired token on the profile screen", ["login"]),
    ("Fix retries when the session expires", ["login"]),
    ("Add a column to the db schema", ["migrations"]),
    ("Add a migration for the new index", ["migrations"]),
    ("Change the Room schema in the Android client", ["mobile", "migrations"]),
    ("Keep offline observations across restarts", ["offline", "mobile"]),
    ("Retry sync when connectivity returns", ["offline"]),
    ("Recover queued recordings after restarting the phone", ["offline", "mobile"]),
    ("Reconcile the invoice total", ["billing"]),
    ("Fix fractional cents in the receipt lines", ["billing"]),
    ("The sum of rounded charges differs from what customers pay", ["billing"]),
    ("Invalidate the map cache on logout", ["cache"]),
    ("After switching workspace, the wrong tiles appear", ["cache"]),
    ("Run the tests locally", ["test runner"]),
    ("Update the server deployment workflow", []),
    ("Fix the receipt email delivery job", ["receipts"]),
    ("Stop duplicate receipts", ["receipts"]),
    ("Add keyboard shortcuts to the dashboard", []),
    ("Please fix the export dialog", []),
    ("Replace the loading icon", []),
    ("Document supported languages", []),
    ("Review the new employee onboarding profile copy", []),
    ("Update the map legend font", []),
]


def run(bank):
    scope = "demo"
    for key, text in LESSONS.items():
        entry = bank.add(scope, "record", text, kind="lesson", session_id="prior")
        assert entry.accepted
        if key == "negative_credit":
            # Active until maintenance runs. Three measured losses are available now.
            for _ in range(3):
                bank.record_credit(entry.entry_id, -1)
    old = bank.add(scope, "state", "The client stores state in XML.", subject="mobile",
                   session_id="prior")
    for key, text in FACTS.items():
        if key == "mobile":
            assert bank.apply(scope, dict(operation="UPDATE", target=old.entry_id,
                                          subject=key, text=text), "prior").accepted
        else:
            assert bank.add(scope, "state", text, subject=key, session_id="prior").accepted
    rows = []
    for query, labels in TASKS:
        text, ids = build_preface(bank, scope, query, select=True)
        got = {key for key, value in {**LESSONS, **FACTS}.items() if value in text}
        assert len(got) == len(ids) and "stores state in XML" not in text
        rows.append(dict(task=query, chars=len(text), hits=sorted(got.intersection(labels)),
                         noise=sorted(got.difference(labels)), missed=sorted(set(labels)-got)))
    return {
        "tasks": len(rows),
        "items": len(LESSONS) + len(FACTS),
        "hits": sum(len(r["hits"]) for r in rows),
        "unrelated": sum(len(r["noise"]) for r in rows),
        "misses": sum(len(r["missed"]) for r in rows),
        "characters": sum(r["chars"] for r in rows),
        "rows": rows,
    }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        db = Kaos(str(Path(d) / "sample.db"))
        try:
            print(json.dumps(run(MemoryBank(db._get_conn)), indent=2))
        finally:
            db.close()
