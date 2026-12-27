"""Model-call failures: name them, wait them out, remember what worked.

Three small pieces the router uses around every model call:

- ``classify`` turns an exception into a ``Failure`` with a kind
  (``refused``, ``auth``, ``rate_limit``, ``overloaded``, ``network``, ``context``,
  ``bad_request``, ``unknown``) and, when the provider said so, how long
  to wait.
- ``Health`` is a small JSON ledger in ``KAOS_HOME/model_health.json``.
  It records failures per model, a shared cooldown (so parallel sessions
  stop hammering a limited model) and the wait that last healed each
  kind of failure, which becomes the first wait next time.
- ``ModelCallError`` is what the router raises when it gives up: a
  ``RuntimeError`` that carries the kind and says what a person can do.

The ledger is operational state only. It never touches the memory bank,
a verify command or an evaluator.
"""

from __future__ import annotations

import json
import os
import random
import re
import time
from dataclasses import dataclass
from pathlib import Path

HEALABLE = ("rate_limit", "overloaded", "network")
MAX_WAIT = 60.0          # longest single backoff step we choose ourselves
BASE_WAIT = 2.0
MAX_ERROR_CHARS = 400

_STATUS = re.compile(r"(?<![\d.])(4\d\d|5\d\d)(?![\d.])")
_RETRY_AFTER = re.compile(
    r"(?:retry[- _]?after|try again in|retry in)\D{0,12}(\d+(?:\.\d+)?)\s*"
    r"(ms|milliseconds?|s|sec|seconds?|m|min|minutes?|h|hours?)?", re.I)
_RESET_EPOCH = re.compile(r"(?:limit reached|resets?(?: at)?)\D{0,6}(1\d{9})(?!\d)", re.I)

_MARKERS = {
    "refused": ("safeguards flagged", "usage policy", "content policy",
                "content_policy", "legal/aup", "safety refusal"),
    "auth": ("unauthorized", "forbidden", "invalid api key", "authentication",
             "not logged in", "please run /login", "invalid x-api-key",
             "oauth token has expired", "sign-in has ended"),
    "rate_limit": ("rate limit", "rate_limit", "ratelimit", "too many requests",
                   "usage limit", "limit reached", "quota", "returned empty response"),
    "context": ("context length", "context window", "prompt is too long",
                "exceeds the available context size", "exceed_context_size",
                "context_length_exceeded",
                "too many tokens", "maximum context", "input is too long"),
    "overloaded": ("overloaded", "service unavailable", "bad gateway",
                   "internal server error", "gateway timeout", "temporarily unavailable"),
    "network": ("connection", "connect error", "refused", "econnreset", "reset by peer",
                "dns", "name resolution", "network", "socket", "broken pipe",
                "remote protocol", "server disconnected"),
}
_BY_STATUS = {401: "auth", 403: "auth", 429: "rate_limit", 413: "context",
              400: "bad_request", 404: "bad_request", 422: "bad_request",
              408: "network", 500: "overloaded", 502: "overloaded",
              503: "overloaded", 504: "overloaded", 529: "overloaded"}

ADVICE = {
    "auth": "The sign-in or API key was refused. Sign in again "
            "(for Claude: `claude auth login`) or check the key in kaos.yaml.",
    "rate_limit": "The model's usage or rate limit was reached.",
    "overloaded": "The model service is overloaded or erroring.",
    "network": "The model service could not be reached. Check the connection "
               "or that the model server is running.",
    "context": "The conversation is too long for this model. Start a new "
               "conversation or use a model with a larger context.",
    "bad_request": "The model rejected the request. Check the model id in kaos.yaml.",
    "refused": "The model's safeguards declined this request. Retrying the "
               "same request will not help; this is the provider's decision, "
               "not a KAOS error.",
    "unknown": "",
}


@dataclass
class Failure:
    kind: str
    retry_after: float | None = None     # seconds, when the provider said
    detail: str = ""

    @property
    def healable(self) -> bool:
        return self.kind in HEALABLE


class ModelCallError(RuntimeError):
    """The router gave up on a model call. ``kind`` says why."""

    def __init__(self, message: str, *, kind: str = "unknown", model: str = "",
                 retry_after: float | None = None, waited: float = 0.0):
        super().__init__(message)
        self.kind = kind
        self.model = model
        self.retry_after = retry_after
        self.waited = waited


def _retry_after(text: str, now: float) -> float | None:
    m = _RESET_EPOCH.search(text)
    if m:
        return max(0.0, float(m.group(1)) - now)
    m = _RETRY_AFTER.search(text)
    if not m:
        return None
    n, unit = float(m.group(1)), (m.group(2) or "s").lower()
    if unit.startswith("ms") or unit.startswith("milli"):
        return n / 1000.0
    if unit.startswith("h"):
        return n * 3600.0
    if unit.startswith("m"):
        return n * 60.0
    return n


