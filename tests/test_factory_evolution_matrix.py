"""Offline independent controls. The matrix contains no inference measurements."""

from dataclasses import replace

import pytest

from benchmarks.factory.evolution import matrix, replay
from kaos.harness import factory_modules


def test_substitution_controls():
    result = replay.measure()
    assert result["failures"] == []
    assert set(result["suffixes"]) >= {".py", ".swift", ".ts"}
    assert result["attempted"]["substitution"] == 3 * len(result["suffixes"])
    assert result["attempted"]["abstention"] == 11 * len(result["suffixes"])


def test_default_and_user_defined_schedules():
    names = list(factory_modules.MODULES)
    for workflows in (names, ["Roof survey"], [*names, "Roof survey"]):
        result = matrix.exercise(workflows)
        assert result["families"] == 12 * len(workflows)
        assert result["schedule_cells"] == 108 * len(workflows)
        assert result["model_calls"] == result["promotions_written"] == 0


def families():
    return [
        matrix.Family("custom", kind, f"{kind}-{i}", f"artifact-{kind}-{i}")
        for kind in matrix.KINDS
        for i in range(4)
    ]


def test_no_exposed_family_or_renamed_fixture():
    batch = families()
    fresh = batch[0]
    for seen in (fresh, replace(fresh, name="tutorial"), replace(fresh, digest="previous")):
        with pytest.raises(ValueError, match="duplicated or exposed"):
            matrix.schedule(batch, [seen], workflows=["custom"])
    with pytest.raises(ValueError, match="duplicated or exposed"):
        matrix.schedule([*batch, batch[0]], [], workflows=["custom"])
    with pytest.raises(ValueError, match="fresh families"):
        matrix.schedule(batch[:-1], [], workflows=["custom"])


def test_incomplete_or_invalid_trials_cannot_score():
    cells = matrix.schedule(families(), [], workflows=["custom"])
    rows = [matrix.Fixture(c, True) for c in cells]
    with pytest.raises(ValueError, match="Incomplete"):
        matrix.simulate(cells, rows[:-1])
    with pytest.raises(ValueError, match="duplicated"):
        matrix.simulate(cells, [*rows, rows[0]])
    for field in ("reference_passed", "defect_rejected", "clean_passed"):
        bad = replace(rows[0], **{field: False})
        with pytest.raises(ValueError, match="control|clean"):
            matrix.simulate(cells, [bad, *rows[1:]])
