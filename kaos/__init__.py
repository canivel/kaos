"""KAOS — Kernel for Agent Orchestration & Sandboxing."""

__version__ = "3.14.5"

import sys

if getattr(sys, "frozen", False) and hasattr(sys, "_kaos_desk_launch"):
    import json
    from pathlib import Path
    from kaos import _updates

    try:
        _updates.RUNTIME = json.loads(Path(__file__).with_name("_build.json").read_bytes())["runtime"]
        __version__ = _updates.activate(__version__, sys._kaos_desk_launch, __path__)
    except (OSError, ValueError, KeyError):
        pass

from kaos.core import Kaos  # noqa: E402

__all__ = ["Kaos"]
