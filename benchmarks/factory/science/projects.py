"""Independent synthetic forecast projects. These checks use no coding agent."""

import json
import random
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from kaos import Kaos
from kaos.harness import forecast, workflows


def exercise(root, pattern, seed):
    root.mkdir()
    rng = random.Random(seed)
    start = datetime(2022 + seed % 4, 2, 1)
    first_test = 168 * 24
    values = []
    for i in range(first_test + 28 * 24):
        hour = i % 24
        peak = 17 <= hour <= 21
        kw = round((2 + 0.2 * peak + rng.uniform(-1, 1)) * seed, 4)
        if pattern == "weekly":
            kw = hour + (i // 24) % 7
        if pattern == "sparse" and i >= first_test and peak:
            kw = None
        if pattern == "evening" and peak and i >= first_test - 168:
            kw = seed * 3
        if pattern == "gaps" and rng.random() < 0.035:
            kw = None
        values.append(kw)
    path = root / "demand.csv"
    path.write_text(
        "hour,kw\n"
        + "".join(
            f"{start + i * forecast.HOUR:{forecast.FORMAT}},{'' if v is None else v}\n"
            for i, v in enumerate(values)
        ),
        encoding="utf8",
    )
    goal = "Forecast electricity demand tomorrow."
    assert workflows.recommend(goal, root)["workflow"] == "demand"
    assert workflows.recommend(goal + " Include a dashboard.", root)["workflow"] == "general"
    assert workflows.recommend(goal, root, "general")["workflow"] == "general"
    plan, data = workflows.prepare("project", root)
    assert plan["split"] == first_test
    db = Kaos(str(root / "result.db"))
    try:
        run = workflows.ForecastRun(db, "project", root, plan["lock"])
        while run.record["state"] == "running":
            run.advance(len(run.record["steps"]))
        r = run.record
        # Replacing every holdout value must leave model selection unchanged.
        first, x, t, s, h = data
        changed = forecast.pipeline((first, x[:s] + [0] * (len(x) - s), t, s, h))
        assert [next(changed) for _ in range(5)] == r["steps"][:5]
        if pattern in ("weekly", "sparse", "evening"):
            assert r["state"] == "blocked" and "artifact" not in r
            assert {"weekly": "Average error", "sparse": "80%", "evening": "Evening error"}[
                pattern
            ] in r["error"], r["error"]
            try:
                workflows.predict(db, r["id"], 1, [1] * 168)
            except ValueError:
                pass
            else:
                raise AssertionError("Blocked model was served")
        else:
            assert r["state"] == "review", r.get("error")
            assert r["steps"][-1]["facts"]["Rollback replay"] == "Baseline restored"
            pairs = []
            for j in range(s, len(x), 24):
                outputs = workflows.predict(
                    db, r["id"], (start + j * forecast.HOUR).weekday(), x[j - 168 : j]
                )
                assert len(outputs) == 24
                for k, y in enumerate(outputs, j):
                    if x[k] is not None and x[k - 168] is not None:
                        pairs.append((k % 24, abs(x[k] - x[k - 168]), abs(y - x[k])))
            assert sum(a - b for _, a, b in pairs) > 0
            assert sum(a - b for h, a, b in pairs if 17 <= h <= 21) >= 0
            assert len(pairs) == r["steps"][5]["facts"]["Paired test hours"]
        return dict(
            seed=seed,
            pattern=pattern,
            state=r["state"],
            reason=r.get("error"),
            sha256=plan["sha256"],
        )
    finally:
        db.close()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        rows = [
            exercise(Path(tmp) / f"{p}-{s}", p, s)
            for p in ["variable", "gaps", "weekly", "sparse", "evening"]
            for s in [3, 7, 11, 17, 23, 37]
        ]
    print(json.dumps(rows, indent=2))
