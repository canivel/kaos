"""Mechanical gates G0-G3 for the team-memory probe.

Every threshold comes from the frozen ISA.lock.json. The comparison that
matters is TEAM against PERSONAL: does a teammate's memory add to what the
member already had? B0 is there for sanity only.

Verdict (kaos.eval.harness.compute_verdict):
  VOID    if G0 fails           — the run is uninterpretable
  REJECT  if any of G1-G3 fail  — no retune-and-rerun
  ACCEPT  iff G1, G2 and G3 all pass
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from kaos.eval.harness import GateOutcome, load_lock
from kaos.eval.harness.types import ArmResults

from terminal_bench.gates import paired_bootstrap, task_rates

LOCK_PATH = Path(__file__).parent / "ISA.lock.json"

# Pre-registered lock hashes — the harness refuses to run on any other.
KNOWN_LOCK_SHA256 = {
    "7c574bfe97751e9aa63154c44e649be0c971ddea0e15d17d1dcf737f0b6c37d6": "v1-pre-registration",
}


def load() -> dict:
    return load_lock(LOCK_PATH, KNOWN_LOCK_SHA256)


def load_lock_sha() -> str:
    return hashlib.sha256(LOCK_PATH.read_bytes()).hexdigest()


def compute(arms: dict[str, ArmResults], manifest: dict | None = None) -> list[GateOutcome]:
    """``manifest`` is what ``probe build`` wrote: the two library hashes and
    whether member A's lessons arrived intact."""
    lock = load()
    c, proto = lock["constants"], lock["protocol"]
    manifest = manifest or {}
    b0, per, team = arms.get("B0"), arms.get("PERSONAL"), arms.get("TEAM")
    if b0 is None or per is None or team is None:
        return [GateOutcome("G0", "sanity", False, False,
                            "arms B0, PERSONAL and TEAM are all required")]
    rb, rp, rt = task_rates(b0), task_rates(per), task_rates(team)
    min_s, min_t = proto["min_valid_samples_per_task"], proto["min_tasks"]
    out: list[GateOutcome] = []

    # ── G0 sanity ────────────────────────────────────────────────
    problems = []
    if not (set(rb) == set(rp) == set(rt)):
        problems.append("the arms do not cover the same task set")
    tasks = sorted(set(rb) & set(rp) & set(rt))
    if len(tasks) < min_t:
        problems.append(f"{len(tasks)} tasks < {min_t}")
    thin = [t for t in tasks if min(rb[t][1], rp[t][1], rt[t][1]) < min_s]
    if thin:
        problems.append(f"{len(thin)} tasks have fewer than {min_s} valid samples in an arm")
    b0_rate = sum(rb[t][0] for t in tasks) / len(tasks) if tasks else 0.0
    if b0_rate < c["b0_sanity_floor"]:
        problems.append(f"B0 pass rate {b0_rate:.3f} < {c['b0_sanity_floor']} (dead baseline)")
    if any(q.extras.get("arm") not in (None, "off") for q in b0.per_query):
        problems.append("a B0 trial did not run with memory off")
    want = {"PERSONAL": manifest.get("personal_sha256"), "TEAM": manifest.get("team_sha256")}
    for name, arm in (("PERSONAL", per), ("TEAM", team)):
        shas = {q.extras.get("library_sha256") for q in arm.per_query}
        if shas != {want[name]} or not want[name]:
            problems.append(f"{name} trials do not all carry the registered library hash")
    if want["PERSONAL"] and want["PERSONAL"] == want["TEAM"]:
        problems.append("the team library is the same as the personal one")
    if not manifest.get("transport_lossless"):
        problems.append("member A's lessons did not all arrive in B's bank")
    out.append(GateOutcome("G0", "sanity", not problems, False,
                           "; ".join(problems) or
                           f"{len(tasks)} tasks, B0 pass rate {b0_rate:.3f}, two library "
                           f"hashes, transport lossless"))

    # ── G1 the team's lessons help ───────────────────────────────
    tr = {t: rt[t][0] for t in tasks}
    pr = {t: rp[t][0] for t in tasks}
    mean, lo, hi = paired_bootstrap(tr, pr, n=c["bootstrap_n"], seed=c["bootstrap_seed"])
    g1 = mean >= c["g1_delta_floor"] and lo > 0
    out.append(GateOutcome("G1", "the team's lessons help", g1, True,
                           f"TEAM - PERSONAL = {mean:+.4f} (95% CI {lo:+.4f}..{hi:+.4f}); "
                           f"need >= {c['g1_delta_floor']} and CI lower bound > 0"))

    # ── G2 no leakage ────────────────────────────────────────────
    leaked = sorted({q.qclass for a in (per, team) for q in a.per_query
                     if q.extras.get("task_in_library")})
    out.append(GateOutcome("G2", "no leakage", not leaked, True,
                           "no library cites a held-out task" if not leaked else
                           f"a library cites {len(leaked)} held-out task(s): {leaked[:5]}"))

    # ── G3 no regression ─────────────────────────────────────────
    solved = [t for t in tasks if pr[t] > 0.5]
    kept = [t for t in solved if tr[t] > 0.5]
    retention = len(kept) / len(solved) if solved else 1.0
    out.append(GateOutcome("G3", "no regression", retention >= c["g3_retention_floor"], True,
                           f"TEAM keeps {len(kept)}/{len(solved)} tasks PERSONAL solves "
                           f"({retention:.3f}; need >= {c['g3_retention_floor']})"))
    return out
