"""Every extra that leads to the built-in KAOS agent installs what it needs."""
import importlib
import re
import sys
import tomllib
from pathlib import Path

import pytest

from kaos._extras import MissingExtraError

EXTRAS = tomllib.loads((Path(__file__).parent.parent / "pyproject.toml").read_text())[
    "project"]["optional-dependencies"]


def resolved(extra: str, seen=None) -> set[str]:
    """Package names an extra pulls in, following kaos-harness[...] references."""
    seen = seen if seen is not None else set()
    out: set[str] = set()
    for req in EXTRAS[extra]:
        m = re.fullmatch(r"kaos-harness\[([^\]]+)\]", req.strip())
        if m:
            for sub in (x.strip() for x in m.group(1).split(",")):
                if sub not in seen:
                    seen.add(sub)
                    out |= resolved(sub, seen)
        else:
            out.add(re.split(r"[<>=!~\[; ]", req.strip(), maxsplit=1)[0].lower())
    return out


def test_extras_that_open_the_builtin_agent_bring_its_model_client():
    # kaos chat (ui) and kaos app (desktop) default to the KAOS agent, whose
    # model providers import httpx through kaos._extras.require
    for extra in ("ui", "desktop", "all") + (("harness",) if "harness" in EXTRAS else ()):
        assert "httpx" in resolved(extra), extra
    assert {"textual", "starlette", "uvicorn", "pywebview"} <= resolved("desktop")


def test_no_banned_dependency_in_any_extra():
    for extra in EXTRAS:
        assert not {"litellm", "openai"} & resolved(extra), extra


def test_a_missing_model_client_names_the_install_line(monkeypatch):
    monkeypatch.setitem(sys.modules, "httpx", None)
    monkeypatch.delitem(sys.modules, "kaos.router.providers", raising=False)
    with pytest.raises(MissingExtraError, match=r"pip install 'kaos-harness\[router\]'"):
        importlib.import_module("kaos.router.providers")
