"""Editable planning suggestions. Execution and approval stay in Factory."""

import hashlib
import json
from pathlib import Path


def stage(label, after, task, deliverable, criteria):
    return dict(label=label, after=after, task=task, deliverable=deliverable, criteria=criteria)


def module(name, terms, *steps, revision=1):
    return dict(name=name, terms=terms, assignments=list(steps), revision=revision)


# Use the same plain fields for the bundled examples and local patterns. A
# label describes a responsibility. It never selects a procedure or tool.
MODULES = {
    "science": module(
        "Data Science",
        [
            "data science",
            "machine learning",
            "train a classifier",
            "train a model",
            "predict churn",
        ],
        stage(
            "Data preparation",
            [],
            "Define the objective, allowed data and split. Inspect training data for gaps and leakage.",
            "Input contract and reproducible splits",
            "Check missing data and records unavailable at decision time.",
        ),
        stage(
            "Model development",
            [1],
            "Fit a baseline and candidate using the training split.",
            "Reproducible models and training settings",
            "Repeat training and compare against the baseline.",
        ),
        stage(
            "Evaluation",
            [1],
            "Define the metric, rejection criteria and held-out evaluation.",
            "Independent evaluation protocol",
            "Check important slices as well as the aggregate.",
        ),
        stage(
            "Delivery",
            [2, 3],
            "Report the result and integrate the accepted model where requested.",
            "Decision, limitations and reproducible run",
            "Compare training and inference transforms. Exercise fallback if applicable.",
        ),
    ),
    "saas": module(
        "SaaS",
        ["saas", "multi-tenant", "multitenant", "subscription dashboard", "usage billing"],
        stage(
            "Data boundaries",
            [],
            "Identify who owns each resource and how existing data must be preserved.",
            "Data access and recovery plan",
            "Check isolation between accounts and recovery after a restart.",
        ),
        stage(
            "Service behavior",
            [1],
            "Implement the requested operations using the project’s interfaces.",
            "Service operations and error handling",
            "Retry an interrupted operation and check that a distinct request still succeeds.",
        ),
        stage(
            "Customer experience",
            [1, 2],
            "Connect the main user journey to the service. Include relevant empty and failure states.",
            "Working user journey and rollout instructions",
            "Complete the journey, reload and verify the result independently.",
        ),
    ),
    "mobile": module(
        "Mobile",
        [
            "mobile app",
            "mobile application",
            "ios",
            "android",
            "iphone",
            "swiftui",
            "flutter",
            "react native",
        ],
        stage(
            "Interaction design",
            [],
            "Define the primary flow, recovery states and accessibility needs for the requested platforms.",
            "Screen states and navigation contract",
            "Check text scaling, labels and back navigation.",
        ),
        stage(
            "Application state",
            [1],
            "Handle app lifecycle and persistence according to the requirements.",
            "State transitions and storage behavior",
            "Interrupt the flow and resume. Check offline retries if supported.",
        ),
        stage(
            "Device experience",
            [1, 2],
            "Implement the flow in the chosen stack. Document installation and recovery.",
            "Runnable app and device test steps",
            "Test clean launch and upgrade. Distinguish simulator results from physical device results.",
        ),
    ),
    "game": module(
        "Game development",
        ["game", "gameplay", "three.js", "threejs", "godot", "unity game"],
        stage(
            "Game mechanics",
            [],
            "Define controls, objectives, progression and a repeatable play sequence.",
            "Playable rules and input sequence",
            "Replay the sequence and compare state transitions.",
        ),
        stage(
            "World and interaction",
            [1],
            "Connect the mechanics to the world using the chosen engine.",
            "Interactive scene and state transitions",
            "Check collision boundaries, reachable goals and restart behavior.",
        ),
        stage(
            "Player experience",
            [1, 2],
            "Integrate presentation, controls and feedback. Document how to play.",
            "Playable build and performance notes",
            "Try the controls, repeat an objective and measure frame times on the target device.",
        ),
    ),
    "research": module(
        "AI research",
        [
            "ai research",
            "research hypothesis",
            "ablation",
            "reproduce a paper",
            "replicate a study",
        ],
        stage(
            "Research design",
            [],
            "Document the claim, sources, decision rule, compute limit and controls.",
            "Reproduction protocol",
            "Identify confounders and specify what would refute the claim.",
        ),
        stage(
            "Reproduction",
            [1],
            "Reproduce the baseline under the agreed conditions.",
            "Baseline and run records",
            "Repeat a reference run and record deviations.",
        ),
        stage(
            "Experiment",
            [1],
            "Test the proposed change and isolate contributing factors.",
            "Comparable runs and ablations",
            "Compare like-for-like settings, seeds and data.",
        ),
        stage(
            "Review",
            [2, 3],
            "Recompute the findings and report uncertainty, limitations and null results.",
            "Auditable report",
            "Trace each conclusion back to recorded observations.",
        ),
    ),
}