def classify(error: BaseException, *, now: float | None = None) -> Failure:
    """Name a model-call failure. Never raises."""
    now = time.time() if now is None else now
    text = str(error)
    low = text.lower()
    detail = " ".join(text.split())[:MAX_ERROR_CHARS]
    response = getattr(error, "response", None)
    status = getattr(response, "status_code", None)
    wait = None
    headers = getattr(response, "headers", None)
    if headers is not None:
        try:
            wait = float(headers.get("retry-after"))
        except (TypeError, ValueError):
            wait = None
    if wait is None:
        wait = _retry_after(text, now)

    kind = _BY_STATUS.get(status) if isinstance(status, int) else None
    if status in (400, 422):
        # HTTPStatusError often includes only the status and URL. Inspect the
        # structured provider error without copying its contents into logs.
        try:
            payload = response.json()
            record = payload.get("error", payload)
            if isinstance(record, dict):
                reason = " ".join(str(record.get(k, "")) for k in ("message", "code", "type"))
            else:
                reason = str(record)
        except Exception:
            reason = ""
        if any(marker in (low + " " + reason.lower()) for marker in _MARKERS["context"]):
            kind = "context"
    if kind is None:
        # Words first: they are less ambiguous than a bare number in a message.
        for name in ("refused", "auth", "rate_limit", "context", "overloaded", "network"):
            if any(marker in low for marker in _MARKERS[name]):
                kind = name
                break
    if kind is None:
        for code in _STATUS.findall(text):
            kind = _BY_STATUS.get(int(code))
            if kind:
                break
    if kind is None and isinstance(error, (ConnectionError, OSError)):
        kind = "network"
    return Failure(kind or "unknown", wait if kind != "auth" else None, detail)


def describe(failure: Failure, model: str, *, now: float | None = None) -> str:
    """One sentence a person can act on."""
    now = time.time() if now is None else now
    text = ADVICE.get(failure.kind, "")
    if failure.kind == "rate_limit" and failure.retry_after:
        text += " It resets around " + time.strftime(
            "%H:%M", time.localtime(now + failure.retry_after)) + "."
    return text.strip()


def _home() -> Path:
    return Path(os.environ.get("KAOS_HOME") or Path.home() / ".kaos")


class Health:
    """Per-model failure ledger shared by every KAOS process on the machine."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else _home() / "model_health.json"

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text())
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, data: dict) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(data, indent=1))
            os.replace(tmp, self.path)
        except OSError:
            pass      # a ledger we cannot write must never fail a model call

    def get(self, model: str) -> dict:
        return self._load().get(model, {})

    def cooldown(self, model: str, *, now: float | None = None) -> float:
        """Seconds until ``model`` may be called again (0 when it is free)."""
        now = time.time() if now is None else now
        return max(0.0, float(self.get(model).get("cooldown_until", 0)) - now)

    def next_wait(self, model: str, failure: Failure, step: int) -> float:
        """How long to wait before retry number ``step`` (0-based)."""
        if failure.retry_after is not None:
            return failure.retry_after + random.uniform(0.0, 1.0)
        learned = float(self.get(model).get("kinds", {})
                        .get(failure.kind, {}).get("learned_wait", 0))
        first = max(BASE_WAIT, min(learned, MAX_WAIT))
        wait = min(first * (2 ** step), MAX_WAIT)
        return wait * random.uniform(0.85, 1.15)

    def failed(self, model: str, failure: Failure, *, wait: float = 0.0,
               now: float | None = None) -> None:
        now = time.time() if now is None else now
        data = self._load()
        rec = data.setdefault(model, {})
        kind = rec.setdefault("kinds", {}).setdefault(failure.kind, {})
        kind["count"] = int(kind.get("count", 0)) + 1
        kind["last"] = now
        rec["last_error"] = {"kind": failure.kind, "detail": failure.detail, "at": now}
        if failure.healable and wait > 0:
            rec["cooldown_until"] = max(float(rec.get("cooldown_until", 0)), now + wait)
        self._save(data)

    def rest(self, model: str, seconds: float, *, now: float | None = None) -> None:
        """Keep every session off ``model`` for ``seconds``."""
        now = time.time() if now is None else now
        data = self._load()
        rec = data.setdefault(model, {})
        rec["cooldown_until"] = max(float(rec.get("cooldown_until", 0)), now + seconds)
        self._save(data)

    def healed(self, model: str, kind: str, waited: float) -> None:
        """A retry worked after ``waited`` seconds: start there next time."""
        data = self._load()
        rec = data.setdefault(model, {})
        k = rec.setdefault("kinds", {}).setdefault(kind, {})
        old = float(k.get("learned_wait", 0))
        new = waited if not old else (old + waited) / 2
        k["learned_wait"] = round(min(new, MAX_WAIT), 2)
        k["healed"] = int(k.get("healed", 0)) + 1
        rec["cooldown_until"] = 0
        self._save(data)

    def summary(self) -> dict:
        return self._load()


_WHY = {"rate_limit": "the model hit its usage limit",
        "overloaded": "the model service is overloaded",
        "network": "the model service could not be reached",
        "cooldown": "the model is resting after a limit",
        "auth": "the model's sign-in was refused",
        "bad_request": "the model rejected the request (check its id)",
        "context": "the conversation is too long for the model",
        "unknown": "the model keeps failing"}


def _short(model: str) -> str:
    return str(model).rpartition(":")[2] or str(model)


def retry_note(event: dict) -> str:
    """The line a client shows while the router waits before a retry."""
    if event.get("kind") == "switch":
        why = _WHY.get(event.get("why", ""), "the model call failed")
        return (f"{_short(event.get('model', ''))}: {why.replace('the model ', '', 1)}"
                f" · continuing with {_short(event.get('to', ''))}")
    why = _WHY.get(event.get("kind", ""), "the model call failed")
    return f"{why} · retrying in {max(1, round(float(event.get('wait', 0))))}s"
