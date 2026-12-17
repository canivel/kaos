"""Use independent references in a restricted offline project."""

import pytest
from independent_inputs import COUNT, PRODUCTS, batch, reference
from kaos.harness.workspace import detect_sandbox


@pytest.mark.parametrize("name", tuple(PRODUCTS))
def test_seeded_examples(name):
    cases = batch(name)
    assert len(cases) == COUNT and cases == batch(name)
    assert len({str(row) for row in cases}) > COUNT // 2
    assert all(len(pair) == 2 for pair in cases)


@pytest.mark.skipif(detect_sandbox() == "none", reason="Requires isolated workspaces")
@pytest.mark.parametrize("name", tuple(PRODUCTS))
def test_reference_results(name):
    assert len(reference(name)) == COUNT


def test_supplement_requires_matching_inputs_and_separate_replays():
    import hashlib
    import json
    from check_trials import recount
    from module_report import ARMS

    name = next(iter(PRODUCTS))
    cases = {name: PRODUCTS[name]}
    row = dict(
        inputs_sha256=hashlib.sha256(json.dumps(batch(name)).encode()).hexdigest(),
        matched=dict.fromkeys(ARMS, COUNT),
        pairs=COUNT,
    )
    assert recount({name: row}, cases)["pairs"] == COUNT
    with pytest.raises(ValueError, match="Invalid scores"):
        recount({name: row}, cases, repeated=True)
    for bad in (
        {"inputs_sha256": "other"},
        {"matched": {**row["matched"], "adaptive": True}},
        {"pairs": COUNT - 1},
        {"matched": {**row["matched"], "adaptive": COUNT + 1}},
    ):
        with pytest.raises(ValueError):
            recount({name: {**row, **bad}}, cases)
    with pytest.raises(ValueError):
        recount({}, cases)
