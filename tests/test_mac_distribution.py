"""Regression tests for the public Mac release gate. No Apple credentials needed."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location("macos_release", ROOT / "packaging/macos_release.py")
release = module_from_spec(spec)
spec.loader.exec_module(release)


@pytest.mark.parametrize("status", ["Invalid", "In Progress", None])
def test_unapproved_submission_never_stapled(status, monkeypatch):
    calls = []

    def run(*args):
        calls.append(args)
        return json.dumps({"id": "example", "status": status})

    monkeypatch.setattr(release, "run", run)
    with pytest.raises(ValueError, match="did not accept"):
        release.notarize("Kaos.zip", "KAOS.app", "test")
    assert len(calls) == 1 and calls[0][:3] == ("xcrun", "notarytool", "submit")


def test_ticket_required_even_if_codesign_passes(monkeypatch):
    calls = []

    def run(*args):
        calls.append(args)
        if "stapler" in args:
            raise RuntimeError("no ticket")

    monkeypatch.setattr(release, "run", run)
    with pytest.raises(RuntimeError, match="no ticket"):
        release.verify_image("test.dmg", "arm64", "3.7.0")
    assert calls[0][0] == "codesign" and calls[1][:3] == ("xcrun", "stapler", "validate")


def test_rejects_intel_only_component_on_apple_silicon(tmp_path, monkeypatch):
    root = tmp_path / "Contents"
    for path in ("MacOS/kaos", "MacOS/kaos-app", "Frameworks/voice/whisper-cli"):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).touch()

    def run(command, *args):
        if command == "file":
            return "Mach-O executable\n" * (len(args) - 1)
        assert command == "lipo"
        return "x86_64" if args[-1].name == "whisper-cli" else "x86_64 arm64"

    monkeypatch.setattr(release, "run", run)
    with pytest.raises(ValueError, match="whisper-cli"):
        release.binaries(tmp_path, "arm64")
    assert len(release.binaries(tmp_path, "x86_64")) == 3


def test_partial_signing_config_fails_closed(tmp_path):
    with pytest.raises(ValueError, match="KAOS_NOTARY_PROFILE"):
        release.sign_and_package(
            tmp_path, tmp_path / "out.dmg", "arm64", "3.7.0", "Developer ID", ""
        )


def test_ci_never_attaches_staging_disk_images():
    import yaml

    workflow = yaml.safe_load((ROOT / ".github/workflows/package.yml").read_text())
    steps = workflow["jobs"]["build"]["steps"]
    upload = next(step for step in steps if "gh release upload" in step.get("run", ""))
    assert "runner.os != 'macOS'" in upload["if"]
    assert "*.dmg" not in upload["run"]
