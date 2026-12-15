"""Rolling backtest on disjoint 28-day test periods in UCI development history.

Run from the checkout with PYTHONPATH=. python benchmarks/factory/demand.py.
No hosted model or external service is involved.
"""

import json
import math
import statistics
import time

from kaos.harness import forecast as f


def verify(record, first, values, split):
    # Compute the seasonal reference directly from timestamps, independently
    # of the module's scoring and feature extraction functions.
    expected = [
        (i, abs(values[i] - values[i - 168]))
        for i in range(split, len(values))
        if values[i] is not None and values[i - 168] is not None
    ]
    last_week = statistics.mean(err for _, err in expected)
    peak = statistics.mean(err for i, err in expected if 17 <= (first.hour + i) % 24 <= 21)
    result = record[5]
    assert len(expected) == result["facts"]["Paired test hours"]
    assert math.isclose(last_week, result["baseline"], abs_tol=1e-10)
    assert round(peak, 5) == result["facts"]["Baseline peak MAE"]
    if result["passed"]:
        errors = []
        for origin in range(split, len(values), 24):
            day = (first + origin * f.HOUR).weekday()
            outputs = f.serve(record[-1]["artifact"], day, values[origin - 168 : origin])
            assert len(outputs) == 24
            errors.extend(
                (origin + j, abs(x - values[origin + j]))
                for j, x in enumerate(outputs)
                if values[origin + j] is not None and values[origin + j - 168] is not None
            )
        assert [i for i, _ in errors] == [i for i, _ in expected]
        candidate = statistics.mean(e for _, e in errors)
        candidate_peak = statistics.mean(e for i, e in errors if 17 <= (i + first.hour) % 24 <= 21)
        assert math.isclose(candidate, result["candidate"], abs_tol=1e-10)
        assert candidate < last_week and candidate_peak <= peak
    else:
        assert len(record) == 6 and all("artifact" not in x for x in record)
    return dict(
        hours=len(expected),
        baseline_kw=round(last_week, 6),
        candidate_kw=round(result["candidate"], 6),
        accepted=result["passed"],
    )


def main():
    first, values, _, end, _ = f.read_data("sample", ".")
    report = []
    for i in reversed(range(12)):
        stop = end - i * 28 * 24
        split = stop - 28 * 24
        series = values[:stop]
        row = dict(start=(first + split * f.HOUR).date().isoformat())
        begin = time.perf_counter()
        try:
            outcomes = list(f.pipeline((first, series, split - 84 * 24, split, "development")))
        except ValueError as e:
            row.update(error=str(e), accepted=False)
        else:
            row.update(verify(outcomes, first, series, split))
        row["wall_ms"] = round(1000 * (time.perf_counter() - begin), 2)
        report.append(row)
    print(
        json.dumps(
            dict(
                method="UCI 235 development series, expanding training, 84-day validation, 28-day test",
                accepted=sum(r["accepted"] for r in report),
                windows=len(report),
                median_ms=statistics.median(r["wall_ms"] for r in report),
                rows=report,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
