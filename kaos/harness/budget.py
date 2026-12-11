"""What each agent used, and the ceilings a person puts on it.

Accounting. Every model call is one ``model_usage`` event in the append-only
journal, logged against the agent that made the call: tokens, the model, and
the cost when the provider reported a real one. A sub-agent, a team worker or
a reviewer also names the conversation that started it (``root``), so its use
rolls up there. Calls on a sign-in (``claude:``, ``codex:``, ``gemini:``, a CLI
provider) count against a plan, not a bill: their tokens and calls are
recorded, their list-price figure is kept apart (``list_usd``) and never added
to a dollar total.

Budgets. A person sets a ceiling per conversation and per day, in tokens,
dollars and/or model calls. KAOS enforces it, not the model: ``Ledger.gate``
is asked before every model call. At 80% there is one warning; at 100% the
turn stops before the next call and the conversation stays usable.

Only a person raises or removes a budget: ``harness.budget`` in kaos.yaml, a
``--budget`` flag, ``/budget`` typed in a conversation, the app's settings,
``kaos budget``. Nothing in this module is reachable from agent output or from
an MCP tool; keep it that way.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import re
import time
from datetime import datetime, timezone
from typing import Any, Callable

EVENT = "model_usage"
WARN_AT = 0.8
KINDS = ("tokens", "usd", "calls")
OFF = ("off", "none", "no", "unlimited", "remove")
PLAN_PREFIXES = ("claude:", "codex:", "gemini:")
PLAN_PROVIDERS = frozenset({"claude_code", "codex_cli", "gemini_cli", "agent_sdk"})
EXAMPLES = "2m (tokens), 500k, $5, 40 calls, or off"


class BudgetError(ValueError):
    """A budget a person wrote that KAOS cannot read."""


# ── amounts ─────────────────────────────────────────────────────────


def fmt_tokens(n: int | float) -> str:
    n = int(n)
    for size, unit in ((1_000_000, "m"), (1_000, "k")):
        if n >= size:
            return f"{n / size:.1f}".rstrip("0").rstrip(".") + unit
    return str(n)


def fmt_amount(kind: str, value: int | float) -> str:
    """An amount the way a person types it: ``2m``, ``$5``, ``40 calls``."""
    if kind == "usd":
        return f"${value:.2f}".removesuffix(".00")
    if kind == "calls":
        return f"{int(value)} calls"
    return fmt_tokens(value)


def describe(limits: dict | None) -> str:
    if not limits:
        return "no ceiling"
    return " · ".join(fmt_amount(k, limits[k]) + (" tokens" if k == "tokens" else "")
                      for k in KINDS if limits.get(k))


_NUMBER = re.compile(r"^(\d+(?:\.\d+)?)([kmb]?)$")
_SCALE = {"": 1, "k": 1_000, "m": 1_000_000, "b": 1_000_000_000}


def _number(text: str, what: str) -> float:
    m = _NUMBER.match(text)
    if not m or float(m.group(1)) <= 0:
        raise BudgetError(f"I could not read '{what}' as a budget. Examples: {EXAMPLES}.")
    return float(m.group(1)) * _SCALE[m.group(2)]


def _one(word: str) -> tuple[str, int | float]:
    if word.startswith("$"):
        return "usd", round(_number(word[1:], word), 4)
    for suffix, kind in (("usd", "usd"), ("dollars", "usd"), ("dollar", "usd"),
                         ("calls", "calls"), ("call", "calls"),
                         ("tokens", "tokens"), ("token", "tokens"), ("tok", "tokens")):
        if word.endswith(suffix):
            value = _number(word[:-len(suffix)], word)
            return kind, round(value, 4) if kind == "usd" else int(value)
    return "tokens", int(_number(word, word))


def parse(text: Any) -> dict | None:
    """What a person typed, as limits: ``2m`` and ``500k`` are tokens, ``$5``
    dollars, ``40 calls`` model calls; several may be given (``2m $5``).
    ``off`` is None. Raises ``BudgetError`` for anything else."""
    s = str(text if text is not None else "").strip().lower().replace("_", "")
    if s in OFF:
        return None
    s = re.sub(r"(\d[kmb]?)\s+(calls?|tokens?|usd|dollars?)\b", r"\1\2", s)
    out: dict = {}
    for word in re.split(r"[,\s]+", s):
        if word:
            kind, value = _one(word)
            out[kind] = value
    if not out:
        raise BudgetError(f"Say how much. Examples: {EXAMPLES}.")
    return out


def normalise(value: Any) -> dict | None:
    """Limits from kaos.yaml or an agent's config: a number (tokens), a string
    as a person types it, or ``{tokens, usd, calls}``."""
    if value is None or value is False or value == "":
        return None
    if isinstance(value, bool):
        raise BudgetError(f"A budget is an amount. Examples: {EXAMPLES}.")
    if isinstance(value, (int, float)):
        return parse(str(int(value)))
    if isinstance(value, str):
        return parse(value)
    if not isinstance(value, dict):
        raise BudgetError(f"A budget is an amount. Examples: {EXAMPLES}.")
    out: dict = {}
    for key, raw in value.items():
        kind = {"dollars": "usd", "model_calls": "calls"}.get(str(key), str(key))
        if kind not in KINDS:
            raise BudgetError(f"A budget can limit tokens, usd or calls, not '{key}'.")
        if raw is None or raw is False:
            continue
        if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
            raise BudgetError(f"I could not read the {kind} budget '{raw}'.")
        number = _number(str(raw).strip().lower().replace("_", "").lstrip("$"), str(raw))
        out[kind] = round(number, 4) if kind == "usd" else int(number)
    return out or None


def from_config(config: dict | None, flag: str | None = None) -> dict:
    """The budget for a conversation a person starts: ``harness.budget`` in
    kaos.yaml, with ``--budget`` (or the app's setting) replacing the
    per-conversation ceiling. ``explicit`` says the person named it just now,
    so it also wins over what an earlier run of the conversation stored."""
    raw = ((config or {}).get("harness") or {}).get("budget") or {}
    if not isinstance(raw, dict):
        raw = {"conversation": raw}
    out = {"conversation": normalise(raw.get("conversation")),
           "day": normalise(raw.get("day")), "explicit": False}
    if flag is not None and str(flag).strip():
        out["conversation"], out["explicit"] = parse(flag), True
    return out


def is_plan(model: str, router: Any = None) -> bool:
    """True when calls to ``model`` count against a sign-in, not a bill."""
    if str(model or "").startswith(PLAN_PREFIXES):
        return True
    cfg = (getattr(router, "models", None) or {}).get(model)
    return getattr(cfg, "provider", "") in PLAN_PROVIDERS


# ── reading the journal ─────────────────────────────────────────────


def empty() -> dict:
    return {"calls": 0, "input": 0, "output": 0, "tokens": 0, "usd": None,
            "plan_calls": 0, "agents": 0}


_SUMS = (
    "COALESCE(SUM(COALESCE(json_extract(e.payload,'$.calls'),1)),0), "
    "COALESCE(SUM(json_extract(e.payload,'$.input')),0), "
    "COALESCE(SUM(json_extract(e.payload,'$.output')),0), "
    "COALESCE(SUM(json_extract(e.payload,'$.tokens')),0), "
    "SUM(json_extract(e.payload,'$.cost')), "
    "COALESCE(SUM(json_extract(e.payload,'$.plan')),0), "
    "COUNT(DISTINCT e.agent_id)")
_OWNER = "COALESCE(json_extract(e.payload,'$.root'), e.agent_id)"


def _totals(row, at: int = 0) -> dict:
    usd = row[at + 4]
    return {"calls": int(row[at]), "input": int(row[at + 1]), "output": int(row[at + 2]),
            "tokens": int(row[at + 3]), "usd": None if usd is None else round(float(usd), 6),
            "plan_calls": int(row[at + 5]), "agents": int(row[at + 6])}


def _sum(conn, where: str = "", params: tuple = ()) -> dict:
    row = conn.execute(
        f"SELECT {_SUMS} FROM events e WHERE e.event_type = ?" + where,
        (EVENT, *params)).fetchone()
    return _totals(row)


def _grouped(conn, key: str, where: str = "", params: tuple = (), join: str = "") -> dict:
    rows = conn.execute(
        f"SELECT {key}, {_SUMS} FROM events e {join} WHERE e.event_type = ?{where} "
        "GROUP BY 1 ORDER BY 1", (EVENT, *params)).fetchall()
    return {r[0]: _totals(r, 1) for r in rows}


def spent(conn, owner: str) -> dict:
    """Everything ``owner`` and the agents it started have used."""
    return _sum(conn, " AND (e.agent_id = ? OR json_extract(e.payload,'$.root') = ?)",
                (owner, owner))


def usage_of(afs, agent_id: str) -> dict:
    """``{own, started, total}``: the agent's own calls, those of the
    sub-agents and team workers it started, and both together."""
    conn = afs.conn
    own = _sum(conn, " AND e.agent_id = ?", (agent_id,))
    started = _sum(conn, " AND json_extract(e.payload,'$.root') = ? AND e.agent_id != ?",
                   (agent_id, agent_id))
    return {"own": own, "started": started, "total": spent(conn, agent_id)}


def usage_by_agent(afs) -> dict:
    """``{agent_id: totals}`` for a listing. An agent that started others
    shows their use too (``agents`` counts them, itself included); a
    sub-agent or worker shows its own."""
    conn = afs.conn
    out = _grouped(conn, "e.agent_id")
    out.update(_grouped(conn, _OWNER))
    return out


def day_start(now: float | None = None) -> str:
    """The start of the local day, as the journal writes timestamps (UTC)."""
    local = datetime.fromtimestamp(time.time() if now is None else now).replace(
        hour=0, minute=0, second=0, microsecond=0)
    return local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000")


def since(afs, start: str) -> dict:
    return _sum(afs.conn, " AND e.timestamp >= ?", (start,))


def report(afs, days: int = 7, now: float | None = None) -> dict:
    """Today, the last ``days`` days, and that period by day, project and
    model. ``usd`` is None wherever no provider reported a real cost."""
    now = time.time() if now is None else now
    days = max(1, int(days))
    start = day_start(now - (days - 1) * 86400)
    where, params = " AND e.timestamp >= ?", (start,)
    conn = afs.conn

    def rows(key: str, name: str, join: str = "") -> list[dict]:
        found = _grouped(conn, key, where, params, join)
        return sorted(({name: k, **v} for k, v in found.items()),
                      key=lambda r: -r["tokens"] if name != "day" else 0)
    return {
        "today": since(afs, day_start(now)),
        "period": {"days": days, "since": start, **_sum(conn, where, params)},
        "by_day": rows("date(e.timestamp,'localtime')", "day"),
        "by_project": rows(
            "COALESCE(json_extract(a.config,'$.cwd'), '(core agents)')", "project",
            "LEFT JOIN agents a ON a.agent_id = e.agent_id"),
        "by_model": rows("COALESCE(json_extract(e.payload,'$.model'), '')", "model"),
    }


def fmt_usage(t: dict) -> str:
    """Totals in one line. Dollars only where a provider reported a cost."""
    if not t or not t.get("calls"):
        return "nothing yet"
    line = f"{t['calls']} model call{'s' if t['calls'] != 1 else ''} · " \
           f"{fmt_tokens(t['tokens'])} tokens"
    if t.get("input") or t.get("output"):
        line += f" ({fmt_tokens(t['input'])} in / {fmt_tokens(t['output'])} out)"
    if t.get("usd") is not None:
        line += f" · ${t['usd']:.2f}"
    return line


# ── a person's budget for one agent ─────────────────────────────────


def stored(afs, agent_id: str) -> tuple[bool, dict | None]:
    """``(set, limits)``: the ceiling kept with the agent, if a person set one."""
    row = afs.conn.execute("SELECT config FROM agents WHERE agent_id = ?",
                           (agent_id,)).fetchone()
    try:
        config = json.loads(row[0] or "{}") if row else {}
    except json.JSONDecodeError:
        config = {}
    if "budget" not in config:
        return False, None
    return True, normalise(config["budget"])


def set_agent_budget(afs, agent_id: str, limits: dict | None, by: str = "you") -> None:
    """Keep a person's ceiling with the agent so a resumed run has it.

    Called only for something a person did (a flag, ``/budget``, the app,
    ``kaos budget``). Never call it with a value taken from agent output."""
    conn = afs.conn
    row = conn.execute("SELECT config FROM agents WHERE agent_id = ?", (agent_id,)).fetchone()
    if row is None:
        raise BudgetError(f"no agent {agent_id}")
    try:
        config = json.loads(row[0] or "{}")
    except json.JSONDecodeError:
        config = {}
    config["budget"] = limits
    conn.execute("UPDATE agents SET config = ? WHERE agent_id = ?",
                 (json.dumps(config), agent_id))
    afs.events.log(agent_id, "budget_set", {"budget": limits, "by": by})
    conn.commit()


# ── the ledger ──────────────────────────────────────────────────────


def _used(totals: dict, kind: str) -> float:
    if kind == "usd":
        return float(totals.get("usd") or 0.0)
    return float(totals.get(kind) or 0)


def _of(kind: str, used: float, limit: float) -> str:
    """``1.6m of 2m tokens`` · ``$4.10 of $5`` · ``32 of 40 model calls``."""
    if kind == "usd":
        return f"${used:.2f} of {fmt_amount(kind, limit)}"
    if kind == "calls":
        return f"{int(used)} of {int(limit)} model calls"
    return f"{fmt_tokens(used)} of {fmt_tokens(limit)} tokens"


class Ledger:
    """One conversation's (or core agent's) account: what it and the agents it
    started have used, and the ceilings a person set. Sub-agents and team
    workers share their starter's ledger, so they draw from the same budget."""

    def __init__(self, afs, owner: str, *, conversation: dict | None = None,
                 day: dict | None = None, say: Callable[[str, str], Any] | None = None,
                 router: Any = None, rollup: str | None = None, core: bool = False):
        self.afs, self.owner = afs, owner
        self.rollup = rollup or owner         # whose listing this use appears under
        self.conversation, self.day = conversation, day
        self.say = say
        self.router = router
        self.core = core
        self.clock: Callable[[], float] = time.time
        self._warned: set = set()
        try:
            self.spent = spent(afs.conn, owner)
        except Exception:  # noqa: BLE001 — accounting never stops an agent from starting
            self.spent = empty()

    @property
    def limited(self) -> bool:
        return bool(self.conversation or self.day)

    # one model call ---------------------------------------------------

    def record(self, agent_id: str, response: Any) -> None:
        """Journal one model call made by ``agent_id`` and count it."""
        usage = getattr(response, "usage", None) or {}
        model = getattr(response, "model", "") or ""
        tokens_in = int(usage.get("prompt_tokens") or 0)
        tokens_out = int(usage.get("completion_tokens") or 0)
        entry: dict = {"model": model, "calls": 1, "input": tokens_in, "output": tokens_out,
                       "tokens": int(usage.get("total_tokens") or 0) or tokens_in + tokens_out}
        cost = usage.get("cost_usd")
        if is_plan(model, self.router):
            entry["plan"] = 1
            if cost is not None:
                entry["list_usd"] = float(cost)       # kept for the record, never billed
        elif cost is not None:
            entry["cost"] = float(cost)
        if isinstance(usage.get("detail"), dict):
            # how the input divides, which model served the call, how long it
            # took: recorded, never counted or acted on
            entry["detail"] = dict(usage["detail"])
        if agent_id != self.rollup:
            entry["root"] = self.rollup
        try:
            self.afs.events.log(agent_id, EVENT, entry)
            self.afs.conn.commit()
        except Exception:  # noqa: BLE001 — a full disk must not lose the model's answer
            pass
        t = self.spent
        t["calls"] += 1
        t["input"] += tokens_in
        t["output"] += tokens_out
        t["tokens"] += entry["tokens"]
        if "cost" in entry:
            t["usd"] = round((t["usd"] or 0.0) + entry["cost"], 6)
        if "plan" in entry:
            t["plan_calls"] += 1
        if self.limited:
            self._warn()

    # the ceilings -----------------------------------------------------

    def day_spent(self) -> dict:
        try:
            return since(self.afs, day_start(self.clock()))
        except Exception:  # noqa: BLE001
            return empty()

    def lines(self) -> list[tuple[str, str, float, float]]:
        """``(scope, kind, used, limit)`` for every ceiling that is set."""
        out = [("conversation", k, _used(self.spent, k), float(v))
               for k, v in (self.conversation or {}).items() if v]
        if self.day:
            today = self.day_spent()
            out += [("day", k, _used(today, k), float(v)) for k, v in self.day.items() if v]
        return out

    def _who(self, scope: str) -> tuple[str, str]:
        if scope == "day":
            return "Today's conversations have used", "the day's budget"
        return ("This agent has used" if self.core else "This conversation has used",
                "its budget")

    def _raise_hint(self, scope: str, kind: str, limit: float) -> str:
        more = fmt_amount(kind, limit * 2)
        if scope == "day":
            return ("raise harness.budget.day in kaos.yaml"
                    + ("" if self.core else ", or type `/budget day off` for this conversation"))
        if self.core:
            return f"raise it with `kaos budget {self.owner} {more}`, then resume the run"
        return f"type `/budget {more}` to raise it or `/budget off` to remove it"

    def _warn(self) -> None:
        for scope, kind, used, limit in self.lines():
            if not WARN_AT * limit <= used < limit:
                continue
            key = (scope, kind, limit, day_start(self.clock()) if scope == "day" else "")
            if key in self._warned:
                continue
            self._warned.add(key)
            who, whose = self._who(scope)
            self._tell("warn", (
                f"{who} {_of(kind, used, limit)}, {used / limit:.0%} of {whose}. At 100% "
                f"the turn stops before the next model call; "
                f"{self._raise_hint(scope, kind, limit)}."))

    def _tell(self, level: str, text: str) -> None:
        if self.say is not None:
            try:
                self.say(level, text)
            except Exception:  # noqa: BLE001
                pass

    def gate(self) -> str | None:
        """Asked before every model call. None to go on; otherwise the plain
        words for the person: which ceiling was reached and how to continue."""
        if not self.limited:
            return None
        for scope, kind, used, limit in self.lines():
            if used >= limit:
                who, whose = self._who(scope)
                return (f"Stopped before the next model call: {who[0].lower()}{who[1:]} "
                        f"{_of(kind, used, limit)}, all of {whose}. "
                        f"Nothing is lost. To go on, {self._raise_hint(scope, kind, limit)}"
                        + ("." if self.core else ", then send your next message."))
        return None

    def status(self) -> dict:
        today = self.day_spent()
        return {"owner": self.owner, "spent": dict(self.spent), "today": today,
                "conversation": self.conversation, "day": self.day,
                "lines": [{"scope": s, "kind": k, "used": u, "limit": limit,
                           "share": round(u / limit, 3)} for s, k, u, limit in self.lines()]}

    def status_lines(self) -> list[str]:
        """The budget in words, for ``/budget`` and ``/usage``."""
        out = []
        for scope, kind, used, limit in self.lines():
            name = "today, all conversations" if scope == "day" else (
                "this agent" if self.core else "this conversation")
            out.append(f"budget ({name}): {_of(kind, used, limit)} used "
                       f"({used / limit:.0%})")
        return out

    def dollar_note(self, model: str = "") -> str:
        """A dollar ceiling cannot hold back a model that reports no bill."""
        limits = {**(self.day or {}), **(self.conversation or {})}
        if limits.get("usd") and not (limits.get("tokens") or limits.get("calls")) \
                and model and is_plan(model, self.router):
            return ("This model runs on your sign-in, which has no bill to count: a dollar "
                    "ceiling will not stop it. Add a token ceiling, for example "
                    "`/budget 2m`.")
        return ""


