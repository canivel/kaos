"""Verify signed application updates before importing any updated module.

This module, the package initializer and the native interpreter stay in the
installer. An update is a 64-byte Ed25519 signature followed by a ZIP.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import zipfile

PUBLIC_KEY = bytes.fromhex("941b511ef9d8092b34cf8731d2dfb2c8fba786c4ad9b361133ad746d9af3f2f5")
DOMAIN = b"Kaos Desktop update v1\x00"
LIMIT = 12 * 1024 * 1024
RUNTIME = ""
_trial = None
_temp = None


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}", value):
        raise ValueError("Expected a stable desktop version.")
    return tuple(map(int, value.split(".")))


def directory():
    return Path(os.environ.get("KAOS_HOME") or Path.home() / ".kaos") / "updates" / RUNTIME


def verify(blob, expected=None, destination=None):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    if len(blob) <= 64 or len(blob) > LIMIT:
        raise ValueError("Invalid package size.")
    payload = blob[64:]
    try:
        Ed25519PublicKey.from_public_bytes(PUBLIC_KEY).verify(blob[:64], DOMAIN + payload)
    except InvalidSignature as exc:
        raise ValueError("Invalid update signature.") from exc
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        files = z.infolist()
        names = {f.filename.casefold() for f in files}
        if (len(files) != len(names) or len(files) > 1500
                or sum(f.file_size for f in files) > 32 * 1024 * 1024
                or not {"_build.json", "core.py", "ui/static/desk.html", "cli/main.py"} <= names):
            raise ValueError("Invalid update contents.")
        meta = json.loads(z.read("_build.json"))
        number = meta["version"]
        version(number)
        if not RUNTIME or meta["runtime"] != RUNTIME or (expected and number != expected):
            raise ValueError("Update does not match this release or runtime.")
        for f in files:
            name = f.filename
            if (not re.fullmatch(r"(?:[\w-]+/)*[\w-]+\.[\w]+", name, re.ASCII)
                    or name in {"__init__.py", "_updates.py"}
                    or not (name.endswith(".py") or name == "_build.json"
                            or name.startswith("ui/static/"))):
                raise ValueError("Invalid application path.")
            if destination:
                path = destination / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(z.read(f))
        return number


def atomic(path, blob):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read(path):
    with path.open("rb") as f:
        return f.read(LIMIT + 1)


def installed(name):
    try:
        return verify(read(directory() / name))
    except Exception:
        return None


def activate(base, desktop, package_path):
    """Use a pending update for one Desk launch. A crash leaves active intact."""
    global _trial, _temp
    root = directory()
    if not RUNTIME or not root.is_dir():
        return base
    active = installed("active")
    minimum = max(version(base), version(active or base))
    for slot in (["pending", "active"] if desktop else ["active"]):
        try:
            blob = read(root / slot)
            tmp = tempfile.TemporaryDirectory(prefix="kaos-app-", ignore_cleanup_errors=True)
            number = verify(blob, destination=Path(tmp.name))
            if version(number) <= version(base) or version(number) < minimum:
                tmp.cleanup()
                continue
            if slot == "pending":
                # A failed trial is never started automatically a second time.
                atomic(root / "attempted", number.encode())
                (root / "pending").unlink()
                _trial = (number, blob)
            _temp = tmp
            package_path[:] = [tmp.name]
            sys.dont_write_bytecode = True
            return number
        except Exception:
            continue
    return base


def confirm():
    """Called after Desk's interface has initialized."""
    global _trial
    if _trial:
        number, blob = _trial
        if version(number) > version(installed("active") or "0.0.0"):
            atomic(directory() / "active", blob)
        (directory() / "attempted").unlink(missing_ok=True)
        _trial = None
