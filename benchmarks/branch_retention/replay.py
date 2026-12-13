"""Run the archived synthetic code in a disposable environment with Python 3 and Node."""
from collections import Counter
import json
from pathlib import Path
import tempfile

from trial import NAMES, PHASES, grade, request

HERE = Path(__file__).resolve().parent


def score(row):
    if row["prompt"] != request(row["name"], row["phase"]):
        raise ValueError("Prompt does not match the protocol")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, data in row["files"].items():
            if Path(name).name != name or not name.endswith((".js", ".py")):
                raise ValueError(f"Unexpected path {name}")
            (root / name).write_text(data)
        actual = grade(root, row["name"])
    if actual != row["grade"]:
        raise ValueError((row["arm"], row["name"], row["phase"], actual, row["grade"]))
    return (actual["behavior"] and actual["suite"]
            and row["completion"] in ("end_turn", "merged", "exit 0"))


def main():
    rows = json.loads((HERE / "results.json").read_text())
    expected = {(name, phase) for name in NAMES for phase in PHASES}
    print("Run                         Correction    Older    Intact    Tests on older")
    for arm in dict.fromkeys(row["arm"] for row in rows):
        runs = [row for row in rows if row["arm"] == arm]
        if len(runs) != len(expected) or {(r["name"], r["phase"]) for r in runs} != expected:
            raise ValueError(f"Duplicate or missing run in {arm}")
        counts = Counter(r["phase"] for r in runs if score(r))
        coverage = sum(r["phase"] == "branch" and r["grade"]["protected"] for r in runs)
        print(f"{arm:28} {counts['correction']}/2          {counts['branch']}/2      "
              f"{counts['intact']}/2       {coverage}/2")
    print(f"Verified {len(rows)} archived outputs. Agent activity and offline traces are recorded observations.")


if __name__ == "__main__":
    main()