# ── who a new session draws from ────────────────────────────────────

_CURRENT: contextvars.ContextVar = contextvars.ContextVar("kaos_budget_ledger", default=None)


def current() -> Ledger | None:
    """The ledger of the conversation that is starting agents right now."""
    return _CURRENT.get()


@contextlib.contextmanager
def within(ledger: Ledger | None):
    """Sessions created inside draw from ``ledger`` (sub-agents, team workers,
    reviewers): their calls roll up to it and count against its budget."""
    token = _CURRENT.set(ledger)
    try:
        yield ledger
    finally:
        _CURRENT.reset(token)


def for_session(session) -> Ledger:
    """The ledger for a harness session that has just got its id: its
    starter's when it was created by one, else its own with the ceilings its
    caller passed (``Session(budget=...)``; None means no ceiling)."""
    if session.ledger is not None:
        return session.ledger
    passed = session.budget
    conversation = day = None
    if passed is not None:
        conversation, day = passed.get("conversation"), passed.get("day")
        try:
            was_set, kept = stored(session.afs, session.agent_id)
        except BudgetError:
            was_set, kept = False, None
        if was_set and getattr(session, "_resumed", False) and not passed.get("explicit"):
            conversation = kept               # what the person last set for it
        elif conversation != kept or (passed.get("explicit") and not was_set):
            set_agent_budget(session.afs, session.agent_id, conversation, by="start")
    return Ledger(session.afs, session.agent_id, conversation=conversation, day=day,
                  say=session._budget_say, router=getattr(session.backend, "router", None))


