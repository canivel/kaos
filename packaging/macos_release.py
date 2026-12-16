"""Sign a trusted Mac build locally, or verify a finished Kaos disk image."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
import time


def run(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, text=True).stdout


def create_image(stage: Path, output: Path, *, volume="Kaos"):
    """Retry a temporary disk-image lock without repeating signing or submission."""
    delays = (0, 2, 6)
    for attempt, delay in enumerate(delays, start=1):
        if delay:
            time.sleep(delay)
        # Each attempt gets its own destination. A failed create can leave partial bytes.
        with tempfile.TemporaryDirectory(dir=output.parent) as folder:
            image = Path(folder) / output.name
            cmd = ["hdiutil", "create", "-volname", volume, "-srcfolder", stage,
                   "-format", "UDZO", image]
            result = subprocess.run(cmd, stderr=subprocess.PIPE, text=True)
            if result.returncode:
                error = result.stderr.strip()
                if attempt < len(delays) and error == "hdiutil: create failed - Resource busy":
                    print("Disk image is busy. Retrying creation.", flush=True)
                    continue
                raise RuntimeError(f"Disk image creation failed. {error}")
            run("hdiutil", "verify", image)
            image.replace(output)
            return


@contextmanager
def mounted(image, folder):
    run("hdiutil", "verify", image)
    run("hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", folder, image)
    try:
        yield folder / "KAOS.app"
    finally:
        run("hdiutil", "detach", folder)


def binaries(app, arch):
    """Check every Mach-O, including the voice helper and Python extensions."""
    files = [p for p in (app / "Contents").rglob("*") if not p.is_symlink() and p.is_file()]
    native = []
    for i in range(0, len(files), 64):
        group = files[i : i + 64]
        types = run("file", "-b", *group).splitlines()
        for path, kind in zip(group, types, strict=True):
            if "Mach-O" in kind:
                if arch not in run("lipo", "-archs", path).split():
                    raise ValueError(f"Missing {arch} slice in {path}")
                native.append(path)
    for name in ("kaos", "kaos-app"):
        if app / "Contents" / "MacOS" / name not in native:
            raise ValueError(f"Missing native launcher {name}")
    return native


def verify_app(app, arch, version):
    run("codesign", "--verify", "--deep", "--strict", app)
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    if (
        info["CFBundleIdentifier"] != "dev.kaos.desk"
        or info["CFBundleShortVersionString"] != version
    ):
        raise ValueError("Unexpected app identifier or version")
    native = binaries(app, arch)
    run("xcrun", "stapler", "validate", app)
    run("spctl", "--assess", "--type", "execute", "-vv", app)
    run("syspolicy_check", "distribution", app)
    print(f"Kaos {version} passed macOS distribution checks for {len(native)} {arch} components.")


def verify_image(image, arch, version):
    run("codesign", "--verify", "--strict", image)
    run("xcrun", "stapler", "validate", image)
    run(
        "spctl",
        "--assess",
        "--type",
        "open",
        "--context",
        "context:primary-signature",
        "-vv",
        image,
    )
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        with mounted(image, work / "mount") as app:
            run("ditto", app, work / "KAOS.app")
        verify_app(work / "KAOS.app", arch, version)


def notarize(source, target, profile):
    keychain = os.environ.get("KAOS_NOTARY_KEYCHAIN")
    reply = json.loads(
        run(
            "xcrun",
            "notarytool",
            "submit",
            source,
            "--keychain-profile",
            profile,
            *(["--keychain", keychain] if keychain else []),
            "--wait",
            "--output-format",
            "json",
        )
    )
    if reply.get("status") != "Accepted":
        raise ValueError(
            f"Apple did not accept submission {reply.get('id')}: {reply.get('status')}"
        )
    run("xcrun", "stapler", "staple", target)


def sign_and_package(source, output, arch, version, identity, profile):
    """Only expose an output file after verifying a fresh install from the DMG."""
    if not identity or not profile:
        raise ValueError("Set KAOS_SIGN_IDENTITY and KAOS_NOTARY_PROFILE for distribution")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp)
        stage = work / "stage"
        stage.mkdir()
        app = stage / "KAOS.app"
        run("ditto", source, app)
        os.symlink("/Applications", stage / "Applications")

        def sign(path, audio=False):
            flags = (
                ["--entitlements", Path(__file__).with_name("audio.plist").resolve()]
                if audio
                else []
            )
            run(
                "codesign",
                "--force",
                "--options",
                "runtime",
                "--timestamp",
                "--sign",
                identity,
                *flags,
                path,
            )

        # Sign leaves before their containing framework or app. Only the two
        # launchers need the microphone entitlement.
        for path in binaries(app, arch):
            if path != app / "Contents/MacOS/kaos-app":
                sign(path, audio=path == app / "Contents/MacOS/kaos")
        for framework in sorted(app.rglob("*.framework"), key=lambda p: -len(p.parts)):
            if not framework.is_symlink():
                sign(framework)
        sign(app, audio=True)
        run("codesign", "--verify", "--deep", "--strict", app)
        archive = work / "Kaos.zip"
        run("ditto", "-c", "-k", "--keepParent", app, archive)
        notarize(archive, app, profile)
        verify_app(app, arch, version)
        image = work / output.name
        create_image(stage, image)
        run(
            "codesign",
            "--timestamp",
            "--sign",
            identity,
            "--identifier",
            f"dev.kaos.desk.{arch}",
            image,
        )
        notarize(image, image, profile)
        verify_image(image, arch, version)
        image.replace(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--arch", choices=["arm64", "x86_64"], required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument(
        "--sign-to", type=Path, help="Sign a trusted CI build into a separate directory"
    )
    args = parser.parse_args()
    if not args.sign_to:
        verify_image(args.image, args.arch, args.version)
        return
    output = args.sign_to / f"KAOS-{args.version}-macos-{args.arch}.dmg"
    if output.exists():
        parser.error(f"Refusing to replace {output}")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        with mounted(args.image, folder / "mount") as source:
            run("codesign", "--verify", "--deep", "--strict", source)
            info = plistlib.loads((source / "Contents/Info.plist").read_bytes())
            if (
                info["CFBundleIdentifier"] != "dev.kaos.desk"
                or info["CFBundleShortVersionString"] != args.version
            ):
                parser.error("Unexpected app identifier or version")
            run("ditto", source, folder / "KAOS.app")
        sign_and_package(
            folder / "KAOS.app",
            output,
            args.arch,
            args.version,
            os.environ.get("KAOS_SIGN_IDENTITY"),
            os.environ.get("KAOS_NOTARY_PROFILE"),
        )


if __name__ == "__main__":
    main()
