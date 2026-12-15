"""The published scores should fail closed when paired observations are missing."""

from pathlib import Path
import runpy

import pytest


@pytest.fixture
def scoring(monkeypatch):
    root = Path(__file__).resolve().parents[1] / "benchmarks" / "factory"
    monkeypatch.syspath_prepend(str(root))
    return runpy.run_path(str(root / "paired.py"))


def test_matrix_keeps_failures_and_requires_exact_pairs(scoring):
    cases = scoring["plan"]()
    rows = [
        dict(
            project=p,
            task=t,
            seed=s,
            verified=True,
            scoped=True,
            oracle=True,
            seconds=2,
            status="applied",
            arm="factory",
            input=400,
            output=160,
            checks=1,
        )
        for p, t, s in cases
    ]
    index = scoring["index"]
    with pytest.raises(ValueError, match="Incomplete"):
        index(rows[1:], "factory")
    with pytest.raises(ValueError, match="Duplicate"):
        index(rows + [rows[0]], "factory")
    before = index(rows, "factory")
    rows[0] = dict(rows[0], oracle=False)
    rows[1] = dict(rows[1], status="timeout", seconds=480, verified=False)
    del rows[1]["input"]
    rows[2] = dict(rows[2], scoped=False)
    result = scoring["summary"](before, index(rows, "factory"))
    assert result["candidate"]["runs"] == len(cases)
    assert result["regressed"] == 3 and result["candidate"]["verified_without_scope_or_oracle"] == 2
    assert result["candidate"]["total_tokens"] is None
    assert result["candidate"]["incomplete_usage_runs"] == 1
    rows[1].update(input=0, output=0, calls=1)
    assert scoring["summary"](before, index(rows, "factory"))["candidate"]["total_tokens"] is None
    assert result["candidate"]["checks_on_strict_success"] == len(cases) - 3
    assert result["project_bootstrap_95_percent"][1] <= 0


def test_transfer_requires_clean_and_returning_measurements(scoring):
    good = dict(checked=1, hits=0, errors=0)
    hit = dict(good, hits=1)
    rows = [
        dict(
            project="demo",
            task="test",
            seed=i,
            eligible=True,
            team_clean=clean,
            team_returning=bad,
            personal_clean=dict(good, checked=0),
            personal_returning=dict(good, checked=0),
        )
        for i, (clean, bad) in enumerate(
            [(good, hit), (hit, hit), (good, dict(hit, errors=1)), (good, good)]
        )
    ]
    attempts = {
        scoring["key"](r): dict(verified=True, oracle=True, scoped=True, checks=1) for r in rows
    }
    score = scoring["transfer"]
    assert score(attempts, rows)["team"] == dict(
        clean_alerts=1,
        replay_errors=1,
        caught_with_clean_control=1,
        percent_of_all_attempts=25,
        percent_of_eligible=25,
    )
    with pytest.raises(ValueError, match="duplicate"):
        score(attempts, rows + [rows[1]])
    with pytest.raises(ValueError, match="eligibility"):
        score(attempts, rows[1:] + [dict(rows[0], eligible=False)])


def test_saved_development_scores_match_each_attempt(scoring, monkeypatch, capsys):
    import json

    root = Path(scoring["__file__"]).parent
    monkeypatch.setattr(
        "sys.argv",
        [
            "paired.py",
            str(root / "factory-preview.jsonl"),
            "--transfer",
            str(root / "factory-preview-transfer.jsonl"),
            "--followup",
            str(root / "focused-followup.jsonl"),
            "--redraft",
            str(root / "focused-redraft.jsonl"),
        ],
    )
    scoring["main"]()
    actual = json.loads(capsys.readouterr().out)
    assert actual == json.loads((root / "preview-summary.json").read_text())


def test_fresh_paired_report_matches_every_stored_observation(tmp_path):
    import json
    import shutil
    import subprocess
    import sys

    folder = Path(__file__).resolve().parents[1] / "benchmarks" / "factory"
    cmd = [sys.executable, str(folder / "december_report.py"), str(tmp_path)]
    for source in folder.glob("december-*.jsonl"):
        shutil.copyfile(source, tmp_path / source.name)
    expected = json.loads((folder / "december-summary.json").read_text())
    assert json.loads(subprocess.check_output(cmd)) == expected
    assert expected["passed"] and all(expected["gates"].values())
    for name in ("baseline", "candidate"):
        assert expected["factory"][name]["runs"] == 120
        assert expected["factory"][name]["incomplete_usage_runs"] == 0
    attempts = tmp_path / "december-candidate39.jsonl"
    original = attempts.read_text().splitlines()
    broken = json.loads(original[0])
    broken["usage_incomplete"] = True
    attempts.write_text("\n".join([json.dumps(broken), *original[1:]]) + "\n")
    assert not json.loads(subprocess.check_output(cmd))["passed"]
    attempts.write_text("\n".join(original[1:]) + "\n")
    assert subprocess.run(cmd, capture_output=True).returncode != 0
