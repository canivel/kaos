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

Model names are ``<family>:<id>`` (``claude:claude-opus-5-6``,
``codex:gpt-6.1-sol``, ``gemini:gemini-2.5-pro``). Any id can be asked for, not
only the listed ones; the vendor's aliases (``claude:opus``) work too.

The Claude list is pinned to exact versions so the label says what will run;
update ``CLAUDE_MODELS`` when a new one ships. Codex and Gemini are read from
what their own programs report, so those lists stay current by themselves.
"""

from __future__ import annotations

import json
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

# (id, label, note) — the first is the default
CLAUDE_MODELS = [
    ("claude-sonnet-5-6", "Sonnet 5.6", "balanced: the default"),
    ("claude-opus-5-6", "Opus 5.6", "stronger, uses your plan faster"),
    ("claude-fable-5-2", "Fable 5.2", "most capable, uses your plan fastest"),
    ("claude-haiku-5-5", "Haiku 5.5", "fastest and lightest"),
]
# what earlier versions of the app saved
ALIASES = {"claude:sonnet": "claude:claude-sonnet-5-6", "claude:opus": "claude:claude-opus-5-6",
           "claude:haiku": "claude:claude-haiku-5-5", "claude:fable": "claude:claude-fable-5-2",
           "claude:claude-sonnet-5-5": "claude:claude-sonnet-5-6",
           "claude:claude-opus-5-5": "claude:claude-opus-5-6"}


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


def _codex_models() -> list[dict]:
    """The models the Codex CLI last listed for this account, best first:
    ``[{id, label, note}]``. Read from its model cache (a list of names, not a
    credential); empty when there is none."""
    try:
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        data = json.loads((home / "models_cache.json").read_text())
        rows = [m for m in data.get("models") or []
                if isinstance(m, dict) and m.get("visibility") == "list"
                and re.fullmatch(r"[A-Za-z0-9._\-]{1,80}", str(m.get("slug") or ""))]
        rows.sort(key=lambda m: m.get("priority") if isinstance(m.get("priority"), int) else 999)
        return [{"id": m["slug"], "label": str(m.get("display_name") or m["slug"])[:60],
                 "note": str(m.get("description") or "")[:140]} for m in rows[:4]]
    except Exception:  # noqa: BLE001
        return []


def _gemini_models() -> list[str]:
    """Ask the Gemini CLI which models it offers (once per process)."""
    global _gemini_cache
    if _gemini_cache is None:
        found: list[str] = []
        try:
            from kaos.harness import hostos
            out = subprocess.run(hostos.resolve_argv(["gemini", "--list-models"]),
                                 capture_output=True, text=True,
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
    """Zero-config choices: ``[{name, family, label, note, source}]``, default first."""
    out: list[dict] = []

    def add(family: str, mid: str, label: str, note: str = "") -> None:
        out.append({"name": f"{family}:{mid}", "family": family, "label": label,
                    "note": note, "source": _SOURCE[family]})
    fams = families()
    if "claude" in fams:
        for mid, label, note in CLAUDE_MODELS:
            add("claude", mid, label, note)
    if "codex" in fams:
        d = _codex_default()
        listed = _codex_models()
        for m in listed:
            add("codex", m["id"], m["label"],
                ("your Codex default. " if m["id"] == d else "") + m["note"])
        if not listed:
            add("codex", "default", f"Codex default ({d})" if d else "Codex default model",
                "whatever your Codex CLI is set to")
    if "gemini" in fams:
        for m in _gemini_models():
            add("gemini", m, "Gemini auto" if m == "auto" else m,
                "the Gemini CLI picks the model" if m == "auto" else "")
    if os.environ.get("ANTHROPIC_API_KEY"):
        out.append({"name": "claude-api", "family": "claude-api", "note": "billed to the key",
                    "label": "Sonnet 5.6 (API key)", "source": _SOURCE["claude-api"]})
    return out


def missing_families() -> list[dict]:
    """Vendors the KAOS agent could think with if they were signed in here."""
    have = families()
    return [{"family": f, "label": _FAMILY_LABEL[f]} for f in _PROVIDER if f not in have]


def model_config(name: str):
    """A ModelConfig for ``<family>:<id>`` (any id) or ``claude-api``; None if
    the name is not one of ours or its family is not available here."""
    from kaos.router.gepa import ModelConfig
    if name == "claude-api":
        if not os.environ.get("ANTHROPIC_API_KEY"):
            return None
        return ModelConfig(name=name, provider="anthropic", model_id="claude-sonnet-5-6",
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
        return [{"name": n, "family": "kaos.yaml", "label": n, "note": "", "source": "kaos.yaml"}
                for n in configured]
    return catalog()


def custom_families(config: dict | None = None) -> list[dict]:
    """Families that accept a typed model id (none when kaos.yaml decides)."""
    if (config or {}).get("models"):
        return []
    return [{"family": f, "label": _FAMILY_LABEL[f], "source": _SOURCE[f]} for f in families()]


# ── the person's order ───────────────────────────────────────────────
#
# The KAOS agent thinks with the first model in the order. When that model
# hits its limit or keeps failing, the router carries on with the next one and
# comes back to the first when its limit has reset. The order is a plain list
# of model names in KAOS_HOME/models.json: a preference, never a credential.

MAX_ORDER = 8


def _order_path() -> Path:
    return Path(os.environ.get("KAOS_HOME") or Path.home() / ".kaos") / "models.json"


def saved_order() -> list[str]:
    """The order the person chose, exactly as saved (may name models that are
    not available right now). Empty when they never chose."""
    try:
        data = json.loads(_order_path().read_text())
        names = data.get("order") if isinstance(data, dict) else None
        return [ALIASES.get(n, n) for n in names if isinstance(n, str)][:MAX_ORDER] \
            if isinstance(names, list) else []
    except (OSError, ValueError):
        return []


def default_order(items: list[dict] | None = None) -> list[str]:
    """One model per sign-in, best default first: what KAOS uses until the
    person chooses."""
    seen: set[str] = set()
    out = []
    for item in catalog() if items is None else items:
        if item["family"] not in seen:
            seen.add(item["family"])
            out.append(item["name"])
    return out


def order(config: dict | None = None) -> list[str]:
    """The models to use, in order, limited to those available here."""
    if (config or {}).get("models"):
        names = list(config["models"])
        wanted = ((config.get("router") or {}).get("order")
                  or (config.get("harness") or {}).get("models") or [])
        first = [n for n in wanted if n in names]
        return first or names[:1]
    out = [n for n in saved_order() if model_config(n) is not None]
    return out or default_order()


def set_order(names: list[str]) -> list[str]:
    """Save the person's order. Unknown or unavailable names are refused, so a
    typo is caught now instead of at the first limit."""
    clean: list[str] = []
    for n in names:
        n = ALIASES.get(str(n).strip(), str(n).strip())
        if not n or n in clean:
            continue
        if model_config(n) is None:
            raise ValueError(f"'{n}' is not a model available on this machine. "
                             "Run `kaos models` to see the choices.")
        clean.append(n)
    if not clean:
        raise ValueError("choose at least one model")
    path = _order_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"order": clean[:MAX_ORDER]}, indent=1))
    os.replace(tmp, path)
    return clean[:MAX_ORDER]


def needs_choice(config: dict | None = None) -> bool:
    """True when there is something to choose and the person has not chosen."""
    if (config or {}).get("models") or saved_order():
        return False
    return len(catalog()) > 1


def label(name: str) -> str:
    """A short name for a model: ``Sonnet 5.6``, ``gpt-6.1-sol``."""
    for mid, text, _ in CLAUDE_MODELS:
        if name == f"claude:{mid}":
            return text
    return name.partition(":")[2] or name


def choices(config: dict | None = None) -> dict:
    """Everything a picker needs: the models here, the order in use, and
    whether the person chose it."""
    items = describe(config)
    current = order(config)
    for item in items:
        item["position"] = current.index(item["name"]) + 1 if item["name"] in current else 0
    # the models in use first, in their order; the rest as listed
    items = sorted(items, key=lambda m: m["position"] or 99)
    return {"models": items, "order": current,
            "chosen": bool(saved_order()) or bool((config or {}).get("models")),
            "editable": not (config or {}).get("models"),
            "signed_out": [] if (config or {}).get("models") else missing_families()}


def router_for(config: dict | None = None, want: str | None = None):
    """A model router for the KAOS agent, or None when nothing is available.
    ``want`` adds one model by name even if it is not in the listed choices."""
    config = config or {}
    from kaos.router.gepa import DEFAULT_HEAL_BUDGET, GEPARouter
    if config.get("_path") and config.get("models"):
        router = GEPARouter.from_config(config["_path"])
        wanted = (config.get("router") or {}).get("order") \
            or (config.get("harness") or {}).get("models")
        if wanted:
            router.order = [n for n in wanted if n in router.models]
        return router
    models = {}
    for name in [i["name"] for i in catalog()] + saved_order() + ([want] if want else []):
        if name not in models:
            cfg = model_config(name)
            if cfg is not None:
                models[name] = cfg
    if not models:
        return None
    router = GEPARouter(models=models, max_retries=2, heal_budget=DEFAULT_HEAL_BUDGET)
    router.order = [n for n in order(config) if n in models]
    return router
