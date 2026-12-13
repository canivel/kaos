"""GEPA Router — Generalized Execution Planning & Allocation.

Routes agent requests to the optimal model based on task complexity,
context length, and available compute.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
from dataclasses import dataclass, field

import yaml

from kaos.ccr.runner import ModelResponse, ToolCall
from kaos.router.classifier import HeuristicClassifier, LLMClassifier
from kaos.router.context import ContextCompressor
from kaos.router.providers import LLMProvider, ProposerStalled, create_provider
from kaos.router.resilience import (
    Failure, Health, ModelCallError, classify, describe,
)
from kaos.router.vllm_client import VLLMClient

# Seconds a call may wait out a limit / overload / network blip by default.
DEFAULT_HEAL_BUDGET = 300.0
# With an order of models: the longest wait worth taking before moving to the
# next model, and how long a model rests when its failure did not say.
QUICK_WAIT = 10.0
LIMIT_REST = 300.0
BLIP_REST = 60.0
AUTH_REST = 600.0        # a refused sign-in or an unknown model id: fix needed

logger = logging.getLogger(__name__)


@dataclass
class ModelConfig:
    """Configuration for a model backend.

    Supports three provider types:
      - local: vLLM/ollama/llama.cpp (default, uses vllm_endpoint)
      - openai: OpenAI API or any OpenAI-compatible cloud endpoint
      - anthropic: Anthropic Claude API
    """

    name: str
    vllm_endpoint: str = ""
    max_context: int = 32768
    use_for: list[str] = field(default_factory=list)
    provider: str = "local"  # "local" | "openai" | "anthropic"
    model_id: str = ""  # API model ID (e.g. "gpt-4o", "claude-sonnet-4-20250514")
    api_key_env: str = ""  # env var name for API key (e.g. "OPENAI_API_KEY")
    timeout: float = 300.0  # per-call WALL timeout seconds (hard kill)
    idle_timeout: float = 60.0  # streaming providers: no-new-output stall threshold
    # The most a reply may be, in tokens. 0 keeps the built-in 4,096, which is
    # small for models that think before they answer: a reply cut there ends
    # the work early. Set it per model in kaos.yaml (``max_output_tokens``) to
    # what the provider allows; a value above the provider's own cap is an
    # error at the provider, which is why the default is not raised blindly.
    max_output_tokens: int = 0
    # claude_code only: keep one CLI conversation per conversation and continue
    # it, so the earlier part is read from the service's cache. Off by default.
    reuse_session: bool = False
    # Optional OpenAI-compatible server extension (e.g. local MLX).
    repetition_penalty: float | None = None

    def __post_init__(self):
        if self.repetition_penalty is not None:
            import math
            if (self.provider not in ("openai", "local") or isinstance(self.repetition_penalty, bool)
                    or not isinstance(self.repetition_penalty, (float, int))
                    or not math.isfinite(self.repetition_penalty) or self.repetition_penalty <= 0):
                raise ValueError("repetition_penalty requires a positive finite number and local or openai provider")


def _plugin_providers() -> dict:
    """Names of providers registered by installed kaos plugins (lazy, safe)."""
    try:
        from kaos.plugins import get_registry
        return get_registry().providers
    except Exception:  # plugin discovery must never break router construction
        return {}


class _NoHealth:
    """Ledger stand-in when healing is off: remembers nothing, writes nothing."""

    def cooldown(self, model, **kw):
        return 0.0

    def failed(self, *a, **kw):
        pass

    def healed(self, *a, **kw):
        pass


class GEPARouter:
    """
    Intelligent request routing based on task complexity.

    Uses an LLM classifier (calling local vLLM via raw httpx) to classify
    task complexity and route to the optimal model. Falls back to heuristic
    classification when no classifier model is configured.

    No openai SDK. No litellm. No dspy. Just httpx to your local vLLM.
    """

    def __init__(
        self,
        models: dict[str, ModelConfig],
        routing_table: dict[str, str] | None = None,
        classifier_model: str | None = None,
        fallback_model: str | None = None,
        context_compression: bool = True,
        max_retries: int = 1,
        heal_budget: float = 0.0,
    ):
        self.models = models
        # Seconds one call may spend waiting out a rate limit, an overloaded
        # service or a network blip before the normal retry/fallback policy
        # takes over. 0 turns healing off. `from_config` defaults it on.
        self.heal_budget = float(heal_budget or 0.0)
        # The ledger is only read and written while healing is on.
        self.health = Health() if self.heal_budget else _NoHealth()
        # Called with a dict when the router waits and retries, so a client
        # can show "model is rate-limited, retrying in 20s".
        self.on_retry = None
        # The person's order of models (kaos.harness.models). The first is
        # used for every call; the next takes over while an earlier one is
        # limited or failing. Empty means classify-and-route as before.
        self.order: list[str] = []
        self.fallback_model = fallback_model or next(iter(models))
        self.max_retries = max_retries
        self.context_compression = context_compression
        self.compressor = ContextCompressor()
        # Exponential backoff base between retries of the SAME client
        # (0.5s, 1s, 2s, ...). Tests set 0 for speed.
        self.retry_backoff = 0.5
        # Router-level absolute wall over each call = cfg.timeout + margin.
        # httpx read timeouts are between-bytes, so a slow-drip server never
        # trips them; this ceiling is the safety net. The margin gives
        # providers with their own wall (claude_code, agent_sdk) room to fire
        # first with their richer error taxonomy.
        self.wall_margin = 30.0

        # Routing table: complexity -> model name
        self.routing_table = routing_table or self._build_routing_table()

        # Initialize provider clients — one per model
        self.clients: dict[str, VLLMClient | LLMProvider] = {}
        for name, cfg in models.items():
            if cfg.provider in ("openai", "anthropic"):
                self.clients[name] = create_provider(
                    cfg.provider,
                    api_key_env=cfg.api_key_env,
                    endpoint=cfg.vllm_endpoint or None,
                    repetition_penalty=cfg.repetition_penalty,
                    timeout=cfg.timeout,
                )
            elif cfg.provider in ("claude_code", "agent_sdk", "codex_cli", "gemini_cli"):
                self.clients[name] = create_provider(
                    cfg.provider,
                    model_id=cfg.model_id,
                    timeout=cfg.timeout,
                    idle_timeout=cfg.idle_timeout,
                    reuse_session=cfg.reuse_session,
                )
            elif cfg.provider != "local" and cfg.provider in _plugin_providers():
                # A provider contributed by an installed kaos plugin (entry-point
                # group ``kaos.plugins``). Before 2.1.2 this branch fell through
                # to the vLLM client, so ``provider: codex`` (or any plugin name)
                # in kaos.yaml silently talked to localhost:8000.
                self.clients[name] = create_provider(
                    cfg.provider,
                    model_id=cfg.model_id,
                    timeout=cfg.timeout,
                    idle_timeout=cfg.idle_timeout,
                    endpoint=cfg.vllm_endpoint or None,
                    api_key_env=cfg.api_key_env,
                )
            else:
                # Default: local vLLM/ollama endpoint
                self.clients[name] = VLLMClient(base_url=cfg.vllm_endpoint, timeout=cfg.timeout,
                                                repetition_penalty=cfg.repetition_penalty)

        # Initialize classifier: LLM if a classifier model is available, else heuristic
        if classifier_model and classifier_model in models:
            self.classifier = LLMClassifier(
                client=self.clients[classifier_model],
                model=classifier_model,
            )
            self._classifier_is_async = True
            logger.info("Using LLM classifier with model: %s", classifier_model)
        else:
            self.classifier = HeuristicClassifier()
            self._classifier_is_async = False
            logger.info("No classifier model configured, using heuristic classifier")

    def _build_routing_table(self) -> dict[str, str]:
        """Build routing table from model use_for annotations."""
        table = {}
        for name, cfg in self.models.items():
            for use in cfg.use_for:
                if use not in table:
                    table[use] = name
        for complexity in ("trivial", "moderate", "complex", "critical"):
            if complexity not in table:
                table[complexity] = self.fallback_model
        return table

    @classmethod
    def from_config(cls, config_path: str) -> GEPARouter:
        """Create a router from a YAML config file."""
        with open(config_path) as f:
            config = yaml.safe_load(f)

        models = {}
        for name, mcfg in config.get("models", {}).items():
            provider = mcfg.get("provider", "local")
            endpoint = mcfg.get("vllm_endpoint") or mcfg.get("endpoint", "")
            if provider == "local" and not endpoint:
                endpoint = "http://localhost:8000/v1"
            models[name] = ModelConfig(
                name=name,
                vllm_endpoint=endpoint,
                max_context=mcfg.get("max_context", 32768),
                use_for=mcfg.get("use_for", []),
                provider=provider,
                model_id=mcfg.get("model_id", name),
                api_key_env=mcfg.get("api_key_env", ""),
                timeout=float(mcfg.get("timeout", 300.0)),
                idle_timeout=float(mcfg.get("idle_timeout", 60.0)),
                max_output_tokens=int(mcfg.get("max_output_tokens", 0) or 0),
                reuse_session=bool(mcfg.get("reuse_session", False)),
                repetition_penalty=mcfg.get("repetition_penalty"),
            )

        router_cfg = config.get("router", {})
        return cls(
            models=models,
            classifier_model=router_cfg.get("classifier_model"),
            fallback_model=router_cfg.get("fallback_model"),
            context_compression=router_cfg.get("context_compression", True),
            max_retries=router_cfg.get("max_retries", 1),
            heal_budget=float(router_cfg.get("heal_budget", DEFAULT_HEAL_BUDGET)),
        )

    async def route(
        self,
        agent_id: str,
        messages: list[dict],
        tools: list[dict],
        config: dict,
        on_delta=None,
    ) -> ModelResponse:
        """
        Route an inference request to the optimal model.

        1. Classify task complexity (LLM or heuristic)
        2. Select model based on routing table
        3. Compress context if needed
        4. Call model via vLLM

        ``on_delta(text)`` is given the reply's text as it is generated, by
        the providers that can stream (display only: the returned response
        is the whole reply). ``on_delta(None)`` means "discard what you were
        given": the attempt that produced it failed and another attempt, or
        the next model in the order, answers from the start.
        """
        force_model = config.get("force_model")

        if force_model and force_model in self.models:
            model_name = force_model
        elif self.order:
            # One model per conversation unless it fails: no classifier call.
            model_name = self.order[0]
        else:
            task_desc = ""
            for msg in reversed(messages):
                if msg.get("role") in ("user", "system"):
                    task_desc = str(msg.get("content", ""))
                    break

            context_length = sum(len(str(m.get("content", ""))) for m in messages)
            tool_count = len(tools)

            if self._classifier_is_async:
                classification = await self.classifier.classify(
                    task_description=task_desc[:500],
                    context_length=context_length,
                    tool_count=tool_count,
                )
            else:
                classification = self.classifier.classify(
                    task_description=task_desc[:500],
                    context_length=context_length,
                    tool_count=tool_count,
                )

            logger.info(
                "Agent %s: task classified as %s (confidence: %.2f, %s)",
                agent_id,
                classification.complexity,
                classification.confidence,
                classification.reasoning,
            )
            model_name = self.routing_table.get(
                classification.complexity, self.fallback_model
            )

        model_config = self.models[model_name]

        if self.context_compression:
            max_tokens = int(model_config.max_context * 0.85)
            messages = self.compressor.compress(messages, max_tokens)

        client = self.clients[model_name]
        return await self._call_model(client, model_name, messages, tools, config,
                                      on_delta=on_delta)

    def _reply_limit(self, name: str, config: dict) -> int:
        """Tokens one reply may be: the call's own setting, else the model's
        ``max_output_tokens`` from kaos.yaml, else 4,096."""
        cfg = self.models.get(name)
        return int(config.get("max_tokens") or (cfg.max_output_tokens if cfg else 0) or 4096)

    @staticmethod
    async def _chat(client, on_delta, wall: float, **kw):
        """One provider call under its wall. With ``on_delta`` and a provider
        whose ``chat`` takes it, text is relayed as it arrives; if the call
        then fails, the receiver is told to discard it (``None``) before the
        failure is handled, so a retry or the next model starts clean."""
        if on_delta is not None:
            try:
                takes = "on_delta" in inspect.signature(client.chat).parameters
            except (TypeError, ValueError):
                takes = False
            if not takes:
                on_delta = None
        if on_delta is None:
            return await asyncio.wait_for(client.chat(**kw), timeout=wall)
        sent = False

        def relay(text) -> None:
            nonlocal sent
            if text is None:
                if not sent:
                    return
                sent = False
            elif not text:
                return
            else:
                sent = True
            try:
                on_delta(text)
            except Exception:  # noqa: BLE001 — a UI callback must not fail the call
                pass

        try:
            return await asyncio.wait_for(client.chat(on_delta=relay, **kw), timeout=wall)
        except Exception:
            relay(None)
            raise

    @staticmethod
    def _is_auth_error(e: Exception) -> bool:
        """Credential problems don't heal on retry — fail fast."""
        status = getattr(getattr(e, "response", None), "status_code", None)
        if status in (401, 403):
            return True
        s = str(e).lower()
        return any(marker in s for marker in (
            "401", "403", "unauthorized", "forbidden",
            "invalid api key", "authentication",
        ))

    async def _call_model(
        self,
        client: VLLMClient | LLMProvider,
        model_name: str,
        messages: list[dict],
        tools: list[dict],
        config: dict,
        on_delta=None,
    ) -> ModelResponse:
        """Call a model via any provider, with an honest failure policy:

        - ``ProposerStalled`` / ``TimeoutError`` re-raise UNTOUCHED. The
          meta-harness search loop's survival contract (P0 #11) depends on
          catching these types; the old blanket RuntimeError rewrap silently
          defeated that fix whenever the call went through the router.
        - Auth errors (401/403/invalid key) are never retried on the same
          client — a credential problem doesn't heal on attempt 2.
        - The fallback model is tried AFTER the primary's retries are
          exhausted, independent of max_retries. (Previously fallback lived
          inside `if attempt < max_retries - 1`, which at the shipped default
          max_retries=1 made fallback_model dead config.)
        - Each call runs under an absolute wall of cfg.timeout + wall_margin,
          because httpx read timeouts are between-bytes and a slow-drip
          server never trips them.
        - Retries of the same client back off exponentially.
        """
        candidates = [model_name]
        for name in self.order:
            if name not in candidates and name in self.clients:
                candidates.append(name)
        if not self.order and self.fallback_model and self.fallback_model != model_name \
                and self.fallback_model in self.clients:
            candidates.append(self.fallback_model)

        last_error: Exception | None = None
        failed_name = model_name
        waited = 0.0                      # seconds this call spent healing
        cooling: dict[str, float] = {}
        for idx, cand in enumerate(candidates):
            has_next = idx < len(candidates) - 1
            # With an order, the next model is better than a long wait.
            chained = bool(self.order) and has_next
            cand_client = client if cand == model_name else self.clients[cand]
            cand_cfg = self.models.get(cand)
            actual_model = cand_cfg.model_id if cand_cfg and cand_cfg.model_id else cand
            wall = (cand_cfg.timeout if cand_cfg else 300.0) + self.wall_margin
            if idx > 0:
                logger.info("Falling back to %s", cand)

            # Another session may already have found this model limited.
            cool = self.health.cooldown(cand) if self.heal_budget else 0.0
            if cool > 0:
                cooling[cand] = cool
                if self.order and cool > QUICK_WAIT:
                    if has_next:
                        self._switch(cand, candidates[idx + 1], "cooldown")
                    continue
                if waited + cool > self.heal_budget:
                    if has_next:
                        continue          # the fallback may be free
                else:
                    self._notify(cand, "cooldown", cool, 0)
                    await asyncio.sleep(cool)
                    waited += cool

            attempt = 0
            heal_step = 0
            healing_kind = None
            while attempt < max(1, self.max_retries):
                try:
                    response = await self._chat(
                        cand_client, on_delta, wall,
                        model=actual_model,
                        messages=messages,
                        temperature=config.get("temperature", 0.1),
                        max_tokens=self._reply_limit(cand, config),
                        tools=tools or None,
                        tool_choice="auto" if tools else None,
                    )
                    if healing_kind:
                        self.health.healed(cand, healing_kind, waited)
                        logger.info("%s recovered after %.0fs (%s)",
                                    cand, waited, healing_kind)
                    parsed = self._parse_response(response)
                    parsed.model = cand      # which model actually answered
                    return parsed
                except (ProposerStalled, TimeoutError):
                    # Taxonomy the caller depends on — propagate untouched.
                    # (asyncio.TimeoutError IS TimeoutError on 3.11+, so the
                    # router wall surfaces the same way a provider wall does.)
                    raise
                except Exception as e:
                    last_error = e
                    failed_name = cand
                    failure = classify(e)
                    logger.warning(
                        "Model call attempt %d/%d failed for %s (%s): %s",
                        attempt + 1, max(1, self.max_retries), cand, failure.kind, e,
                    )
                    if failure.kind == "refused" and self.order:
                        # A safeguard declined the request. That is the
                        # provider's decision: say so, and do not take the
                        # same request to another model to get around it.
                        self.health.failed(cand, failure)
                        raise ModelCallError(
                            f"Model call failed for '{cand}': {e}. "
                            + describe(failure, cand),
                            kind="refused", model=cand, waited=waited) from e
                    if self._is_auth_error(e) or failure.kind == "auth":
                        # Try the next candidate (may use different creds),
                        # but never re-drive the same client.
                        auth = Failure("auth", None, failure.detail)
                        if chained:
                            # resting it spares every later step a failed call
                            auth.kind = "auth"
                            self._rest(cand, auth, AUTH_REST)
                            cooling[cand] = AUTH_REST
                            self._switch(cand, candidates[idx + 1], "auth")
                        else:
                            self.health.failed(cand, auth)
                        break
                    if failure.kind in ("context", "bad_request", "refused"):
                        # The same request fails the same way every time.
                        if chained and failure.kind == "bad_request":
                            self._rest(cand, failure, AUTH_REST)
                            cooling[cand] = AUTH_REST
                            self._switch(cand, candidates[idx + 1], "bad_request")
                        else:
                            self.health.failed(cand, failure)
                            if chained:
                                self._switch(cand, candidates[idx + 1], failure.kind)
                        break
                    # Heal: wait out a limit / overload / network blip without
                    # spending a normal retry, while the budget lasts.
                    if failure.healable and chained:
                        # A limit means "use the next one"; a blip gets one
                        # short retry first. Either way other sessions learn
                        # to skip this model for a while.
                        wait = self.health.next_wait(cand, failure, heal_step) \
                            if self.heal_budget else 0.0
                        if failure.kind != "rate_limit" and heal_step == 0 \
                                and 0 < wait <= QUICK_WAIT:
                            self.health.failed(cand, failure, wait=wait)
                            self._notify(cand, failure.kind, wait, 1)
                            await asyncio.sleep(wait)
                            waited += wait
                            heal_step += 1
                            healing_kind = failure.kind
                            continue
                        rest = failure.retry_after or (
                            LIMIT_REST if failure.kind == "rate_limit" else BLIP_REST)
                        self.health.failed(cand, failure, wait=rest)
                        cooling[cand] = rest
                        self._switch(cand, candidates[idx + 1], failure.kind)
                        break
                    if failure.healable and self.heal_budget:
                        wait = self.health.next_wait(cand, failure, heal_step)
                        if waited + wait <= self.heal_budget:
                            self.health.failed(cand, failure, wait=wait)
                            self._notify(cand, failure.kind, wait, heal_step + 1)
                            await asyncio.sleep(wait)
                            waited += wait
                            heal_step += 1
                            healing_kind = failure.kind
                            continue
                        # Not worth waiting: let other sessions know how long.
                        self.health.failed(cand, failure,
                                           wait=failure.retry_after or 0.0)
                    else:
                        self.health.failed(cand, failure)
                    attempt += 1
                    if attempt >= max(1, self.max_retries) and chained:
                        # it keeps failing: use the next one, and give this
                        # one a short rest so the next step does not repeat it
                        self._rest(cand, failure, BLIP_REST)
                        cooling[cand] = BLIP_REST
                        self._switch(cand, candidates[idx + 1], failure.kind)
                    if attempt < max(1, self.max_retries) and self.retry_backoff:
                        await asyncio.sleep(
                            min(self.retry_backoff * (2 ** (attempt - 1)), 8.0)
                        )

        if last_error is None and cooling:
            # Every model is resting and none was called. A rest is an
            # estimate, so make one real attempt on the first choice rather
            # than refuse on a guess.
            first = candidates[0]
            cfg = self.models.get(first)
            try:
                response = await self._chat(
                    self.clients[first], on_delta,
                    (cfg.timeout if cfg else 300.0) + self.wall_margin,
                    model=cfg.model_id if cfg and cfg.model_id else first,
                    messages=messages,
                    temperature=config.get("temperature", 0.1),
                    max_tokens=self._reply_limit(first, config),
                    tools=tools or None, tool_choice="auto" if tools else None)
            except (ProposerStalled, TimeoutError):
                raise
            except Exception as e:  # noqa: BLE001
                soonest = min(cooling.values())
                raise ModelCallError(
                    "Every model in your order is resting after a limit or a failure "
                    f"({' '.join(str(e).split())[:200]}). The next one is free in about "
                    f"{max(1, round(soonest / 60))} min. `kaos models` shows the order.",
                    kind=classify(e).kind, model=first, retry_after=soonest,
                    waited=waited) from e
            self.health.healed(first, "rate_limit", 0.0)
            parsed = self._parse_response(response)
            parsed.model = first
            return parsed
        # Build an actionable error message
        failure = classify(last_error) if last_error else Failure("unknown")
        if last_error is not None and self._is_auth_error(last_error):
            failure.kind = "auth"
        err_str = str(last_error)
        hint = ""
        if "Connection" in err_str or "refused" in err_str.lower():
            model_cfg = self.models.get(failed_name)
            endpoint = model_cfg.vllm_endpoint if model_cfg else "unknown"
            hint = f" Is the model server running at {endpoint}?"
        elif failure.kind == "auth":
            hint = " Check the API key env var in kaos.yaml (api_key_env)."
        elif "timeout" in err_str.lower():
            hint = " Try increasing the timeout in kaos.yaml."
        advice = describe(failure, failed_name)
        if advice:
            hint += " " + advice
        if waited:
            hint += f" KAOS waited {waited:.0f}s and retried before giving up."
        raise ModelCallError(
            f"Model call failed for '{failed_name}': {last_error}.{hint}",
            kind=failure.kind, model=failed_name,
            retry_after=failure.retry_after, waited=waited,
        )

    def _rest(self, model: str, failure: Failure, seconds: float) -> None:
        """Record a failure and keep every session off this model for a while,
        whatever kind of failure it was."""
        self.health.failed(model, failure)
        rest = getattr(self.health, "rest", None)
        if rest is not None:
            rest(model, seconds)

    def _switch(self, model: str, to: str, why: str) -> None:
        logger.warning("%s: %s — continuing with %s", model, why, to)
        if self.on_retry is None:
            return
        try:
            self.on_retry({"model": model, "kind": "switch", "to": to, "why": why,
                           "wait": 0, "retry": 0})
        except Exception:  # noqa: BLE001 — a UI callback must not fail the call
            pass

    def _notify(self, model: str, kind: str, wait: float, step: int) -> None:
        logger.warning("%s: %s — waiting %.0fs before retry %d", model, kind, wait, step)
        if self.on_retry is None:
            return
        try:
            self.on_retry({"model": model, "kind": kind, "wait": round(wait, 1),
                           "retry": step})
        except Exception:  # noqa: BLE001 — a UI callback must not fail the call
            pass

    @staticmethod
    def _parse_response(response) -> ModelResponse:
        """Parse a ChatCompletion into a ModelResponse."""
        choice = response.choices[0]
        message = choice.message

        tool_calls = []
        if message.tool_calls:
            for tc in message.tool_calls:
                raw_args = tc["function"]["arguments"]
                if isinstance(raw_args, dict):
                    parsed_args = raw_args
                else:
                    try:
                        parsed_args = json.loads(raw_args)
                    except (json.JSONDecodeError, TypeError):
                        # Models occasionally emit malformed JSON args. Don't
                        # crash routing — surface the raw text so the tool
                        # layer (or a future action-realization gate) can
                        # decide what to do with it.
                        parsed_args = {"raw": raw_args}
                tool_calls.append(
                    ToolCall(
                        id=tc["id"],
                        name=tc["function"]["name"],
                        input=parsed_args,
                    )
                )

        stop_reason = "end_turn"
        if choice.finish_reason == "tool_calls":
            stop_reason = "tool_use"
        elif choice.finish_reason == "length":
            stop_reason = "max_tokens"

        usage = None
        if response.usage:
            u = response.usage
            # VLLMClient uses prompt_tokens/completion_tokens; LLMProvider uses input_tokens/output_tokens
            inp = getattr(u, "prompt_tokens", None) or getattr(u, "input_tokens", 0)
            out = getattr(u, "completion_tokens", None) or getattr(u, "output_tokens", 0)
            tot = getattr(u, "total_tokens", None) or (inp + out)
            usage = {
                "prompt_tokens": inp,
                "completion_tokens": out,
                "total_tokens": tot,
            }
            cost = getattr(u, "cost_usd", None)
            if cost is not None:
                usage["cost_usd"] = cost
            if isinstance(getattr(u, "detail", None), dict):
                usage["detail"] = u.detail      # for the record only

        return ModelResponse(
            content=message.content or "",
            tool_calls=tool_calls,
            stop_reason=stop_reason,
            usage=usage,
        )
