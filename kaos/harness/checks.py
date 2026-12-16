"""Compile explicit source and text corrections into local checks, without running user code.

Only learn a restriction when the same predicate fails on the snapshot and
passes on the edit. A stored rule is data, never Python, a shell command or
a user-supplied regular expression. Rules apply to a file or directory.
"""
from __future__ import annotations

import ast
from dataclasses import asdict, dataclass
import json
from pathlib import PurePosixPath
import re
import subprocess

from kaos.harness import call_sites, settings_checks
from kaos.harness.bank import MemoryBank
from kaos.harness.settings_checks import Setting
from kaos.harness.regression import Regression

MAX_BYTES = 512_000
_NAME = r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*"
_BAN = re.compile(
    rf"\b(?:never|do not|don't|must not|should not|stop|avoid)\s+"
    rf"(import(?:ing)?|call(?:ing)?|us(?:e|ing))\s+({_NAME})\b", re.I)
_REPLACE = re.compile(
    rf"\breplace\s+({_NAME})(?:\(\))?\s+with\s+({_NAME})\b", re.I)
_PREFER = re.compile(
    rf"\buse\s+({_NAME})(?:\(\))?\s+instead of\s+({_NAME})\b", re.I)
_REQUIRE = re.compile(
    rf"\b(?:always|must)\s+(?:pass|set|supply|include)\s+(?:a |the )?"
    rf"([a-z_]\w*)\s+(?:keyword |argument )?(?:to|on|in|for)\s+({_NAME})\b", re.I)


@dataclass(frozen=True)
class Rule:
    directory: str
    kind: str
    target: str
    keyword: str = ""
    replacement: str = ""

    def __post_init__(self):
        if (self.kind not in ("import", "call", "keyword")
                or not isinstance(self.directory, str)
                or not self.directory or PurePosixPath(self.directory).is_absolute()
                or ".." in PurePosixPath(self.directory).parts
                or not all(isinstance(v, str) for v in (self.target, self.keyword, self.replacement))
                or not re.fullmatch(_NAME, self.target)
                or bool(self.keyword) != (self.kind == "keyword")
                or (self.keyword and not self.keyword.isidentifier())
                or (self.replacement and (self.kind != "call"
                    or not re.fullmatch(_NAME, self.replacement)))):
            raise ValueError("invalid Python project check")

    @property
    def title(self):
        if self.kind == "import":
            return f"No direct imports of {self.target}"
        if self.kind == "keyword":
            return f"{self.target}() requires {self.keyword}="
        if self.replacement:
            return f"Use {self.replacement}() instead of {self.target}()"
        return f"No calls to {self.target}()"

    def applies(self, path):
        return PurePosixPath(self.directory) in PurePosixPath(path).parents

    def violations(self, tree):
        # Resolve common import aliases, including 'from x import y as z'.
        names = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for item in node.names:
                    if item.asname:
                        names[item.asname] = item.name
                    if self.kind == "import" and self._module(item.name):
                        yield node.lineno
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                for item in node.names:
                    full = node.module + "." + item.name
                    names[item.asname or item.name] = full
                    if self.kind == "import" and (self._module(node.module) or full == self.target):
                        yield node.lineno
        if self.kind == "import":
            return
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            parts = []
            expr = node.func
            while isinstance(expr, ast.Attribute):
                parts.append(expr.attr)
                expr = expr.value
            if not isinstance(expr, ast.Name):
                continue
            name = ".".join([names.get(expr.id, expr.id), *reversed(parts)])
            raw = ".".join([expr.id, *reversed(parts)])
            if self.target not in (name, raw):
                continue
            if self.kind == "keyword" and any(k.arg == self.keyword for k in node.keywords):
                continue
            yield node.lineno

    def _module(self, name):
        return name == self.target or name.startswith(self.target + ".")


