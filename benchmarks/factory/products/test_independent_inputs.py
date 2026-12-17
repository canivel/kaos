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
