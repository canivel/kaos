"""Validate a matched evolution schedule and simulate scoring without invoking workers."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import json
import time

from kaos.harness import evolution_policy, factory_modules

ARMS = ("general", "incumbent", "candidate")
KINDS = ("fix", "change", "product")
SEEDS = (1, 2, 3)


@dataclass(frozen=True)
class Family:
    workflow: str
    kind: str
    name: str
    digest: str  # Input and evaluator fingerprint, independent of display name.


@dataclass(frozen=True)
class Cell:
    family: Family
    seed: int
    arm: str


def schedule(families, exposed, *, workflows):
    """Reject unbalanced, duplicate or previously exposed families before any trial."""
    names = {f.name for f in exposed}
    digests = {f.digest for f in exposed}
    counts = Counter()
    matrix = []
    for f in families:
        if not f.name or not f.digest or f.name in names or f.digest in digests:
            raise ValueError("Missing, duplicated or exposed task family")
        names.add(f.name)
        digests.add(f.digest)
        counts[f.workflow, f.kind] += 1
        matrix.extend(Cell(f, seed, arm) for seed in SEEDS for arm in ARMS)
    expected = {(workflow, kind): 4 for workflow in workflows for kind in KINDS}
    if not expected or counts != expected:
        raise ValueError("Expected four fresh families of each kind per workflow")
    return matrix


@dataclass(frozen=True)
class Fixture:
    cell: Cell
    passed: bool
    reference_passed: bool = True
    defect_rejected: bool = True
    clean_passed: bool = True


def simulate(matrix, outcomes):
    """Exercise the real scoring code with artificial outcomes kept entirely in memory."""
    expected = set(matrix)
    if len(expected) != len(matrix) or not expected:
        raise ValueError("Invalid schedule")
    groups = defaultdict(lambda: defaultdict(dict))
    for row in outcomes:
        cell = row.cell
        if cell not in expected or type(row.passed) is not bool:
            raise ValueError("Unknown, duplicated or incomplete result")
        expected.remove(cell)
        if row.reference_passed is not True or row.defect_rejected is not True:
            raise ValueError("Invalid grader control")
        if row.clean_passed is not True:
            raise ValueError("Required clean example failed")
        groups[cell.family.workflow, cell.arm][cell.family][cell.seed] = row.passed
    if expected:
        raise ValueError("Incomplete result matrix")

    # Keep one evidence entry per family. Arrival order must not affect the badge.
    levels = {}
    now = time.time()
    for (workflow, arm), batches in groups.items():
        samples = []
        for i, family in enumerate(sorted(batches, key=lambda f: f.name)):
            by_seed = batches[family]
            complete = by_seed[SEEDS[0]]
            samples.append(
                dict(
                    at=now - len(batches) + i,
                    verdict="verified" if complete else "failed",
                    repeat=all(by_seed.values()),
                    control=complete,
                    efficient=complete,
                    feedback=None,
                )
            )
        result = evolution_policy.progress(samples[::-1])
        levels[workflow, arm] = result["level"]
    return levels


def exercise(workflows):
    families = []
    for workflow in workflows:
        for kind in KINDS:
            for i in range(4):
                name = f"fixture-{workflow}-{kind}-{i}"
                families.append(
                    Family(workflow, kind, name, hashlib.sha256(name.encode()).hexdigest())
                )
    matrix = schedule(families, [], workflows=workflows)
    # Validate permutation invariance by rotating the artificial signal, so
    # no arm can appear to benefit just because of its name or position.
    for successful_arm in ARMS:
        rows = [Fixture(cell, cell.arm == successful_arm) for cell in matrix]
        levels = simulate(matrix, reversed(rows))
        for (workflow, arm), level in levels.items():
            # Twelve distinct successes have one qualifying level-2 window.
            # A second such window would require another fresh family.
            if level != int(arm == successful_arm):
                raise ValueError(f"Unexpected simulated level for {workflow} / {arm}")
    return dict(
        kind="synthetic schedule and level checks",
        workflows=list(workflows),
        families=len(families),
        schedule_cells=len(matrix),
        rotations=len(ARMS),
        model_calls=0,
        promotions_written=0,
    )


if __name__ == "__main__":
    print(json.dumps(exercise(list(factory_modules.MODULES)), indent=2))