def for_agent(afs, agent_id: str, router: Any = None,
              say: Callable[[str, str], Any] | None = None) -> Ledger:
    """The ledger for a core agent (``kaos run``, MCP ``agent_spawn``). A child
    draws from its top-level parent's budget when that one has a budget;
    otherwise from its own. Its use is listed under the top-level parent."""
    conn = afs.conn
    chain, cur = [agent_id], agent_id
    for _ in range(32):
        row = conn.execute("SELECT parent_id FROM agents WHERE agent_id = ?", (cur,)).fetchone()
        if not row or not row[0] or row[0] in chain:
            break
        cur = row[0]
        chain.append(cur)
    root = chain[-1]
    owner, limits = root, stored(afs, root)[1]
    if limits is None and root != agent_id:
        own = stored(afs, agent_id)[1]
        if own:
            owner, limits = agent_id, own
    return Ledger(afs, owner, conversation=limits, say=say, router=router, rollup=root,
                  core=True)


def day_reached(afs, config: dict | None) -> str | None:
    """Why an unattended run should not start: the day's ceiling is used."""
    try:
        day = from_config(config)["day"]
    except BudgetError:
        return None
    if not day:
        return None
    today = since(afs, day_start())
    for kind, limit in day.items():
        if limit and _used(today, kind) >= limit:
            return f"today's budget is used ({_of(kind, _used(today, kind), limit)})"
    return None
