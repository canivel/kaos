"""Profile the public check scan with the old and indexed path selectors.

Run with python -m benchmarks.factory.scan_profile. No models, network calls or
user projects. Run only in a dedicated process because the selector is patched.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from math import ceil
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns
from types import SimpleNamespace
from unittest.mock import patch

from kaos import Kaos
from kaos.harness import checks
from kaos.harness.bank import MemoryBank
from kaos.harness.workspace import Workspace


class Original:
    def __init__(self, rows):
        self.rows = list(rows)

    def applicable(self, path):
        return [
            (rule, entry)
            for rule, entry in self.rows
            if not isinstance(rule, checks.Regression)
            and (not isinstance(rule, checks.Rule) or path.endswith(".py"))
            and rule.applies(path)
        ]


@contextmanager
def project(folder, size, width):
    root = folder / "project"
    root.mkdir()
    paths = []
    with Kaos(str(folder / "memory.db")) as database, Workspace(root) as space:
        bank = MemoryBank(database._get_conn)
        session = SimpleNamespace(scope=space.scope, workspace=space, bank=bank)
        expected = set()
        for i in range(size):
            directory = f"pkg{(i // 16) % width}"
            name = f"{directory}/file{i // 16}.ts"
            if name not in paths:
                paths.append(name)
                (root / directory).mkdir(exist_ok=True)
            rule = checks.Literal(
                "qualified", directory, ".ts", f"client.old{i}(", f"client.new{i}("
            )
            entry = bank.add(
                space.scope, "record", checks.canonical(rule), kind="check", subject=directory
            )
            assert entry.accepted
            with (root / name).open("a") as stream:
                stream.write(f"// client.old{i}(data)\n")
                method = "old" if i % 2 == 0 else "new"
                stream.write(f"client.{method}{i} (data)\n")
            if i % 2 == 0:
                expected.add((entry.entry_id, name, 2 * (i % 16 + 1)))
        reference = checks.scan(session, paths)
        assert {(h["entry_id"], h["path"], h["line"]) for h in reference["hits"]} == expected
        assert len(reference["problems"]) == len(expected)
        yield session, paths, reference


def measure(fn):
    cpu = process_time_ns()
    start = perf_counter_ns()
    result = fn()
    return result, ((perf_counter_ns() - start) / 1e6, (process_time_ns() - cpu) / 1e6)


def summary(samples):
    def describe(row):
        return dict(
            median=round(median(row), 3), p95=round(sorted(row)[ceil(len(row) * 0.95) - 1], 3)
        )

    elapsed, cpu = zip(*samples)
    return dict(samples=len(samples), elapsed_ms=describe(elapsed), process_cpu_ms=describe(cpu))


def compare(folder, size, width, repeats=21):
    with project(folder, size, width) as (session, paths, reference):
        selectors = [("original", Original), ("indexed", checks._ScanIndex)]
        samples = {name: [] for name, _ in selectors}
        for _ in range(repeats):
            for name, selector in selectors:
                with patch.object(checks, "_ScanIndex", selector):
                    result, sample = measure(lambda: checks.scan(session, paths))
                assert result == reference
                samples[name].append(sample)
            selectors.reverse()
        return dict(
            rules=size,
            directories=width,
            files=len(paths),
            checked=reference["checked"],
            hits=len(reference["hits"]),
            **{k: summary(v) for k, v in samples.items()},
        )


def concurrent(folder):
    with project(folder, 128, 8) as (session, paths, reference):

        def scan(_):
            assert checks.scan(session, paths) == reference

        for workers in (1, 4, 16):
            with ThreadPoolExecutor(max_workers=workers) as pool:

                def batch():
                    list(pool.map(scan, range(workers)))

                batch()
                samples = [measure(batch)[1] for _ in range(21)]
                yield dict(parallel_reads=workers, **summary(samples))


def main():
    with TemporaryDirectory() as d:
        os.environ["KAOS_HOME"] = str(Path(d) / "home")
        for size, width in [(1, 1), (32, 1), (256, 1), (256, 16)]:
            with TemporaryDirectory(dir=d) as folder:
                print(json.dumps(compare(Path(folder), size, width)), flush=True)
        with TemporaryDirectory(dir=d) as folder:
            for row in concurrent(Path(folder)):
                print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
