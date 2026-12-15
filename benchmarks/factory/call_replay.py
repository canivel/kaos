"""Compare text and call matching on controlled snippets. No model or network."""

from __future__ import annotations

import ast
import json

from kaos.harness import call_sites, checks, repeated
from kaos.harness.shared import _check_text


def compare():
    totals = {kind: dict(broken=0, detected=0, clean=0, alerts=0) for kind in ["text", "calls"]}
    missed = []
    for suffix in sorted(call_sites.SUFFIXES | {".py"}):
        old, new = "client.save(photo)", "client.saveOnce(photo)"
        path = "library/camera" + suffix
        rule = repeated.replacement(path, old, new)
        assert rule is not None
        imported = checks.decode(_check_text(checks.canonical(rule)))
        exact = checks.Literal("literal", "library", suffix, "client.save(", "client.saveOnce(")
        comment = "#" if suffix in {".rb", ".py"} else "//"
        clean = [new, comment + " " + old, '"' + old + '"', "other" + old, "other." + old]
        broken = [
            old,
            "client.save (photo)",
            "client.save(\n    photo\n)",
            "client.\n    save(photo)",
        ]
        # The last site models a chain split across lines. Make the Python expression valid.
        broken[-1] = "(" + broken[-1] + ")"
        for kind, candidate in [("text", exact), ("calls", imported)]:

            def flag(text):
                value = ast.parse(text) if isinstance(candidate, checks.Rule) else text
                return bool(list(candidate.violations(value)))

            result = totals[kind]
            result["clean"] += len(clean)
            result["alerts"] += sum(map(flag, clean))
            result["broken"] += len(broken)
            for i, snippet in enumerate(broken):
                detected = flag(snippet)
                result["detected"] += int(detected)
                if not detected:
                    missed.append(dict(method=kind, suffix=suffix, case=i))
    return {"results": totals, "misses": missed}


if __name__ == "__main__":
    print(json.dumps(compare(), indent=2, sort_keys=True))
