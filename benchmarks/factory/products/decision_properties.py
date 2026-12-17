"""Exercise supported integer contracts without a model, code execution or hidden project data."""

import json
import random
from types import SimpleNamespace

from kaos.harness.decision_cases import derived_examples


def truth(op, n, limit):
    # Specify the truth table independently of the implementation's operators.
    return (n < limit, n == limit, n > limit) in {
        "<": {(True, False, False)},
        ">": {(False, False, True)},
        "<=": {(True, False, False), (False, True, False)},
        ">=": {(False, False, True), (False, True, False)},
        "==": {(False, True, False)},
        "!=": {(True, False, False), (False, False, True)},
    }[op]


def exercise():
    rng = random.Random(7811)
    by_operator = {}
    for symbol in ("<", "<=", ">", ">=", "==", "!="):
        total = faults = detected = corrected = 0
        for index in range(100):
            filename = "rule.mjs" if index % 2 else "rule.py"
            limit = rng.randrange(-1000000, 1000001)
            far = limit + rng.choice([-42, 42])
            expected = truth(symbol, far, limit)
            spec = f"{filename}: check(value) accepts integers. Return value {symbol} {limit}."
            example = dict(
                file=filename, call="check", args=[limit], expect=not truth(symbol, limit, limit)
            )
            unit = SimpleNamespace(files=[filename], examples=[example])
            count = derived_examples(
                spec, [("check", [far], expected)], [unit], [], {"check": {filename}}
            )
            assert count == 3 and len(unit.examples) == 3
            assert {c["args"][0] for c in unit.examples} == {limit - 1, limit, limit + 1}
            assert all(c["expect"] is truth(symbol, c["args"][0], limit) for c in unit.examples)
            corrected += 1
            total += 1
            for shifted in (limit - 1, limit + 1):
                assert truth(symbol, far, shifted) is expected
                faults += 1
                detected += any(
                    c["expect"] != truth(symbol, c["args"][0], shifted) for c in unit.examples
                )
        assert detected == faults
        by_operator[symbol] = dict(
            contracts=total, corrected=corrected, shifted_cutoffs=faults, detected=detected
        )
    return by_operator


if __name__ == "__main__":
    print(json.dumps(exercise(), indent=2))
