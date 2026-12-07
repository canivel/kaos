"""Models for the KAOS agent, found without any configuration.

The KAOS agent is KAOS's own loop (``NativeBackend``): KAOS's tools, sandbox
and permissions, with a model doing the thinking. With a ``models:`` section
in kaos.yaml it uses exactly those. Without one, this module offers what is
already on the machine, so the KAOS agent works on first run and the person
chooses which model it thinks with:

- **Claude** through the Claude Code login (``claude_code`` provider)
- **Codex** through the Codex CLI login (``codex_cli`` provider)
- **Gemini** through the Gemini CLI login (``gemini_cli`` provider)
- **Claude** through ``ANTHROPIC_API_KEY`` (raw-httpx Anthropic provider)

Each vendor's program runs as its own process and keeps its own login; KAOS
only checks that a login *file exists*, never reads it.

Model names are ``<family>:<id>`` (``claude:opus``, ``codex:default``,
``gemini:gemini-2.5-pro``). Any id can be asked for, not only the listed ones.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

_CONTEXT = {"claude": 200_000, "codex": 200_000, "gemini": 1_000_000, "claude-api": 200_000}
_PROVIDER = {"claude": "claude_code", "codex": "codex_cli", "gemini": "gemini_cli"}
_SOURCE = {"claude": "your Claude Code login", "codex": "your Codex login",
           "gemini": "your Gemini login", "claude-api": "ANTHROPIC_API_KEY"}
_FAMILY_LABEL = {"claude": "Claude", "codex": "Codex", "gemini": "Gemini"}
_gemini_cache: list[str] | None = None


def _claude_cli() -> str | None:
    return os.environ.get("CLAUDE_EXECUTABLE") or shutil.which("claude")


def _codex_ready() -> bool:
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    return bool(shutil.which("codex")) and ((home / "auth.json").exists()
                                            or bool(os.environ.get("OPENAI_API_KEY")))


def _gemini_ready() -> bool:
    home = Path.home() / ".gemini"
    return bool(shutil.which("gemini")) and (
        (home / "oauth_creds.json").exists() or bool(os.environ.get("GEMINI_API_KEY"))
        or bool(os.environ.get("GOOGLE_API_KEY")))


def _codex_default() -> str:
    """The model named in the user's Codex config (a setting, not a credential)."""
    try:
        import tomllib
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        with open(home / "config.toml", "rb") as f:
            return str(tomllib.load(f).get("model") or "")
    except Exception:  # noqa: BLE001
        return ""


def _gemini_models() -> list[str]:
    """Ask the Gemini CLI which models it offers (once per process)."""
    global _gemini_cache
    if _gemini_cache is None:
        found: list[str] = []
        try:
            out = subprocess.run(["gemini", "--list-models"], capture_output=True, text=True,
                                 timeout=25, stdin=subprocess.DEVNULL).stdout
            found = [m for m in re.findall(r"^([A-Za-z0-9._-]+) \(", out, flags=re.M)]
        except Exception:  # noqa: BLE001
            pass
        _gemini_cache = found or ["auto"]
    return _gemini_cache


def families() -> list[str]:
    out = []
    if _claude_cli():
        out.append("claude")
    if _codex_ready():
        out.append("codex")
    if _gemini_ready():
        out.append("gemini")
    return out


def catalog() -> list[dict]:
    """Zero-config choices: ``[{name, family, label, source}]``, default first."""
    out: list[dict] = []

    def add(family: str, mid: str, label: str) -> None:
        out.append({"name": f"{family}:{mid}", "family": family, "label": label,
                    "source": _SOURCE[family]})
    fams = families()
    if "claude" in fams:
        add("claude", "sonnet", "Claude Sonnet")
        add("claude", "opus", "Claude Opus")
        add("claude", "haiku", "Claude Haiku")
    if "codex" in fams:
        d = _codex_default()
        add("codex", "default", f"Codex default ({d})" if d else "Codex default model")
    if "gemini" in fams:
        for m in _gemini_models():
            add("gemini", m, "Gemini auto" if m == "auto" else m)
    if os.environ.get("ANTHROPIC_API_KEY"):
        out.append({"name": "claude-api", "family": "claude-api",
                    "label": "Claude Sonnet (API key)", "source": _SOURCE["claude-api"]})
    return out


def model_config(name: str):
    """A ModelConfig for ``<family>:<id>`` (any id) or ``claude-api``; None if
    the name is not one of ours or its family is not available here."""
    from kaos.router.gepa import ModelConfig
    if name == "claude-api":
        if not os.environ.get("ANTHROPIC_API_KEY"):
            return None
        return ModelConfig(name=name, provider="anthropic", model_id="claude-sonnet-5-5",
                           api_key_env="ANTHROPIC_API_KEY", max_context=_CONTEXT[name],
                           timeout=600.0)
    family, _, mid = name.partition(":")
    if family not in _PROVIDER or not mid or family not in families() \
            or not re.fullmatch(r"[A-Za-z0-9._\-\[\]/]{1,80}", mid):
        return None
    # a model step is a whole CLI run; give it room
    return ModelConfig(name=name, provider=_PROVIDER[family], model_id=mid,
                       max_context=_CONTEXT[family], timeout=900.0, idle_timeout=240.0)


def describe(config: dict | None = None) -> list[dict]:
    """What the KAOS agent can think with, default first."""
    configured = (config or {}).get("models") or {}
    if configured:
        return [{"name": n, "family": "kaos.yaml", "label": n, "source": "kaos.yaml"}
                for n in configured]
    return catalog()


def custom_families(config: dict | None = None) -> list[dict]:
    """Families that accept a typed model id (none when kaos.yaml decides)."""
    if (config or {}).get("models"):
        return []
    return [{"family": f, "label": _FAMILY_LABEL[f], "source": _SOURCE[f]} for f in families()]


def router_for(config: dict | None = None, want: str | None = None):
    """A model router for the KAOS agent, or None when nothing is available.
    ``want`` adds one model by name even if it is not in the listed choices."""
    config = config or {}
    from kaos.router.gepa import GEPARouter
    if config.get("_path") and config.get("models"):
        return GEPARouter.from_config(config["_path"])
    models = {}
    for item in catalog():
        cfg = model_config(item["name"])
        if cfg is not None:
            models[item["name"]] = cfg
    if want and want not in models:
        cfg = model_config(want)
        if cfg is not None:
            models[want] = cfg
    return GEPARouter(models=models, max_retries=2) if models else None
