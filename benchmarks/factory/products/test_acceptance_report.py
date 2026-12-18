"""Check every published percentage against the private raw evidence."""

import json
from pathlib import Path


def test_acceptance_coverage_denominators():
    groups = json.loads(Path(__file__).with_name("acceptance-scores.json").read_text())
    assert set(groups) == {"modules", "transfer", "holdout"}
    assert all(len(g) == 8 for g in groups.values())
    rows = [row for group in groups.values() for row in group.values()]
    assert sum(r["review_tokens"] for r in rows) == 7217
    assert sum(r["tokens"] - r["review_tokens"] for r in rows) == 19702
    eligible = [r for r in rows if not r["caught_by_owner"]]
    assert len(eligible) == 22
    for stage, detected, clean in [
        ("raw", 10, 6),
        ("local", 10, 6),
        ("reviewed", 8, 7),
        ("reference", 11, 11),
    ]:
        hits = [r[stage] for r in eligible if r[stage]["distinguishes_fault"]]
        assert len(hits) == detected
        assert sum(h["correct"] == h["examples"] for h in hits) == clean
    for r in eligible:
        for group in ("reference", "nearby"):
            s = r[group]
            assert not (s["unresolved"] or s["unavailable"])
            assert s["correct"] == s["examples"] - s["invalid"]
    assert (
        sum(
            r["reference"]["distinguishes_fault"] or r["nearby"]["distinguishes_fault"]
            for r in eligible
        )
        == 15
    )
