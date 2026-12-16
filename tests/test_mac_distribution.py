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
    assert workflow["permissions"] == {"contents": "read"}
    assert all("gh release" not in s.get("run", "") for s in steps)
    trusted = yaml.safe_load((ROOT / ".github/workflows/mac-release.yml").read_text())
    jobs = trusted["jobs"]
    assert jobs["sign"]["environment"] == "mac-signing"
    assert jobs["sign"]["needs"] == "validate"
    assert set(jobs["attach"]["needs"]) == {"validate", "sign"}
    assert jobs["attach"]["permissions"]["contents"] == "write"
    assert trusted["permissions"]["contents"] == "read"
    assert all("secrets." not in str(jobs[job]) for job in ["validate", "attach"])
    assert {item["arch"] for item in jobs["sign"]["strategy"]["matrix"]["include"]} == {
        "arm64",
        "x86_64",
    }
    for job in jobs.values():
        for step in job["steps"]:
            if "uses" in step:
                assert len(step["uses"].split("@")[1]) == 40


assets_spec = spec_from_file_location("release_assets", ROOT / "packaging/release_assets.py")
assets = module_from_spec(assets_spec)
assets_spec.loader.exec_module(assets)
SHA = "a" * 40
MAIN = {"protected": True, "commit": {"sha": SHA}}
RUN = dict(
    head_repository={"full_name": "canivel/kaos"},
    path=".github/workflows/package.yml",
    head_branch="desktop-v3.8.0",
    head_sha=SHA,
    event="push",
    conclusion="success",
)


@pytest.mark.parametrize(
    "change",
    [
        {"head_repository": {"full_name": "external/kaos"}},
        {"head_branch": "main"},
        {"head_branch": "desktop-v3.8.1"},
        {"head_branch": "feature"},
        {"path": ".github/workflows/ci.yml"},
        {"head_sha": "0" * 40},
        {"event": "pull_request"},
        {"conclusion": "cancelled"},
    ],
)
def test_signing_rejects_untrusted_builds(change):
    with pytest.raises(ValueError):
        assets.authorize({**RUN, **change}, MAIN, "3.8.0", SHA)


def test_signing_requires_protected_branch_and_versioned_tag():
    for prefix in ("v", "desktop-v"):
        name = prefix + "3.8.0"
        assert assets.authorize(dict(RUN, head_branch=name), MAIN, "3.8.0", SHA) == name
    assert (
        assets.authorize(
            dict(RUN, head_branch="main", event="workflow_dispatch"), MAIN, "3.8.0", None
        )
        == ""
    )
    with pytest.raises(ValueError):
        assets.authorize(RUN, dict(MAIN, protected=False), "3.8.0", SHA)
    with pytest.raises(ValueError):
        assets.authorize(RUN, MAIN, "3.8.0", "b" * 40)


def test_failed_ci_blocks_signing(monkeypatch):
    monkeypatch.setattr(
        assets,
        "api",
        lambda path: {
            "workflow_runs": [
                {
                    "head_branch": "main",
                    "head_sha": SHA,
                    "status": "completed",
                    "conclusion": "failure",
                }
            ]
        },
    )
    with pytest.raises(ValueError, match="CI failed"):
        assets.wait_for_ci(SHA)