def candidates(text):
    """Accept explicit prohibitions and required named arguments only."""
    clean = re.sub(r"```.*?(?:```|$)", " ", text, flags=re.S)
    clean = clean.replace("’", "'").replace("`", "")
    for match in _REPLACE.finditer(clean):
        yield "call", match[1], "", match[2]
    for match in _PREFER.finditer(clean):
        yield "call", match[2], "", match[1]
    for match in _BAN.finditer(clean):
        action, name = match.groups()
        kind = "import" if action.lower().startswith("import") else "call"
        if action.lower().startswith("us") and "." not in name and not clean[match.end():].startswith("("):
            continue
        yield kind, name, ""
    for match in _REQUIRE.finditer(clean):
        keyword, name = match.groups()
        yield "keyword", name, keyword



_TEXT = re.compile(
    r"\b(?:use\s+`([^`\r\n]+)`\s+instead of\s+`([^`\r\n]+)`"
    r"|replace\s+`([^`\r\n]+)`\s+with\s+`([^`\r\n]+)`"
    r"|never\s+(?:include|write|use)\s+`([^`\r\n]+)`)", re.I)


@dataclass(frozen=True)
class Literal:
    kind: str
    directory: str
    suffix: str
    target: str
    replacement: str

    def __post_init__(self):
        if (self.kind not in ("literal", "qualified") or not self.directory
                or not all(isinstance(v, str) for v in (self.directory, self.target, self.replacement))
                or PurePosixPath(self.directory).is_absolute()
                or ".." in PurePosixPath(self.directory).parts
                or not isinstance(self.suffix, str) or "/" in self.suffix
                or not self.target.strip() or self.target == self.replacement
                or any(len(v) > 160 or not v.isprintable() for v in
                       (self.target, self.replacement) if v)):
            raise ValueError("invalid literal check")
        if self.kind == "qualified" and (self.suffix not in call_sites.SUFFIXES
                or not call_sites.valid(self.target) or not call_sites.valid(self.replacement)):
            raise ValueError("invalid qualified call check")

    @property
    def title(self):
        if self.replacement:
            if self.target.endswith("(") and self.replacement.endswith("("):
                return f"Use {self.replacement}…) instead of {self.target}…)"
            return f"Use {self.replacement} instead of {self.target}"
        return f"Never include {self.target}"

    def applies(self, path):
        return (PurePosixPath(path).suffix == self.suffix
                and PurePosixPath(self.directory) in PurePosixPath(path).parents)

    def violations(self, text):
        if self.kind == "qualified":
            return call_sites.sites(text, self.suffix).get(self.target, [])
        # Replacing "http" with "https" must not flag the preferred spelling.
        if self.replacement and self.target in self.replacement:
            text = text.replace(self.replacement, "\x00")
        return [n for n, line in enumerate(text.splitlines(), 1) if self.target in line]


def decode(text):
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("expected a check object")
    cls = {"regression": Regression, "literal": Literal, "qualified": Literal, "setting": Setting}.get(data.get("kind"), Rule)
    return cls(**data)


def canonical(rule):
    data = asdict(rule)
    if "directory" in data:
        data["directory"] = str(PurePosixPath(rule.directory))
    if isinstance(rule, Setting):
        data["path"] = str(PurePosixPath(rule.path))
    return json.dumps(data, sort_keys=True)


def _conflicts(candidates, rule, skip):
    def clashes(other):
        if type(other) is not type(rule) or (other.kind != rule.kind and not isinstance(rule, Literal)):
            return False
        if isinstance(rule, Setting):
            return (PurePosixPath(rule.path) == PurePosixPath(other.path) and rule.key == other.key
                    and canonical(rule) != canonical(other))
        if isinstance(rule, Regression):
            return rule.test == other.test and (rule.content_hash, rule.command_hash) != (
                other.content_hash, other.command_hash)
        if rule.kind not in ("literal", "call", "qualified") or getattr(rule, "suffix", "") != getattr(other, "suffix", ""):
            return False
        a, b = PurePosixPath(rule.directory), PurePosixPath(other.directory)
        return (a.is_relative_to(b) or b.is_relative_to(a)) and (
            (rule.target == other.target and rule.replacement != other.replacement)
            or rule.target == other.replacement or rule.replacement == other.target)

    return [entry["entry_id"] for other, entry in candidates
            if entry["entry_id"] != skip and clashes(other)]


