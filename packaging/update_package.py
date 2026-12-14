"""Create the signed, platform-independent application asset for a clean release."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def runtime_id():
    # Normalize the app version and Git's Windows line endings. Changes to
    # bundled dependencies, launcher or signing key require a new installer.
    h = hashlib.sha256()
    for name in ("uv.lock", "kaos/__init__.py", "kaos/_updates.py", "packaging/entry.py",
                 "packaging/kaos.spec", "packaging/prepare_voice.py"):
        src = (ROOT / name).read_text(encoding="utf-8")
        src = re.sub(r'(name = "kaos-harness"\nversion = |__version__ = )"[\d.]+"', r'\1""', src)
        h.update(name.encode() + b"\0" + src.encode())
    return h.hexdigest()[:20]


def package(key, version, commit, date):
    from kaos import _updates
    if key.public_key().public_bytes_raw() != _updates.PUBLIC_KEY:
        raise ValueError("Signing key does not match the application.")
    metadata = dict(version=version, runtime=runtime_id(), commit=commit, date=date)
    stream = io.BytesIO()
    files = subprocess.check_output(["git", "ls-files", "kaos"], cwd=ROOT, text=True)
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr("_build.json", json.dumps(metadata))
        for path in files.splitlines():
            if path not in ("kaos/__init__.py", "kaos/_updates.py"):
                z.write(ROOT / path, path.removeprefix("kaos/"))
    data = stream.getvalue()
    blob = key.sign(_updates.DOMAIN + data) + data
    _updates.RUNTIME = metadata["runtime"]
    _updates.verify(blob, version)
    return blob


if __name__ == "__main__":
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    sys.path.insert(0, str(ROOT))
    from kaos import __version__, buildinfo
    info = buildinfo.from_checkout()
    if not info or info["changed"] or subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT):
        raise SystemExit("Sign only a clean checkout.")
    path = Path.home() / ".config/kaos-release/desktop.ed25519"
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise SystemExit("Owner-only signing key required.")
    key = Ed25519PrivateKey.from_private_bytes(path.read_bytes())
    data = package(key, __version__, info["commit"], info["date"])
    out = ROOT / "dist" / f"Kaos-{__version__}-{runtime_id()}.kupdate"
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(data)
    print(out)
