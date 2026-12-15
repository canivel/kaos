"""Measure draft selection on explicit project fixtures without running their scripts."""

import json
import statistics
import tempfile
import time
from pathlib import Path

from kaos.harness.verification_plan import discover, revise


def measure():
    manifest = json.dumps(
        {"scripts": {"test": "runner", "test:integration": "integration", "lint": "lint"}}
    )
    cases = [
        ({}, "", ""),
        ({"package.json": "{"}, "", ""),
        ({"package.json": '{"scripts":{"test":"echo no test specified"}}'}, "", ""),
        ({"package.json": manifest}, "npm test", "npm run test:integration"),
        (
            {"package.json": manifest, "pnpm-lock.yaml": ""},
            "pnpm test",
            "pnpm run test:integration",
        ),
        ({"package.json": manifest, "yarn.lock": ""}, "yarn test", "yarn run test:integration"),
        ({"package.json": manifest, "bun.lock": ""}, "bun run test", "bun run test:integration"),
        ({"Makefile": "test:\nacceptance:\n"}, "make test", "make acceptance"),
        (
            {"pyproject.toml": "[tool.pytest.ini_options]", "uv.lock": ""},
            "uv run python -m pytest -q",
            "",
        ),
        ({"Cargo.toml": ""}, "cargo test", ""),
        ({"go.mod": ""}, "go test ./...", ""),
        ({"pom.xml": ""}, "mvn test", ""),
        ({"pytest.ini": "", "poetry.lock": ""}, "poetry run pytest -q", ""),
        ({"smoke.py": "", "acceptance.py": ""}, "python smoke.py", "python acceptance.py"),
        ({"Package.swift": ""}, "swift test", ""),
        ({"package.json": '{"scripts":{"test:evil":"echo unintended"}}'}, "", ""),
    ]
    times = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, (files, verify, final) in enumerate(cases):
            root = Path(tmp) / str(i)
            root.mkdir()
            for filename, text in files.items():
                (root / filename).write_text(text)
            for _ in range(25):
                start = time.perf_counter()
                plan = discover(root)
                assert revise(plan, "Run in 30 minutes") == dict(
                    schedule=dict(delay=30, interval=0, count=1)
                )
                times.append((time.perf_counter() - start) * 1000)
                assert (plan["verify"], plan["acceptance"]) == (verify, final), i
    return dict(
        project_fixtures=len(cases),
        iterations=len(times),
        median_ms=round(statistics.median(times), 3),
        p95_ms=round(statistics.quantiles(times, n=100)[94], 3),
    )


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