def conflicts(bank, scope, rule, skip=None):
    if not isinstance(rule, Regression) or not skip:
        return _conflicts(entries(bank, scope), rule, skip)
    # A previous choice may be reactivated later. Check both directions.
    from kaos.harness.regression import review_proof
    current = list(entries(bank, scope))
    clashes = _conflicts(current, rule, skip) + _review_conflicts(bank, bank.get(skip))
    clashes.extend(item["entry_id"] for old, item in current if isinstance(old, Regression)
                   and skip in review_proof(bank, item).get("review_against", ()))
    return sorted(set(clashes))


def _review_conflicts(bank, item):
    from kaos.harness.regression import review_proof
    if not item:
        return []
    return [eid for eid in review_proof(bank, item).get("review_against", ())
            if (old := bank.get(eid)) and old["scope"] == item["scope"] and old["status"] == "active"]


def _keys(rule):
    if isinstance(rule, Setting):
        yield ("setting", PurePosixPath(rule.path), rule.key)
    elif isinstance(rule, Regression):
        yield ("regression", rule.test)
    elif rule.kind in ("literal", "call", "qualified"):
        for token in (rule.target, rule.replacement):
            if token:
                yield ("literal" if isinstance(rule, Literal) else rule.kind, getattr(rule, "suffix", ""), token)


class ConflictIndex:
    """Reuse one active snapshot for a batch. Never cache across approvals."""
    def __init__(self, active):
        self.rows = list(active)
        self.lookup = {}
        for position, (rule, _) in enumerate(self.rows):
            for key in _keys(rule):
                self.lookup.setdefault(key, []).append(position)

    def find(self, rule, skip=None):
        candidates = {i for key in _keys(rule) for i in self.lookup.get(key, ())}
        return _conflicts((self.rows[i] for i in sorted(candidates)), rule, skip)


def reuse(bank, source, target, eid):
    """A user can propose a data-only rule in another project. Never copy test code or evidence."""
    item = bank.get(eid)
    if (source == target or not item or item["scope"] != source or item["kind"] != "check"
            or item["status"] != "active" or isinstance(decode(item["text"]), Regression)):
        raise ValueError("Select an active source or settings check in another project.")
    result = bank.apply(target, dict(operation="ADD", layer="record", kind="check",
        subject=item["subject"], text=item["text"], status="pending", copied_from=eid))
    if not result.accepted:
        raise ValueError(result.reason)
    return describe(decode(item["text"]), bank.get(result.entry_id))


def _literal_candidates(text):
    for m in _TEXT.finditer(re.sub(r"```.*?(?:```|$)", "", text, flags=re.S)):
        yield m[2] or m[3] or m[5], m[1] or m[4] or ""


def entries(bank, scope, status="active"):
    from kaos.harness.plasticity import check_rank
    items = bank.entries(scope, kind="check", status=status, limit=-1)
    for item in sorted(items, key=check_rank, reverse=True):
        rule = decode(item["text"])
        yield rule, item


def describe(rule, entry):
    info = dict(title=rule.title, kind=rule.kind, file=entry["subject"],
                status=entry["status"], entry_id=entry["entry_id"])
    if isinstance(rule, Regression):
        return dict(info, directory=".", scope="Project test suite", type="Behavior")
    if isinstance(rule, Setting):
        return dict(info, directory=str(PurePosixPath(rule.path).parent),
                    scope="Field · " + rule.key, type="Setting")
    suffix = rule.suffix if isinstance(rule, Literal) else ".py"
    pattern = (rule.directory + "/" if rule.directory != "." else "") + "**/*" + suffix
    return dict(info, directory=rule.directory, scope=pattern if suffix else "Extensionless files in " + rule.directory,
                type="Qualified call" if rule.kind == "qualified" else "Exact text" if isinstance(rule, Literal) else "Python")


