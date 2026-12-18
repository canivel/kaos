"""Freeze supplementary tests for new projects before the first run."""

import json
from pathlib import Path
import sys

import independent_inputs as checks
from unseen_products import TASKS, CONTROLS


def inputs(name, rng):
    pick, integer = rng.choice, rng.randint
    rows = range(rng.randrange(10))
    if name == "outages":
        x = [[integer(-8, 8), integer(-4, 12)] for _ in rows]
        return [x], [x, integer(-9, 6), integer(-4, 14)]
    if name == "inventory":

        def order():
            return [[pick("abcd"), integer(1, 5)] for _ in range(rng.randrange(6))]

        return [order()], [{key: integer(0, 9) for key in "abc"}, [order() for _ in rows]]
    if name == "tokens":
        tokens = [pick(["A", "a", "É", "b", "a1", "1", ""]) for _ in rows]
        text = pick(["_", "/", " "]).join(tokens)
        query = pick(["A", "a A", "---", "É", "b", "a1", "a-1", text])
        return [text], [text, query]
    if name == "keyframes":
        x = [[integer(-3, 10), integer(-10, 10)] for _ in rows]
        return [x], [x, integer(-6, 12)]
    raise ValueError(name)


if __name__ == "__main__":
    expected = {}
    for name, (good, bad) in CONTROLS.items():
        expected[name] = checks.run(name, good, products=TASKS, generate=inputs)
        if not all(pair and all(pair) and len(pair) == 2 for pair in expected[name]):
            raise ValueError(name)
        if checks.equal(expected[name], checks.run(name, bad, products=TASKS, generate=inputs)):
            raise ValueError(f"No fault detection for {name}")
    if sys.argv[1] != "--controls":
        print(
            json.dumps(
                checks.evaluate(
                    Path(sys.argv[1]),
                    TASKS,
                    ["adaptive", "opencode", "openhands"],
                    expected,
                    generate=inputs,
                ),
                indent=2,
            )
        )
