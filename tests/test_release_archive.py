"""Catch incompatible resources before tagging. Use an ephemeral test key."""

from pathlib import Path
import runpy

import pytest

from kaos import __version__, _updates


def test_release_archive_contains_viewer_and_signed_forecast_inputs(tmp_path, monkeypatch):
    ed = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
    root = Path(__file__).resolve().parents[1]
    if not (root / ".git").exists():
        pytest.skip("Release archive needs the Git index")
    release = runpy.run_path(str(root / "packaging" / "update_package.py"))
    key = ed.Ed25519PrivateKey.generate()
    monkeypatch.setattr(_updates, "PUBLIC_KEY", key.public_key().public_bytes_raw())
    monkeypatch.setattr(_updates, "RUNTIME", release["runtime_id"]())
    data = release["package"](key, __version__, "0" * 40, "2026-12-15")
    assert _updates.verify(data, __version__, tmp_path) == __version__
    for resource in (
        "companion.html",
        "demand/history.csv",
        "demand/holdout.csv",
        "demand/CREDIT.md",
        "demand/provenance.json",
    ):
        path = Path("ui/static") / resource
        assert (tmp_path / path).read_bytes() == (root / "kaos" / path).read_bytes()
