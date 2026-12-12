"""Who may do what in a conversation.

``Permissions.decide`` answers one question: may this tool call run? The
answer comes from, in order:

1. the mode — ``auto`` allows everything, ``readonly`` refuses anything that
   changes or runs something, ``plan`` allows looking (including shell
   commands that only read) and refuses changes, ``ask`` goes on to the rules;
2. the project's saved rules — a ``deny`` rule always wins, an ``allow`` rule
   lets a matching call through without a question;
3. the person — asked through the client. Answering "always" saves an allow
   rule for *that command* in *this project*, not for every command.

Rules are short strings a person can read and edit:

    bash:git status*      a shell command, matched on its text
    bash:pytest*
    edit:*                any file edit or write in this project
    edit:docs/*           edits under docs/
    connector:linear      every tool of one connector
    fetch:docs.python.org a web page from one site (fetch:search is web search)
    git:push*             pushing any branch (git:push main, as a deny rule, protects one)
    github:pr create      one GitHub action through the person's gh sign-in

They live in ``KAOS_HOME/permissions.json`` keyed by project, are written only
when a person answers "always" or uses the CLI/app, and are never written by
an agent.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shlex
from pathlib import Path
from typing import Any, Awaitable, Callable

from kaos.harness import hostos

AskFn = Callable[[dict], Awaitable[Any]]

MODES = ("ask", "auto", "readonly", "plan")
MUTATING_KINDS = {"edit", "delete", "move", "execute"}
_SAFE_KINDS = ("read", "search", "think")

# Programs whose first argument is the real command (`git status`, `uv run`).
_TWO_WORD = {"git", "npm", "pnpm", "yarn", "uv", "cargo", "go", "docker", "kubectl",
             "pip", "pip3", "make", "gh", "brew", "poetry", "bun", "deno", "dotnet"}
# Shell commands that only look. Used by plan mode; anything else is refused there.
_READ_ONLY = {
    "ls", "cat", "head", "tail", "wc", "pwd", "which", "file", "stat", "du", "df", "tree",
    "grep", "rg", "find", "fd", "sort", "uniq", "cut", "diff", "echo", "date", "env",
    "printenv", "uname", "whoami", "basename", "dirname", "realpath", "jq", "nl", "tac",
}
_READ_ONLY_TWO = {
    "git": {"status", "log", "diff", "show", "branch", "remote", "blame", "ls-files",
            "rev-parse", "describe", "tag", "stash list", "shortlog", "grep"},
    "npm": {"ls", "list", "view", "outdated"}, "pip": {"list", "show", "freeze"},
    "uv": {"tree", "pip list"}, "cargo": {"tree", "metadata"}, "go": {"list", "env", "version"},
    "docker": {"ps", "images", "logs"}, "gh": {"pr view", "pr list", "issue view",
                                               "issue list", "repo view"},
}
# Anything that can write or run something else through the shell itself.
_UNSAFE_SHELL = re.compile(r"[`]|\$\(|>|<\(|\bsudo\b|\bxargs\b|\beval\b|\bexec\b|-exec\b|"
                           r"-delete\b|--output\b|\btee\b")
_SPLIT = re.compile(r"\s*(?:&&|\|\||;|\||\n)\s*")
# Redirects that write nothing anyone keeps: `2>&1`, `>/dev/null`.
_HARMLESS = re.compile(r"\s*\d?>&\d|\s*[12&]?>\s*/dev/null")

# PowerShell (the shell on Windows) reads more as code than bash does: `(...)`
# and `{...}` run commands, `$x.Method()` calls one, `&` starts a program, a
# backtick escapes. A line with any of them is never generalised or taken as
# read-only. Its own "nowhere" redirect is `2>$null`.
_UNSAFE_PS = re.compile(r"[`(){}$&]")
_HARMLESS_PS = re.compile(r"\s*\d?>&\d|\s*[12*]?>\s*\$null\b", re.I)
# What only looks, under PowerShell: cmdlets, their aliases, and a few programs.
# Deliberately short. A name not here is not read-only.
_READ_ONLY_PS = {
    "get-childitem", "gci", "ls", "dir", "get-content", "gc", "cat", "type",
    "get-location", "gl", "pwd", "get-item", "gi", "get-date", "get-command", "gcm",
    "select-string", "sls", "select-object", "select", "sort-object", "sort",
    "measure-object", "measure", "group-object", "group", "format-table", "ft",
    "format-list", "fl", "out-string", "write-output", "echo", "write", "test-path",
    "resolve-path", "rvpa", "split-path", "join-path", "compare-object", "compare", "diff",
    "get-filehash", "get-unique", "whoami", "hostname", "findstr", "rg", "fd", "jq", "tree",
}


def _powershell(shell: str | None) -> bool:
    return hostos.is_powershell() if shell is None else shell in ("pwsh", "powershell")


def _unsafe(command: str, shell: str | None = None) -> bool:
    if _powershell(shell):
        text = _HARMLESS_PS.sub("", command)
        return bool(_UNSAFE_SHELL.search(text)
                    or _UNSAFE_PS.search(text.replace("&&", " ")))
    return bool(_UNSAFE_SHELL.search(_HARMLESS.sub("", command)))


def _home() -> Path:
    return Path(os.environ.get("KAOS_HOME") or Path.home() / ".kaos")


def segments(command: str, shell: str | None = None) -> list[str]:
    """The simple commands a shell line is made of."""
    harmless = _HARMLESS_PS if _powershell(shell) else _HARMLESS
    return [p for p in _SPLIT.split(harmless.sub("", command).strip()) if p]


def _words(segment: str) -> list[str]:
    try:
        words = shlex.split(segment)
    except ValueError:
        words = segment.split()
    while words and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]):
        words = words[1:]                      # leading VAR=value
    return words


def is_readonly_command(command: str, shell: str | None = None) -> bool:
    """True when every part of a shell line only reads. Conservative: an
    unknown program, a redirect or a substitution is not read-only.

    ``shell`` is the shell the line is for (``bash``, ``sh``, ``pwsh``,
    ``powershell``); by default the one this machine runs commands through.
    PowerShell has its own, shorter list and refuses more (see ``_UNSAFE_PS``)."""
    if not command.strip() or _unsafe(command, shell):
        return False
    ps = _powershell(shell)
    for seg in segments(command, shell):
        words = _words(seg)
        if not words:
            return False
        if ps:
            # a bare name only: `.\ls.exe` or `C:\x\cat.exe` is some other program.
            # (shlex has already eaten backslashes, so look at the text itself.)
            first = seg.split()[0]
            if re.search(r"[\\/:]", first):
                return False
            prog = words[0].lower().removesuffix(".exe")
            if prog in _READ_ONLY_PS:
                continue
        else:
            prog = os.path.basename(words[0])
            if prog == "env" and len(words) > 1:
                return False                   # `env rm -rf x` runs rm
            if prog in _READ_ONLY:
                continue
        subs = _READ_ONLY_TWO.get(prog)
        rest = " ".join(words[1:3])
        if subs and (words[1:2] and words[1] in subs or rest in subs):
            continue
        return False
    return True


def command_pattern(command: str) -> str:
    """The rule an "always" answer saves for a shell command: the program
    (and its sub-command) followed by anything. ``git status -sb`` gives
    ``git status*``. A compound line gives the exact line: it is not safe to
    generalise."""
    parts = segments(command)
    if len(parts) != 1 or _unsafe(command):
        return command.strip()
    words = _words(parts[0])
    if not words:
        return command.strip()
    if hostos.is_powershell():
        # as typed: shlex reads a backslash as an escape and would turn
        # `.\build.ps1` into another name
        words = parts[0].split()
    head = words[:2] if os.path.basename(words[0]) in _TWO_WORD and len(words) > 1 \
        and not words[1].startswith("-") else words[:1]
    return " ".join(head) + "*"


def call_key(tool: str | None, kind: str, args: Any) -> tuple[str, str]:
    """``(category, subject)`` for a tool call, the two halves of a rule."""
    a = args if isinstance(args, dict) else {}
    if tool in ("bash", "bash_output", "bash_stop") or (tool is None and kind == "execute"
                                                         and a.get("command")):
        return "bash", str(a.get("command") or tool or "")
    if kind.startswith("connector:"):
        return "connector", kind.partition(":")[2]
    if tool in ("git_push", "git_pull", "git_fetch", "git_remote", "github"):
        from kaos.harness import remote
        return remote.subject(tool, a)
    if kind in ("edit", "delete", "move"):
        return "edit", str(a.get("path") or a.get("file_path") or "")
    if kind == "fetch":
        # the site, so "always" covers one site and not the whole internet
        url = str(a.get("url") or "")
        if url:
            from urllib.parse import urlsplit
            return "fetch", (urlsplit(url).hostname or url).lower()
        return "fetch", "search" if a.get("query") else ""
    return kind, ""


def _match_one(category: str, subject: str, rule: str) -> bool:
    cat, _, pat = rule.partition(":")
    if cat != category:
        return False
    pat = pat or "*"
    if category == "bash":
        if _unsafe(subject):
            return subject.strip() == pat          # only the exact line
        parts = segments(subject)
        return bool(parts) and all(fnmatch.fnmatchcase(p, pat) or p == pat.rstrip("*").strip()
                                   for p in parts)
    return fnmatch.fnmatchcase(subject, pat)


def matches(category: str, subject: str, rules: list[str]) -> bool:
    if category == "bash" and not _unsafe(subject):
        # every part of a compound line must be covered by some rule
        parts = segments(subject)
        return bool(parts) and all(
            any(_match_one("bash", p, r) for r in rules) for p in parts)
    return any(_match_one(category, subject, r) for r in rules)


def denied(category: str, subject: str, rules: list[str]) -> bool:
    """A denial applies to any matching part, including complex shell lines.

    Do not reuse allow matching here: complex PowerShell invocations need
    exact approval, but a blanket denial must still stop them.
    """
    if category != "bash":
        return matches(category, subject, rules)
    parts = [subject.strip(), *segments(subject)]
    for rule in rules:
        cat, _, pattern = rule.partition(":")
        if cat == category and any(fnmatch.fnmatchcase(p, pattern or "*")
                                   or p == pattern.rstrip("*").strip() for p in parts):
            return True
    return False


class RuleStore:
    """The saved rules of every project, in one small owner-only file."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else _home() / "permissions.json"

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text())
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def get(self, scope: str) -> dict:
        rec = self._load().get(scope) or {}
        return {"allow": [r for r in rec.get("allow") or [] if isinstance(r, str)],
                "deny": [r for r in rec.get("deny") or [] if isinstance(r, str)]}

    def _save(self, scope: str, rec: dict) -> None:
        data = self._load()
        if rec["allow"] or rec["deny"]:
            data[scope] = rec
        else:
            data.pop(scope, None)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1))
        hostos.restrict_to_owner(tmp)
        os.replace(tmp, self.path)

    def add(self, scope: str, effect: str, rule: str) -> dict:
        if effect not in ("allow", "deny"):
            raise ValueError("effect must be 'allow' or 'deny'")
        rule = rule.strip()
        if ":" not in rule or not rule.partition(":")[0]:
            raise ValueError("a rule looks like 'bash:git status*', 'edit:*' or "
                             "'connector:linear'")
        rec = self.get(scope)
        if rule not in rec[effect]:
            rec[effect].append(rule)
        self._save(scope, rec)
        return rec

    def remove(self, scope: str, rule: str) -> dict:
        rec = self.get(scope)
        rec["allow"] = [r for r in rec["allow"] if r != rule]
        rec["deny"] = [r for r in rec["deny"] if r != rule]
        self._save(scope, rec)
        return rec


