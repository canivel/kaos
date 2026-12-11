"""Which build of KAOS this is: the version and the commit it was made from.

Every build of a release shares one version number, so the commit is what
tells a person whether the copy they are running has a change. A packaged
program carries it in ``kaos/_build.json`` (written by ``packaging/build.py``);
a checkout asks git. Neither holds anything about the machine or the account.
"""

from __future__ import annotations

import json
import subprocess
from functools import lru_cache
from pathlib import Path

from kaos import __version__

_HERE = Path(__file__).resolve().parent
BUILD_FILE = _HERE / "_build.json"


def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", "-C", str(_HERE.parent), *args], capture_output=True,
                              text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def from_checkout() -> dict:
    """The commit of the checkout this code runs from; empty when it is not one."""
    if not (_HERE.parent / ".git").exists():
        return {}
    commit = _git("rev-parse", "--short", "HEAD")
    if not commit:
        return {}
    return {"commit": commit, "date": _git("log", "-1", "--format=%cs"),
            "changed": bool(_git("status", "--porcelain", "--untracked-files=no"))}


@lru_cache(maxsize=1)
def info() -> dict:
    """{"version", "commit", "date", "changed", "packaged"}; commit may be ""."""
    found: dict = {}
    packaged = False
    try:
        data = json.loads(BUILD_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("commit"):
            found, packaged = data, True
    except (OSError, ValueError):
        pass
    if not found:
        found = from_checkout()
    return {"version": __version__, "commit": str(found.get("commit") or "")[:12],
            "date": str(found.get("date") or "")[:10], "changed": bool(found.get("changed")),
            "packaged": packaged}


def stamp() -> str:
    """One line for a person: ``3.0.0 · 1318489 · 2026-12-11``."""
    i = info()
    parts = [i["version"]]
    if i["commit"]:
        parts.append(i["commit"] + (" + local changes" if i["changed"] else ""))
    if i["date"]:
        parts.append(i["date"])
    return " · ".join(parts)
