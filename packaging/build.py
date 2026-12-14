"""Build the packaged KAOS for the computer this runs on.

    uv run --extra desktop --extra mcp --with pyinstaller python packaging/build.py

- macOS   → dist/KAOS-<version>-macos-<arch>.dmg  (KAOS.app inside)
- Windows → dist/KAOS-Setup-<version>.exe         (needs Inno Setup's iscc on PATH;
            without it the folder dist/KAOS/ is left for you to zip)
- Linux   → dist/kaos-<version>-linux-<arch>      (one executable file)

PyInstaller cannot build for another operating system: each one is built on
its own (see .github/workflows/package.yml). The results are not code-signed
unless the signing variables documented in packaging/README.md are set.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"


def version() -> str:
    import tomllib
    return tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


def run(cmd: list[str], **kw) -> None:
    print("$", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run(cmd, check=True, **kw)


def stamp_build() -> Path:
    """Write the commit this package is built from where the program reads it
    (kaos/buildinfo.py). The commit and its date only: nothing of this machine."""
    import json
    sys.path.insert(0, str(ROOT))
    from update_package import runtime_id
    from kaos import buildinfo
    found = buildinfo.from_checkout()
    buildinfo.BUILD_FILE.write_text(json.dumps(
        {"runtime": runtime_id(), "commit": found.get("commit", ""), "date": found.get("date", ""),
         "changed": bool(found.get("changed"))}), encoding="utf-8")
    return buildinfo.BUILD_FILE


def pyinstaller(onefile: bool) -> None:
    env = {**os.environ, "KAOS_VERSION": version(), "KAOS_ONEFILE": "1" if onefile else "0"}
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
         "--distpath", str(DIST), "--workpath", str(ROOT / "build" / "pyinstaller"),
         str(ROOT / "packaging" / "kaos.spec")], env=env, cwd=ROOT)


def arch() -> str:
    m = platform.machine().lower()
    return {"amd64": "x86_64", "aarch64": "arm64"}.get(m, m)


def macos() -> Path:
    pyinstaller(onefile=False)
    app = DIST / "KAOS.app"
    identity = os.environ.get("KAOS_SIGN_IDENTITY")
    if identity:
        run(["codesign", "--force", "--deep", "--options", "runtime", "--timestamp",
             "--entitlements", str(ROOT / "packaging" / "audio.plist"),
             "--sign", identity, str(app)])
    else:
        # an ad-hoc signature: required for the app to start at all on Apple silicon
        run(["codesign", "--force", "--deep", "--sign", "-", str(app)])
    stage = ROOT / "build" / "dmg"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    run(["ditto", str(app), str(stage / "KAOS.app")])
    os.symlink("/Applications", stage / "Applications")
    dmg = DIST / f"KAOS-{version()}-macos-{arch()}.dmg"
    dmg.unlink(missing_ok=True)
    run(["hdiutil", "create", "-volname", "KAOS", "-srcfolder", str(stage), "-ov",
         "-format", "UDZO", str(dmg)])
    if identity and os.environ.get("KAOS_NOTARY_PROFILE"):
        run(["xcrun", "notarytool", "submit", str(dmg), "--keychain-profile",
             os.environ["KAOS_NOTARY_PROFILE"], "--wait"])
        run(["xcrun", "stapler", "staple", str(dmg)])
    return dmg


def windows() -> Path:
    pyinstaller(onefile=False)
    iscc = shutil.which("iscc") or shutil.which("ISCC")
    if not iscc:
        print("Inno Setup (iscc) is not on PATH: dist/KAOS/ is built, no installer made.")
        return DIST / "KAOS"
    run([iscc, f"/DAppVersion={version()}", f"/DSourceDir={DIST / 'KAOS'}",
         f"/DOutputDir={DIST}", str(ROOT / "packaging" / "windows" / "kaos.iss")])
    return DIST / f"KAOS-Setup-{version()}.exe"


def linux() -> Path:
    pyinstaller(onefile=True)
    out = DIST / f"kaos-{version()}-linux-{arch()}"
    (DIST / "kaos").replace(out)
    out.chmod(0o755)
    return out


def main() -> int:
    DIST.mkdir(exist_ok=True)
    stamped = stamp_build()
    try:
        built = {"darwin": macos, "win32": windows}.get(sys.platform, linux)()
    finally:
        stamped.unlink(missing_ok=True)         # a checkout asks git, never a stale file
    print(f"\nbuilt: {built}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