def _source(workspace, path, snapshot=None):
    if snapshot:
        ref = f"{snapshot}:{path}"
        size = workspace._shadow("cat-file", "-s", ref, check=False)
        if size.returncode or int(size.stdout) > MAX_BYTES:
            return None
        source = workspace._shadow("cat-file", "blob", ref).stdout
    else:
        file = workspace.resolve(path)
        if not file.exists():
            return None
        if not file.is_file() or file.stat().st_size > MAX_BYTES or (workspace.root / path).is_symlink():
            raise ValueError("not a regular source file under 512 KB")
        source = file.read_text(encoding="utf-8-sig")
    if "\x00" in source:
        raise ValueError("binary file")
    return source


def _parse(workspace, path, snapshot=None):
    source = _source(workspace, path, snapshot)
    return ast.parse(source) if source is not None else None


_PARSE_ERRORS = (OSError, ValueError, RuntimeError, SyntaxError, subprocess.SubprocessError)


def learn(session, snapshot, changed, text, mode, *, proposals=None):
    if mode == "off":
        return []
    patterns = list(dict.fromkeys(candidates(text)))
    literals = list(_literal_candidates(text))
    words = settings_checks.mentions(text)
    values = settings_checks.explicit_values(text) if words else None
    if not patterns and not literals and not words:
        return []
    saved = []

    def identity(rule):
        # Python considers True and 1 equal. Typed setting checks do not.
        return (rule, type(rule.expected)) if isinstance(rule, Setting) else rule

    known = {identity(rule): item for rule, item in entries(session.bank, session.scope, None)}

    def save(rule, path, line):
        key = identity(rule)
        if key in known:
            item = known[key]
            if proposals is not None and item["status"] in ("pending", "rejected"):
                proposals.append((path, rule, item["entry_id"]))
            return
        proof = session._journal("check_proof", dict(
            snapshot=snapshot, path=path, line=line, rule=asdict(rule)))
        res = session.bank.add(session.scope, "record", json.dumps(asdict(rule), sort_keys=True),
                               kind="check", subject=path, session_id=session.agent_id,
                               source_events=[proof] if proof else [],
                               status="pending" if mode == "review" else "active")
        if res.accepted:
            item = known[key] = session.bank.get(res.entry_id)
            if proposals is not None and item["status"] == "pending":
                proposals.append((path, rule, res.entry_id))
            saved.append(describe(rule, item))

    for path in changed:
        if literals or (words and path.endswith(settings_checks.SUFFIXES)):
            try:
                original = _source(session.workspace, path, snapshot)
                edited = _source(session.workspace, path)
                if original is not None and edited is not None:
                    if words and path.endswith(settings_checks.SUFFIXES):
                        for rule in settings_checks.learn(path, original, edited, words, values):
                            save(rule, path, 1)
                    for target, replacement in literals:
                        file = PurePosixPath(path)
                        rule = Literal("literal", str(file.parent), file.suffix, target, replacement)
                        if (rule.violations(original) and not rule.violations(edited)
                                and (not replacement or edited.count(replacement) > original.count(replacement))):
                            save(rule, path, rule.violations(original)[0])
            except _PARSE_ERRORS:
                pass
        if not path.endswith(".py") or not patterns:
            continue
        try:
            old = _parse(session.workspace, path, snapshot)
            new = _parse(session.workspace, path)
        except _PARSE_ERRORS:
            continue
        if old is None or new is None:
            continue
        for pattern in patterns:
            try:
                rule = Rule(str(PurePosixPath(path).parent), *pattern)
            except ValueError:
                continue
            if not list(rule.violations(old)) or list(rule.violations(new)):
                continue
            if rule.replacement:
                preferred = Rule(rule.directory, "call", rule.replacement)
                if not list(preferred.violations(new)):
                    continue
            # A required keyword needs a passing example, not a deleted call.
            if rule.keyword and not list(Rule(rule.directory, "call", rule.target).violations(new)):
                continue
            save(rule, path, min(rule.violations(old)))
    return saved


def _save_reviews(session, reviews):
    if reviews != session.check_reviews:
        session.afs.set_state(session.agent_id, "check_reviews", reviews)
        session.check_reviews = reviews