def test_release_only_uses_signed_macs_and_keeps_existing_updater(tmp_path, monkeypatch):
    inputs, ready = tmp_path / "inputs", tmp_path / "ready"
    for folder, name in [
        ("signed-arm64", "KAOS-3.8.0-macos-arm64.dmg"),
        ("signed-x86_64", "KAOS-3.8.0-macos-x86_64.dmg"),
        ("kaos-windows-latest", "KAOS-Setup-3.8.0.exe"),
        ("kaos-ubuntu-22.04", "kaos-3.8.0-linux-x86_64"),
        ("kaos-macos-latest", "KAOS-3.8.0-macos-arm64.dmg"),
    ]:
        (inputs / folder).mkdir(parents=True)
        (inputs / folder / name).write_text(folder)
    assets.prepare(inputs, ready, "3.8.0")
    assert (ready / "KAOS-macos-arm64.dmg").read_text() == "signed-arm64"
    assert (ready / "KAOS-macos-x86_64.dmg").read_text() == "signed-x86_64"
    remote = {"Kaos-test.kupdate": "sha256:" + "c" * 64}

    def gh(*args):
        if args[:2] == ("release", "view"):
            return json.dumps(
                dict(isDraft=True, assets=[dict(name=k, digest=v) for k, v in remote.items()])
            )
        assert args[:2] == ("release", "upload")
        for name in args[3 : args.index("--repo")]:
            file = Path(name)
            remote[file.name] = "sha256:" + assets.digest(file)

    monkeypatch.setattr(assets, "gh", gh)
    monkeypatch.setattr(assets, "api", lambda path: {"sha": SHA})
    assets.attach(ready, "desktop-v3.8.0", "3.8.0", SHA)
    assert len(remote) == 10
    assert "Kaos-test.kupdate" in (ready / "SHA256SUMS").read_text()
    (inputs / "signed-arm64" / "KAOS-3.8.0-macos-arm64.dmg").unlink()
    with pytest.raises(ValueError, match="Missing installer"):
        assets.prepare(inputs, tmp_path / "missing", "3.8.0")


@pytest.mark.parametrize("busy", [0, 1, 2, 3])
def test_create_image_retries_only_busy_and_discards_partial_files(tmp_path, monkeypatch, busy):
    from subprocess import CompletedProcess

    output = tmp_path / "Build.dmg"
    output.write_bytes(b"previous")
    attempts, delays, verified = [], [], []

    def create(command, **kwargs):
        assert command[:4] == ["hdiutil", "create", "-volname", "Kaos"]
        assert output.read_bytes() == b"previous"
        target = command[-1]
        assert not target.exists() and target not in attempts
        attempts.append(target)
        if len(attempts) <= busy:
            target.write_bytes(b"partial")
            return CompletedProcess(command, 1, stderr="hdiutil: create failed - Resource busy\n")
        target.write_bytes(b"complete")
        return CompletedProcess(command, 0, stderr="")

    monkeypatch.setattr(release.subprocess, "run", create)
    monkeypatch.setattr(release.time, "sleep", delays.append)
    monkeypatch.setattr(release, "run", lambda *cmd: verified.append(cmd))
    if busy == 3:
        with pytest.raises(RuntimeError, match="Resource busy"):
            release.create_image(tmp_path / "stage", output)
        assert output.read_bytes() == b"previous"
        assert not verified
    else:
        release.create_image(tmp_path / "stage", output)
        assert output.read_bytes() == b"complete"
        assert verified == [("hdiutil", "verify", attempts[-1])]
    assert list(tmp_path.iterdir()) == [output]
    assert len(attempts) == min(3, busy + 1)
    assert delays == [2, 6][:busy]


@pytest.mark.parametrize("bad_image", [False, True])
def test_create_image_never_retries_other_errors_or_failed_verification(
    tmp_path, monkeypatch, bad_image
):
    from subprocess import CompletedProcess

    output = tmp_path / "Build.dmg"

    def create(command, **kwargs):
        assert command[3] == "KAOS"
        command[-1].write_bytes(b"partial")
        return CompletedProcess(command, 0 if bad_image else 1, stderr="no space")

    def verify(*cmd):
        assert bad_image
        raise RuntimeError("verification failed")

    monkeypatch.setattr(release.subprocess, "run", create)
    monkeypatch.setattr(release.time, "sleep", lambda _: pytest.fail("unexpected retry"))
    monkeypatch.setattr(release, "run", verify)
    with pytest.raises(RuntimeError, match="verification failed" if bad_image else "no space"):
        release.create_image(tmp_path / "stage", output, volume="KAOS")
    assert not list(tmp_path.iterdir())
