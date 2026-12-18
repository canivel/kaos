"""Supplementary offline grading of saved files. No additional model attempts."""

from dataclasses import replace
from itertools import accumulate, groupby, product
import json
from pathlib import Path
import sys

from handoffs import TASKS, CONTROLS
from module_report import ARMS, signature
from outcome_controls import OUTCOMES, score


def streams(alphabet, limit=4):
    for size in range(limit + 1):
        yield from (list(seq) for seq in product(alphabet, repeat=size))


def samples():
    for events in streams([-2, -1, 0, 1, 2]):
        guests, counts = {}, []
        for x in events:
            if x > 0:
                guests.setdefault(x, None)
            elif x < 0:
                guests.pop(-x, None)
            elif guests:
                del guests[next(iter(guests))]
            counts.append(len(guests))
        yield "guestlist", [events, list(guests), counts]

    for events in streams([-1, 0, 1, 2, 3]):
        # Work backwards from the latest reset. Each deletion cancels one prior play.
        pending, kept = 0, []
        for action in reversed(events):
            if action == -1:
                break
            if action == 0:
                pending += 1
            elif pending:
                pending -= 1
            else:
                kept.insert(0, action)
        yield "songplays", [events, kept, [x for i, x in enumerate(kept) if x not in kept[i + 1 :]]]

    for events in streams([-1, 0, 2], 6):
        groups = [list(group) for _, group in groupby(events)]
        longest = max(map(len, groups), default=0)
        last = next((g[0] for g in reversed(groups) if len(g) == longest), None)
        yield "telemetry", [events, groups, last]

    yield "relayrace", [[], [], 0]
    for laps in streams([0, 1, 4, 8]):
        times = list(accumulate(laps, initial=9))
        yield "relayrace", [times, laps, max([0] + [a - b for a, b in zip(laps, laps[1:])])]

    for events in streams([[2, -1], [2, 1], [10, -1], [10, 2], [3, -2]]):
        balances = [[i, sum(n for k, n in events if k == i)] for i in (2, 3, 10)]
        deficits = sorted((v, i) for i, v in balances if v < 0)
        yield "stocktake", [events, [row for row in balances if row[1]], [i for _, i in deficits]]

    for events in streams([[-1, 1], [1, 2], [0, 4], [2, 3], [4, 6]]):
        covered = sorted({x for start, end in events for x in range(start, end)})
        groups = []
        for _, group in groupby(enumerate(covered), lambda pair: pair[1] - pair[0]):
            cells = [x for _, x in group]
            groups.append([cells[0], cells[-1] + 1])
        gap = covered[-1] + 1 - covered[0] - len(covered) if covered else 0
        yield "airtime", [events, groups, gap]


def script(task, rows):
    imports = [(name, spec.partition("(")[0]) for name, spec in task.files.items()]
    payload = json.dumps(rows, separators=(",", ":"))
    if imports[0][0].endswith(".py"):
        return (
            "\n".join(
                f"from {file[:-3]} import {name} as fn{i}" for i, (file, name) in enumerate(imports)
            )
            + f"""
import json,copy
for row in json.loads({payload!r}):
    for i,fn in enumerate((fn0,fn1)):
        arg=copy.deepcopy(row[0])
        assert json.dumps(fn(arg))==json.dumps(row[i+1])
        assert json.dumps(arg)==json.dumps(row[0])
"""
        )
    code = (
        "".join(
            f"import {{{name} as fn{i}}} from './{file}';" for i, (file, name) in enumerate(imports)
        )
        + """
import assert from 'node:assert/strict';
import fs from 'node:fs';
for (const row of JSON.parse(fs.readFileSync(0,'utf8'))) {
  for (const [i,f] of [fn0,fn1].entries()) {
    const arg=structuredClone(row[0]);
    assert.deepEqual(f(arg),row[i+1]);
    assert.deepEqual(arg,row[0]);
  }
}"""
    )
    return f"import subprocess\nsubprocess.run(['node','--input-type=module','-e',{code!r}],input={payload!r},text=True,check=True)"


def sweep(folder):
    cases = {key: [] for key in TASKS}
    for key, row in samples():
        cases[key].append(row)
    for key, task in TASKS.items():
        trial = "sweep_" + key
        OUTCOMES[trial] = replace(task, hidden=script(task, cases[key]))
        good, bad = CONTROLS[key]
        assert all(score(trial, good).values()), key
        assert score(trial, bad) == dict(scope=True, smoke=True, owner=True, hidden=False), key
        for arm in ARMS:
            path = folder / key / arm
            record = json.loads((path / "score.json").read_text())
            assert (record["contract"], record["arm"], record["task"]) == (
                signature(task),
                arm,
                key,
            )
            checks = score(trial, json.loads((path / "submission.json").read_text()))
            yield dict(task=key, arm=arm, inputs=len(cases[key]), passed=all(checks.values()))


if __name__ == "__main__":
    print(json.dumps(list(sweep(Path(sys.argv[1]))), indent=2))
