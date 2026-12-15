"""Compare exact text with a qualified-call rule on generated source fragments.

This tests lexical and AST behavior only. It does not measure model learning,
compilation, functional correctness or symbol resolution in complete projects.
"""

import ast
from collections import Counter
import json

from kaos.harness import call_sites, repeated

MIGRATIONS = [
    ("usage.charge", "usage.debitOnce"),
    ("forecast.fill", "forecast.fillPast"),
    ("notes.sync", "notes.queueLocal"),
    ("world.save", "world.checkpoint"),
    ("ledger.events.add", "ledger.events.upsert"),
    ("team.cache.store", "team.cache.storeScoped"),
    ("grid.train", "grid.fitHistory"),
    ("photo.push", "photo.pushOnce"),
]


def samples(old, new, suffix):
    comment = "#" if suffix in (".rb", ".py") else "//"
    base, prop = old.rsplit(".", 1)
    positive = [
        old + "(value)",
        "result = " + old + "  (value)",
        "other(" + old + "(value))",
        "result = (" + base + ".\n " + prop + "(value))",
        "result = " + old + "(raw(value))",
    ]
    negative = [
        comment + " " + old + "(value)",
        'msg = "' + old + '(value)"',
        'print("called ' + old + '(value)")',
        "team." + old + "(value)",
        "prior" + old + "(value)",
        new + "(value)",
        old + "Later(value)",
        "reference = " + old,
    ]
    return [(p, True) for p in positive] + [(n, False) for n in negative]


def evaluate():
    scores = {"literal": Counter(), "qualified": Counter()}
    missing = []
    for suffix in sorted(call_sites.SUFFIXES | {".py"}):
        for old, new in MIGRATIONS:
            rule = repeated.replacement("app/service" + suffix, old + "(x)", new + "(x)")
            if rule is None:
                missing.append([suffix, old])
            for text, expected in samples(old, new, suffix):
                source = ast.parse(text) if suffix == ".py" else text
                hits = dict(
                    literal=old + "(" in text,
                    qualified=bool(rule and list(rule.violations(source))),
                )
                for k, v in hits.items():
                    scores[k][
                        ("detected" if v else "missed")
                        if expected
                        else ("false_alarm" if v else "clean")
                    ] += 1
    return dict(
        migrations=len(MIGRATIONS),
        suffixes=1 + len(call_sites.SUFFIXES),
        scores=scores,
        missing=missing,
    )


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2, sort_keys=True))