def digest(item):
    payload = {k: item[k] for k in ("name", "terms", "assignments", "revision") if k in item}
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def describe(key, item=None):
    item = item or MODULES[key]
    return dict(
        version=f"{key}/{item['revision']}" if key in MODULES else "Local",
        digest=digest(item),
        stages=[
            dict(
                title=s.get("label") or f"Step {i}",
                after=s["after"],
                output=s.get("deliverable", ""),
                proof=s.get("criteria", ""),
            )
            for i, s in enumerate(item["assignments"], 1)
        ],
    )


def brief(job):
    """Text hints never substitute for an independently configured test."""
    return "".join(
        f"\n{title}: {job[key]}"
        for key, title in (("deliverable", "Expected result"), ("criteria", "Review criteria"))
        if job.get(key)
    )


def auto_team(jobs, verify, acceptance):
    """Only specialize a concrete plan with distinct outputs and separate tests."""
    from kaos.harness.agent_pool import compile_team

    if verify and acceptance and verify.strip() != acceptance.strip():
        try:
            return compile_team(jobs)
        except ValueError:
            pass  # Multi-file and unsupported output types use ordinary workers.
    return jobs


def folder_id(cwd):
    return hashlib.sha256(str(Path(cwd).resolve()).encode()).hexdigest()


def current(db, key):
    from kaos.harness.factory_patterns import preview

    try:
        return preview(db, key)["module"]["digest"]
    except ValueError:
        return None


def pin(db, cwd, key, digest, *, approved=False):
    """Store only the local pattern identity and the exact version reviewed."""
    if (
        approved is not True
        or not isinstance(cwd, str)
        or not cwd.strip()
        or not Path(cwd).is_dir()
    ):
        raise ValueError("Choose a project and approve its workflow first.")
    if key == "auto":
        value = {}
    elif isinstance(key, str) and isinstance(digest, str) and digest == current(db, key):
        value = {"id": key, "digest": digest}
    else:
        raise ValueError("Reopen the pattern and review its current version.")
    with db.conn as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS factory_module_pins (folder TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        if value:
            conn.execute(
                "INSERT OR REPLACE INTO factory_module_pins VALUES (?,?)",
                (folder_id(cwd), json.dumps(value)),
            )
        else:
            conn.execute("DELETE FROM factory_module_pins WHERE folder=?", (folder_id(cwd),))
    return value


def preference(db, cwd):
    if (
        not cwd
        or not Path(cwd).is_dir()
        or not db.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='factory_module_pins'"
        ).fetchone()
    ):
        return {}
    row = db.conn.execute(
        "SELECT value FROM factory_module_pins WHERE folder=?", (folder_id(cwd),)
    ).fetchone()
    if not row:
        return {}
    value = json.loads(row[0])
    return dict(id=value["id"], valid=value["digest"] == current(db, value["id"]))


def receipt(workers):
    return [
        dict(
            title=w.get("label") or w.get("title") or f"Step {i}",
            proof=w.get("criteria", ""),
            output=w.get("deliverable", ""),
            delivered=bool(w.get("artifacts", {}).get("digest")),
        )
        for i, w in enumerate(workers, 1)
        if w.get("criteria") or w.get("deliverable")
    ]
