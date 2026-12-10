"""Mechanical gates G0-G3 for the Terminal-Bench harness-learning probe.

Every threshold comes from the frozen ISA.lock.json. The gates see only
per-trial labels (task, passed, and the provenance recorded with the trial);
they know nothing about how the trials were run.

Verdict (kaos.eval.harness.compute_verdict):
  VOID    if G0 fails           — the run is uninterpretable
  REJECT  if any of G1-G3 fail  — no retune-and-rerun
  ACCEPT  iff G1, G2 and G3 all pass
"""

from __future__ import annotations

import random
from collections import defaultdict
from pathlib import Path

from kaos.eval.harness import GateOutcome, load_lock
from kaos.eval.harness.types import ArmResults

LOCK_PATH = Path(__file__).parent / "ISA.lock.json"

# Pre-registered lock hashes — the harness refuses to run on any other.
KNOWN_LOCK_SHA256 = {
    "98cf116f376977702a64b2d1d77b89173b8535287b357892400496f455f03368": "v1-pre-registration",
}


# Locks withdrawn before their binding run. A retired lock is kept (it stays
# tamper-evident and its falsification self-test still runs) but `learn` and
# `run` refuse it. A new idea is a new lock and a new hash; this one is never
# edited.
RETIRED = {
    "98cf116f376977702a64b2d1d77b89173b8535287b357892400496f455f03368": (
        "retired unrun on 2026-12-10. Running the code showed the design would not "
        "measure its claim: (1) the lock caps the rendered library at 6,000 characters, "
        "so a library learned on 89 development tasks reaches FULL as its newest ~49 of "
        "~267 lessons (17 tasks), cut mid-line, while all are recorded as applied; "
        "(2) the learn pass writes lessons before a trial is graded, so lessons from "
        "failed trials enter as-is; (3) the benchmark agent changed after registration "
        "(completion check, reviewer, time handling) and none of it was measured. No "
        "binding trial was executed and no result exists. Twelve held-out tasks were "
        "started once with Haiku on 2026-12-08 (ten were scored) to find harness faults; "
        "a new lock must name them as seen (dev/split.json)."),
}


def retired() -> str | None:
    """Why this lock may not be run any more, or None."""
    return RETIRED.get(load_lock_sha())


def load() -> dict:
    return load_lock(LOCK_PATH, KNOWN_LOCK_SHA256)


def load_lock_sha() -> str:
    import hashlib
    return hashlib.sha256(LOCK_PATH.read_bytes()).hexdigest()


def task_rates(arm: ArmResults) -> dict[str, tuple[float, int]]:
    """task -> (pass rate over its valid samples, number of valid samples)."""
    by: dict[str, list[int]] = defaultdict(list)
    for q in arm.per_query:
        if q.extras.get("valid", True):
            by[q.qclass].append(int(q.correct))
    return {t: (sum(v) / len(v), len(v)) for t, v in by.items() if v}


def paired_bootstrap(full: dict[str, float], b0: dict[str, float], *, n: int,
                     seed: int) -> tuple[float, float, float]:
    """Mean per-task difference FULL - B0 with a 95% CI, resampling tasks."""
    tasks = sorted(set(full) & set(b0))
    if not tasks:
        return 0.0, 0.0, 0.0
    diffs = [full[t] - b0[t] for t in tasks]
    mean = sum(diffs) / len(diffs)
    rng = random.Random(seed)
    boots = sorted(sum(rng.choice(diffs) for _ in diffs) / len(diffs) for _ in range(n))
    return mean, boots[int(0.025 * n)], boots[min(int(0.975 * n), n - 1)]


def compute(arms: dict[str, ArmResults]) -> list[GateOutcome]:
    lock = load()
    c, proto = lock["constants"], lock["protocol"]
    b0, full = arms.get("B0"), arms.get("FULL")
    if b0 is None or full is None:
        return [GateOutcome("G0", "sanity", False, False, "arms B0 and FULL are both required")]
    rb, rf = task_rates(b0), task_rates(full)
    min_s, min_t = proto["min_valid_samples_per_task"], proto["min_tasks"]
    out: list[GateOutcome] = []

    # ── G0 sanity ────────────────────────────────────────────────
    problems = []
    if set(rb) != set(rf):
        problems.append(f"task sets differ ({len(set(rb) ^ set(rf))} tasks in one arm only)")
    tasks = sorted(set(rb) & set(rf))
    if len(tasks) < min_t:
        problems.append(f"{len(tasks)} tasks < {min_t}")
    thin = [t for t in tasks if rb[t][1] < min_s or rf[t][1] < min_s]
    if thin:
        problems.append(f"{len(thin)} tasks have fewer than {min_s} valid samples in an arm")
    b0_rate = sum(rb[t][0] for t in tasks) / len(tasks) if tasks else 0.0
    if b0_rate < c["b0_sanity_floor"]:
        problems.append(f"B0 pass rate {b0_rate:.3f} < {c['b0_sanity_floor']} (dead baseline)")
    shas = {q.extras.get("library_sha256") for q in full.per_query}
    if len(shas) != 1 or None in shas or "" in shas:
        problems.append(f"FULL trials carry {len(shas)} library hashes (need exactly one)")
    if any(q.extras.get("arm") not in (None, "off") for q in b0.per_query):
        problems.append("a B0 trial did not run with memory off")
    out.append(GateOutcome("G0", "sanity", not problems, False,
                           "; ".join(problems) or
                           f"{len(tasks)} tasks, B0 pass rate {b0_rate:.3f}, one library hash"))

    # ── G1 learning helps ────────────────────────────────────────
    fr = {t: rf[t][0] for t in tasks}
    br = {t: rb[t][0] for t in tasks}
    mean, lo, hi = paired_bootstrap(fr, br, n=c["bootstrap_n"], seed=c["bootstrap_seed"])
    g1 = mean >= c["g1_delta_floor"] and lo > 0
    out.append(GateOutcome("G1", "learning helps", g1, True,
                           f"FULL - B0 = {mean:+.4f} (95% CI {lo:+.4f}..{hi:+.4f}); "
                           f"need >= {c['g1_delta_floor']} and CI lower bound > 0"))

    # ── G2 no leakage ────────────────────────────────────────────
    leaked = sorted({q.qclass for q in full.per_query if q.extras.get("task_in_library")})
    out.append(GateOutcome("G2", "no leakage", not leaked, True,
                           "library cites no held-out task" if not leaked else
                           f"library cites {len(leaked)} held-out task(s): {leaked[:5]}"))

    # ── G3 no regression ─────────────────────────────────────────
    solved = [t for t in tasks if br[t] > 0.5]
    kept = [t for t in solved if fr[t] > 0.5]
    retention = len(kept) / len(solved) if solved else 1.0
    out.append(GateOutcome("G3", "no regression", retention >= c["g3_retention_floor"], True,
                           f"FULL keeps {len(kept)}/{len(solved)} tasks B0 solves "
                           f"({retention:.3f}; need >= {c['g3_retention_floor']})"))
    return out
