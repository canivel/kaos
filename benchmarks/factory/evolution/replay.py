"""Probe the production substitution engine on code fragments. No model inference."""

from collections import Counter
import json

from kaos.harness import call_sites, evolution_repair, repeated


def probes(suffix):
    """Use a different file, value and identifier than the observed correction."""
    path = "adapters/render" + suffix
    comment = "#" if suffix in {".py", ".rb"} else "//"
    old = "store.legacy(item)\n"
    new = "store.current(item)\n"
    yield "simple", path, old, new
    yield (
        "indented",
        path,
        "  " + old if suffix != ".py" else "if ready:\n  " + old,
        ("  " + new if suffix != ".py" else "if ready:\n  " + new),
    )
    yield "argument", path, "store.legacy(161)\n", "store.current(161)\n"
    yield "reapply", path, new, None
    yield "comment", path, f"{comment} {old}", None
    yield "quoted", path, '"store.legacy(item)"\n', None
    yield "other-directory", "library/view" + suffix, old, None
    yield "other-extension", "adapters/manual.txt", old, None
    yield "longer-name", path, "other." + old, None
    yield "two-sites", path, old + old, None
    yield "already-present", path, new + old, None
    yield "unfinished", path, "store.legacy(\n", None
    yield "unexpected-close", path, "store.legacy(3))\n", None
    yield "oversized", path, " " * 12001 + old, None


def measure():
    counts = Counter()
    failures = []
    suffixes = sorted(call_sites.SUFFIXES | {".py"})
    for suffix in suffixes:
        rule = repeated.replacement(
            "adapters/source" + suffix, "store.legacy(0)\n", "store.current(0)\n"
        )
        if rule is None:
            raise ValueError(f"Unable to establish reference rule on {suffix}")
        for case, path, text, expected in probes(suffix):
            kind = "substitution" if expected else "abstention"
            counts[kind] += 1
            result = evolution_repair.rewrite(rule, path, text)
            if result != expected:
                failures.append(dict(suffix=suffix, case=case))
    return dict(
        kind="deterministic call-site probes",
        suffixes=suffixes,
        attempted=dict(counts),
        failures=failures,
        model_calls=0,
    )


if __name__ == "__main__":
    result = measure()
    print(json.dumps(result, indent=2))
    if result["failures"]:
        raise SystemExit(1)
