"""Repeat the entire task set after tuning, with equal iteration limits for the two SDKs."""
import os
import sys

from run import HERE, RUN, TASKS, run, serve


def main():
    if "RUN" not in os.environ:
        raise ValueError("Set RUN to a separate, empty directory")
    if "--collect" in sys.argv:
        import json
        from archive import check
        rows = [json.loads((RUN / task / arm / "record.json").read_text())
                for task, arm, _ in schedule()]
        for r in rows:
            check(r)
        (HERE / "followup.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n")
        return
    gateway = serve()
    for name, arm, order in schedule():
        run(gateway, arm, name, order)


def schedule():
    for i, name in enumerate(TASKS):
        arms = ("kaos", "openhands") if i % 2 == 0 else ("openhands", "kaos")
        for order, arm in enumerate(arms, start=1):
            yield name, arm, order


if __name__ == "__main__":
    main()