def remember_reviews(session, changed, proposals, hits):
    """Remember failing paths for session checks, with conflicting IDs only for proven reversals."""
    if not hits and not session.check_reviews:
        return
    touched = set(changed)
    reviews = {p: {} if p in touched else rules for p, rules in session.check_reviews.items()}
    by_path = {}
    for hit in hits:
        path = hit["path"]
        if path in touched:
            reviews.setdefault(path, {})
            by_path.setdefault(path, set()).add(hit["entry_id"])
    if proposals and by_path:
        active = ConflictIndex(entries(session.bank, session.scope))
        for path, rule, eid in proposals:
            for clash in by_path.get(path, set()).intersection(active.find(rule)):
                reviews[path].setdefault(clash, []).append(eid)
    _save_reviews(session, reviews)


def session_paths(session):
    """Reverting to the session's starting bytes can itself break a newer rule."""
    changed = session.workspace.changed_files(session.start_snapshot)
    return sorted(set(changed).union(session.check_reviews))


def flag_reviews(session, report, *, recheck=False):
    """Show active conflicts and return true only if they explain every failure."""
    from kaos.harness.regression import pending_reviews
    decisions, exact = pending_reviews(session, report)
    if not session.check_reviews and not decisions:
        return False
    if recheck and not report["problems"]:
        # Preserve path coverage, but never excuse a later regression with an old decision.
        _save_reviews(session, {path: {} for path in session.check_reviews})
        return False
    alternatives = {eid for ids in decisions.values() for eid in ids}
    covered = len(exact)
    for hit in report["hits"]:
        ids = session.check_reviews.get(hit["path"], {}).get(hit["entry_id"])
        if ids:
            alternatives.update(ids)
            covered += 1
    if not alternatives:
        return False
    report["review_required"] = sorted(alternatives)
    report["note"] = ("Check review required. The edit conflicts with an active check. "
                      "Kaos kept your edit and paused automatic repair. "
                      "Open Learning to compare the checks before continuing.")
    if decisions.keys() - exact:
        report["note"] = ("A previously saved test failed again while its replacement is pending. "
                          "Kaos paused automatic repair. Compare the tests in Learning, "
                          "then verify the latest changes.")
    return covered == len(report["problems"]) == len(report["hits"]) + len(report.get("missing_checks", ()))


class _ScanIndex:
    """Index one ranked snapshot. Never reuse an old scope, status or ranking."""

    def __init__(self, rows):
        self.rows = list(rows)
        self.files = {}
        self.directories = {}
        for rank, (rule, _) in enumerate(self.rows):
            if isinstance(rule, Regression):
                continue
            if isinstance(rule, Setting):
                self.files.setdefault(rule.path, []).append(rank)
            else:
                # Python rules use endswith(".py"), even for a file named ".py".
                # Literal checks use pathlib suffixes, including the empty suffix.
                suffix = None if isinstance(rule, Rule) else rule.suffix
                key = PurePosixPath(rule.directory), suffix
                self.directories.setdefault(key, []).append(rank)

    def applicable(self, path):
        hits = list(self.files.get(path, ()))
        if self.directories:
            file = PurePosixPath(path)
            suffix = file.suffix
            python = path.endswith(".py")
            for parent in file.parents:
                hits.extend(self.directories.get((parent, suffix), ()))
                if python:
                    hits.extend(self.directories.get((parent, None), ()))
        # Settings and rules from multiple ancestor directories can interleave.
        return [self.rows[rank] for rank in sorted(hits)]


def scan(session, paths):
    """Scan changed text, configuration and Python files. Project tests run separately."""
    index = _ScanIndex(entries(session.bank, session.scope))
    hits = []
    checked = 0
    problems = []
    for path in sorted(set(paths)):
        applicable = index.applicable(path)
        if not applicable:
            continue
        try:
            source = _source(session.workspace, path)
            if source is None:
                applicable = [(r, e) for r, e in applicable if isinstance(r, Setting)]
            sites = (call_sites.sites(source, PurePosixPath(path).suffix)
                     if any(r.kind == "qualified" for r, _ in applicable) else {})
            tree = ast.parse(source) if any(isinstance(r, Rule) for r, _ in applicable) else None
            data = settings_checks.parse(path, source) if any(isinstance(r, Setting) for r, _ in applicable) else None
        except _PARSE_ERRORS:
            problems.append(f"{path} could not be checked. Check file size, encoding and syntax.")
            continue
        checked += len(applicable)
        for rule, entry in applicable:
            value = data if isinstance(rule, Setting) else source if isinstance(rule, Literal) else tree
            lines = (sites.get(rule.target, []) if rule.kind == "qualified"
                     else sorted(set(rule.violations(value))))
            if lines:
                hits.append(dict(entry_id=entry["entry_id"], path=path, line=lines[0]))
                problems.append(f"{path}:{lines[0]}  {rule.title}")
    return {"checked": checked, "problems": problems, "hits": hits}


