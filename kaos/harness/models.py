"""Models for the KAOS agent, found without any configuration.

The KAOS agent is KAOS's own loop (``NativeBackend``): KAOS's tools, sandbox
and permissions, with a model doing the thinking. With a ``models:`` section
in kaos.yaml it uses exactly those. Without one, this module builds a router
from what is already on the machine, so the KAOS agent works on first run:

- the Claude Code CLI, if installed — the ``claude_code`` provider runs
  ``claude --print`` as its own process, which keeps its own login. KAOS still
  never reads a credential.
- ``ANTHROPIC_API_KEY`` in the environment — the raw-httpx Anthropic provider.

Nothing here adds a provider; it only chooses among the existing ones.
"""

from __future__ import annotations

import os
import shutil

_SUBSCRIPTION_CONTEXT = 200_000


def _claude_cli() -> str | None:
    return os.environ.get("CLAUDE_EXECUTABLE") or shutil.which("claude")


def auto_models() -> dict:
    """ModelConfig by name for models usable right now with zero config."""
    from kaos.router.gepa import ModelConfig
    models: dict = {}
    if _claude_cli():
        # a model step is a whole CLI run; give it room
        for name, alias in (("claude-sonnet", "sonnet"), ("claude-opus", "opus")):
            models[name] = ModelConfig(name=name, provider="claude_code", model_id=alias,
                                       max_context=_SUBSCRIPTION_CONTEXT, timeout=900.0,
                                       idle_timeout=240.0)
    if os.environ.get("ANTHROPIC_API_KEY"):
        models["claude-api"] = ModelConfig(
            name="claude-api", provider="anthropic", model_id="claude-sonnet-5-5",
            api_key_env="ANTHROPIC_API_KEY", max_context=_SUBSCRIPTION_CONTEXT, timeout=600.0)
    return models


def describe(config: dict | None = None) -> list[dict]:
    """What the KAOS agent can run on: ``[{name, label, source}]``, default first."""
    configured = (config or {}).get("models") or {}
    if configured:
        return [{"name": n, "label": n, "source": "kaos.yaml"} for n in configured]
    labels = {"claude-sonnet": ("Claude Sonnet", "your Claude Code login"),
              "claude-opus": ("Claude Opus", "your Claude Code login"),
              "claude-api": ("Claude Sonnet (API)", "ANTHROPIC_API_KEY")}
    return [{"name": n, "label": labels[n][0], "source": labels[n][1]} for n in auto_models()]


def router_for(config: dict | None = None):
    """A model router for the KAOS agent, or None when nothing is available."""
    config = config or {}
    from kaos.router.gepa import GEPARouter
    if config.get("_path") and config.get("models"):
        return GEPARouter.from_config(config["_path"])
    models = auto_models()
    return GEPARouter(models=models, max_retries=2) if models else None
