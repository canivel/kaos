"""Check arbitrary names, bindings and order without invoking a coding model."""

from random import Random
from types import SimpleNamespace

from kaos.harness.decision_cases import derived_examples
from release_report import report


def test_release_report():
    totals = report()
    assert [r["projects"] for r in totals.values()] == [132] * 3
    assert [r["passed"] for r in totals.values()] == [109, 75, 56]
    assert [r["source_passed"] for r in totals.values()] == [109, 116, 109]
    assert totals["adaptive"]["without_dispute"] == 91


def test_random_function_trees():
    """Build trees bottom up and check Kaos reconstructs them from shuffled calls."""
    rng = Random(20261217)
    for trial in range(500):
        suffix = rng.choice((".mjs", ".py"))
        names = [f"op{n}" for n in rng.sample(range(1000), 10)]
        facts, imports, spec = [], {}, []

        def node(*children):
            name = names.pop()
            file = name + suffix
            imports[name] = {file}
            args = [x for _, x in children]
            value = sum((i + 1) * v for i, v in enumerate(args)) + rng.randint(-10, 10)
            params = ",".join(f"arg{i}" for i in range(len(children)))
            spec.append(f"{file}: {name}({params}) processes values.")
            facts.append((name, args, value))
            return name + "(" + ",".join(k for k, _ in children) + ")", value

        x, y = rng.sample(range(-1000, 1000), 2)
        left = ("x", x)
        for _ in range(rng.randint(1, 4)):
            left = node(left)
        right = node(("y", y))
        expr, expected = node(left, right, ("x", x)) if trial % 2 else node(right, left)
        rng.shuffle(facts)
        file = "answer" + suffix
        spec.append(f"{file}: answer(y,x) Returns {expr}.")
        doc = "\n".join(spec)

        def generate(rows):
            unit = SimpleNamespace(files=[file], examples=[])
            derived_examples(doc, rows, [unit], [], imports)
            return unit.examples

        assert generate(facts) == [dict(file=file, call="answer", args=[y, x], expect=expected)]
        assert generate(facts[1:]) == []
        assert generate(facts + [(facts[0][0], facts[0][1], facts[0][2] + 1)]) == []