class Permissions:
    """Decides tool permission requests. See the module docstring."""

    def __init__(self, mode: str = "ask", ask: AskFn | None = None, *,
                 scope: str | None = None, store: RuleStore | None = None):
        if mode not in MODES:
            raise ValueError(f"unknown permission mode: {mode}")
        self.mode = mode
        self.ask = ask
        self.scope = scope                 # set by the Session; None = no saved rules
        self.store = store
        self._always: set[str] = set()     # kinds allowed for this conversation
        self._session_rules: list[str] = []
        # deny rules from the project's team file (kaos.harness.shared): they
        # can only make things tighter, and are never saved as the person's own
        self.extra_deny: list[str] = []
        self.last_refusal = ""

    def bind(self, scope: str) -> None:
        """Attach the project whose saved rules apply."""
        if self.scope is None:
            self.scope = scope
        if self.store is None:
            self.store = RuleStore()

    def rules(self) -> dict:
        saved = self.store.get(self.scope) if self.store and self.scope else \
            {"allow": [], "deny": []}
        return {"allow": saved["allow"] + [r for r in self._session_rules
                                           if r not in saved["allow"]],
                "deny": saved["deny"] + [r for r in self.extra_deny
                                         if r not in saved["deny"]]}

    def allow(self, rule: str, *, save: bool = True) -> None:
        if save and self.store and self.scope:
            self.store.add(self.scope, "allow", rule)
        elif rule not in self._session_rules:
            self._session_rules.append(rule)

    async def decide(self, title: str, kind: str, detail: Any = None, *,
                     tool: str | None = None) -> bool:
        self.last_refusal = ""
        mutating = kind in MUTATING_KINDS or kind not in _SAFE_KINDS
        category, subject = call_key(tool, kind, detail)
        rules = self.rules()
        # a deny rule wins over everything, the auto mode included
        if rules["deny"] and denied(category, subject, rules["deny"]):
            self.last_refusal = "a rule for this project denies it (see /permissions)"
            return False
        if self.mode == "auto":
            return True
        if not mutating:
            return True
        allowed = kind in self._always or matches(category, subject, rules["allow"])
        if category == "fetch" and self.mode in ("ask", "plan"):
            # reading the web changes nothing here, but it can carry data out:
            # a person approves each site once
            if allowed:
                return True
            return await self._ask_person(title, kind, detail, category, subject, tool)
        if self.mode == "readonly":
            self.last_refusal = "the conversation is read-only (change it with /mode)"
            return False
        if self.mode == "plan":
            if category == "bash" and is_readonly_command(subject):
                return True
            self.last_refusal = ("plan mode: nothing is changed or run until the person "
                                 "approves the plan")
            return False
        if allowed:
            return True
        return await self._ask_person(title, kind, detail, category, subject, tool)

    async def _ask_person(self, title: str, kind: str, detail: Any, category: str,
                          subject: str, tool: str | None) -> bool:
        if self.ask is None:
            self.last_refusal = "nobody is here to approve it"
            return False
        remember = _remember(category, subject, kind)
        answer = await self.ask({"title": title, "kind": kind, "detail": detail,
                                 "remember": remember})
        if answer == "always":
            if tool is None and category not in ("bash", "connector"):
                self._always.add(kind)         # a vendor agent: its own kinds, this session
            else:
                self.allow(remember)
            return True
        if not answer:
            self.last_refusal = "the person said no"
        return bool(answer)


def _remember(category: str, subject: str, kind: str) -> str:
    """The rule an "always" answer would save, shown to the person first."""
    if category == "bash":
        return "bash:" + command_pattern(subject)
    if category == "connector":
        return "connector:" + subject
    if category == "fetch":
        return "fetch:" + (subject or "*")
    if category == "edit":
        return "edit:*"
    if category == "git":
        return "git:" + subject.split(" ")[0] + "*"       # git:push* — any branch
    if category == "github":
        return "github:" + subject                        # github:pr create
    return kind + ":*"