def timeline(afs, scope, cwd=None):
    """Recent observed recurrences for the Learning panel, by rule id."""
    import collections

    from kaos.harness.plasticity import check_verdicts
    bank = MemoryBank(afs._get_conn)
    from kaos.harness import shared
    team = shared.evidence(shared.home(cwd)) if cwd else {}
    verdicts = check_verdicts(bank, scope)
    found = collections.defaultdict(list)
    for payload, at, event_id in afs.conn.execute(
            "SELECT e.payload,e.timestamp,e.event_id FROM events e JOIN harness_sessions s "
            "ON e.agent_id=s.session_id WHERE s.scope=? AND e.event_type='project_check' "
            "ORDER BY e.event_id DESC LIMIT 200", (scope,)):
        report = json.loads(payload)
        for hit in report.get("recurrences", []):
            found[hit["entry_id"]].append(dict(file=hit["path"], line=hit["line"],
                                               fixed=hit["fixed"], at=at, event_id=event_id, impact=report.get("impact")))

    def origin(item):
        row = afs.conn.execute("SELECT payload FROM memory_bank_ops WHERE op_id = ?",
                               (item["created_op"],)).fetchone()
        return json.loads(row[0]) if row else {}

    result = []
    rows = list(entries(bank, scope, ("active", "pending", "rejected")))
    index = ConflictIndex((r, e) for r, e in rows if e["status"] == "active")
    for rule, item in rows:
        verdict = verdicts.get(item["entry_id"], {})
        src = origin(item)
        clashes = index.find(rule, item["entry_id"]) if item["status"] in ("pending", "rejected") else []
        if isinstance(rule, Regression) and item["status"] == "pending":
            clashes = sorted(set(clashes + _review_conflicts(bank, item)))
        result.append(dict(describe(rule, item), author=src.get("team",{}).get("author"),
                           observations=src.get("observations", []),
                           team=team.get(item["entry_id"]), copied=bool(src.get("copied_from")),
                           recent=found[item["entry_id"]][:8],
                           conflicts=clashes, review_required=item["status"] == "pending" and bool(clashes),
                           false_alarms=verdict.get("false_alarms", 0),
                           timed_pairs=verdict.get("timed_pairs", 0),
                           evaluation_ms=verdict.get("evaluation_ms", 0),
                           pairs=item["credit_n"], improved=item["wins"],
                           worse=item["wins"] - round((item["credit"] or 0) * item["credit_n"]),
                           reason=verdict.get("reason"), retired=verdict.get("retired", False)))
    return result


def false_alarm(afs, scope, entry_id, event_id):
    """Keep human feedback separate from controlled before/after measurements."""
    row = next((r for r in timeline(afs, scope) if r["entry_id"] == entry_id), None)
    if (not row or row["status"] != "active" or not row["recent"]
            or type(event_id) is not int or row["recent"][0]["event_id"] != event_id):
        raise ValueError("Review the latest result of an active project check.")
    bank = MemoryBank(afs._get_conn)
    if afs.conn.execute(
            "SELECT 1 FROM memory_bank_ops WHERE target_entry=? AND operation='STATUS' "
            "AND accepted=1 AND json_extract(payload,'$.false_alarm')=?",
            (entry_id, event_id)).fetchone():
        raise ValueError("This result was already flagged.")
    result = bank.apply(scope, dict(operation="STATUS", target=entry_id, status="pending",
                                    false_alarm=event_id))
    if not result.accepted:
        raise ValueError(result.reason)
    return dict(entry_id=entry_id, status="pending")
