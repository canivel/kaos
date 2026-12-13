"""Run the archived synthetic code in a disposable environment with Python 3 and Node."""
from collections import Counter
import json
from pathlib import Path
import tempfile

from trial import NAMES, PHASES, grade, request, use_extended, use_followup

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


def verify(filename, projects, arms):
    rows = json.loads((HERE / filename).read_text())
    if set(arms) != {row["arm"] for row in rows}:
        raise ValueError(f"Unexpected or missing harness in {filename}")
    expected = {(name, phase) for name in projects for phase in PHASES}
    print("Run                         Correction    Older    Intact    Tests on older")
    for arm in arms:
        runs = [row for row in rows if row["arm"] == arm]
        if len(runs) != len(expected) or {(r["name"], r["phase"]) for r in runs} != expected:
            raise ValueError(f"Duplicate or missing run in {arm}")
        counts = Counter(r["phase"] for r in runs if score(r))
        coverage = sum(r["phase"] == "branch" and r["grade"]["protected"] for r in runs)
        n = len(projects)
        print(f"{arm:28} {counts['correction']}/{n}          {counts['branch']}/{n}      "
              f"{counts['intact']}/{n}       {coverage}/{n}")
    print(f"Verified {len(rows)} archived outputs in {filename}.")


def main():
    from protocol import NAMES as followup
    original = set(NAMES) - set(followup)
    use_followup()
    verify("followup.json", followup, ["KAOS 3.4.1", "KAOS Sonnet", "Claude Code"])
    verify("gpt.json", followup, ["Kaos GPT", "Codex CLI"])
    verify("results.json", original, ["KAOS baseline", "KAOS GPT to Sonnet", "KAOS Sonnet",
                                      "Claude Code", "KAOS Qwen", "OpenHands SDK", "OpenCode"])
    from extended import NAMES as extended
    use_extended()
    verify("extended.json", extended, ["kaos-gpt", "codex", "kaos-sonnet", "claude",
                                       "kaos-qwen", "openhands", "opencode"])
    print("Agent activity and offline traces are recorded observations.")


if __name__ == "__main__":
    main()
