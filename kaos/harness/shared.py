"""A team's shared memory and configuration, kept in the repository.

Several people work on one repository, each with their own KAOS. What one
person's agent learns reaches the others through git, with no server:

    .kaos/team/team.json                    the team's settings
    .kaos/team/memory/2026-12/<op-id>.json  one memory-bank operation per file

A file is written once and never edited. A correction is a new file that names
the entry it replaces; a removal is a new file too. Two people therefore never
write the same file, and git merges added files without a conflict. Each KAOS
imports the files into its own bank (``sync``), where the usual selection and
rendering apply.

Trust: a file on the repository's default branch has been through the team's
review and is imported as active. A file from someone else that exists only
on an unmerged branch is imported as ``pending``. Checks require the exact
default-branch blob, including after folding, before even entering review. A team file can add text to
memory and can make permissions tighter (``protect``); it can never carry a
verify command that runs unconfirmed, an allow rule or a hook.
"""

from __future__ import annotations

import getpass
import hashlib
import json
import os
import re
import sqlite3
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from kaos._ids import new_ulid
from kaos.harness import hostos
from kaos.harness.bank import MAX_TEXT, MemoryBank

TEAM_DIR = ".kaos/team"
SHARED_KINDS = {("record", "check"), ("record", "lesson"), ("state", "fact")}
MAX_FILES = 5000
MAX_FILE_BYTES = 16_000
MAX_FOLD_BYTES = 4_000_000
_MEMBER = re.compile(r"^[0-9a-f]{10}$")
_ORG_URL = re.compile(r"^(https://|ssh://|git@[\w.\-]+:)[\w.\-/~@:+%]+$")
_ID = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")
_BRANCH = re.compile(r"^[A-Za-z0-9][\w.\-/]{0,120}$")
_SECRETS = [
    ("an AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("a GitHub token", re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_\w{20,}")),
    ("an API key", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}\b")),
    ("a Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}")),
    ("a private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("a password or secret", re.compile(
        r"(?i)\b(pass(word|wd)?|secret|token|api[_-]?key|auth)\b\s*[:=]\s*['\"]?[^\s'\"]{8,}")),
    ("a credential in a URL", re.compile(r"[a-z][a-z0-9+.\-]*://[^/\s:@]+:[^/\s:@]+@")),
    ("a long random string that looks like a key", re.compile(
        r"\b(?=[A-Za-z0-9+/_\-]*\d)(?=[A-Za-z0-9+/_\-]*[a-z])(?=[A-Za-z0-9+/_\-]*[A-Z])"
        r"[A-Za-z0-9+/_\-]{40,}\b")),
]


class TeamError(Exception):
    pass


def _local_git_env():
    # Even ls-tree -l may request missing objects in a partial clone.
    # Block transports too, including on Git versions predating NO_LAZY_FETCH.
    return {**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "",
            "GIT_NO_REPLACE_OBJECTS": "1", "GIT_TERMINAL_PROMPT": "0"}


def _git(root: Path | str, *args: str, timeout: int = 20) -> tuple[int, str]:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                           timeout=timeout, stdin=subprocess.DEVNULL, env=_local_git_env())
        return r.returncode, r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def team_dir(root: Path | str) -> Path:
    """Where a team's files are for ``root``: ``root`` itself when it is a
    project's directory in a team space, else ``.kaos/team`` inside it (a team
    kept in the code repository)."""
    root = Path(root)
    return root if (root / "project.json").is_file() else root / TEAM_DIR


def in_space(root: Path | str) -> bool:
    return (Path(root) / "project.json").is_file()


def home(folder: Path | str) -> Path:
    """The place every function here takes as ``root``, for a folder a person
    works in: its project's directory in a team space when the project is a
    team's; else the nearest folder upward that holds ``.kaos/team`` (a team
    kept in the code repository); else the folder itself (no team)."""
    try:
        from kaos.harness import teamspace
        tied = teamspace.home_for(folder)
        if tied is not None:
            return tied
    except Exception:  # noqa: BLE001
        pass
    here = Path(folder).expanduser().resolve()
    top = _git(here, "rev-parse", "--show-toplevel")[1]
    stop = Path(top) if top else here
    for cand in (here, *here.parents):
        if (cand / TEAM_DIR / "team.json").is_file():
            return cand
        if cand == stop:
            break
    return here


def published(root: Path | str, message: str) -> None:
    """Something was written under ``root``. In a team space that is committed
    and pushed now (there is no pull request to carry it); in a code
    repository it travels with the person's own commit."""
    if not in_space(root):
        return
    try:
        from kaos.harness import teamspace
        sp = teamspace.space_of(root)
        if sp is not None:
            teamspace.publish_soon(sp, message)
    except Exception:  # noqa: BLE001
        pass


def find_secret(text: str) -> str | None:
    """What kind of secret the text seems to hold, or None."""
    for what, rx in _SECRETS:
        if rx.search(text or ""):
            return what
    return None


# ── settings ────────────────────────────────────────────────────────

DEFAULTS = {"memory": {"share": "auto"}, "protect": [], "verify": None,
            "claims": True, "branches": True, "organisation": None}


def load(root: Path | str) -> dict | None:
    """The team's settings, or None when this project has no team file.
    Unknown or malformed values fall back to the defaults: the file comes
    from the repository and is not trusted to be well formed."""
    if in_space(root):
        return _load_space(Path(root))
    path = team_dir(root) / "team.json"
    try:
        if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict) or not _ID.match(str(raw.get("project_id") or "")):
        return None
    mem = raw.get("memory") if isinstance(raw.get("memory"), dict) else {}
    verify = raw.get("verify")
    return {
        "project_id": raw["project_id"],
        "name": " ".join(str(raw.get("name") or Path(root).name).split())[:80],
        "memory": {"share": mem.get("share") if mem.get("share") in ("auto", "ask", "off")
                   else "auto"},
        "protect": [b for b in (raw.get("protect") or []) if isinstance(b, str)
                    and _BRANCH.match(b)][:20] if isinstance(raw.get("protect"), list) else [],
        "verify": verify.strip() if isinstance(verify, str) and 0 < len(verify.strip()) <= 300
        and "\n" not in verify.strip() else None,
        "claims": raw.get("claims") is not False,
        "branches": raw.get("branches") is not False,
        "organisation": raw["organisation"] if isinstance(raw.get("organisation"), str)
        and _ORG_URL.match(raw["organisation"]) else None,
    }


def _load_space(root: Path) -> dict | None:
    """Settings for a project in a team space: the team's, plus the project's
    own name and protected branches. Same shape as a team kept in a repository."""
    try:
        team = json.loads((root.parent.parent / "team.json").read_text(encoding="utf-8"))
        proj = json.loads((root / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(team, dict) or not isinstance(proj, dict) or not _ID.match(root.name):
        return None
    mem = team.get("memory") if isinstance(team.get("memory"), dict) else {}
    return {
        "project_id": root.name,
        "name": " ".join(str(proj.get("name") or root.name).split())[:80],
        "team_name": " ".join(str(team.get("name") or "team").split())[:80],
        "team_id": str(team.get("team_id") or ""),
        "memory": {"share": mem.get("share") if mem.get("share") in ("auto", "ask", "off")
                   else "auto"},
        "protect": [b for b in proj.get("protect") or [] if isinstance(b, str)
                    and _BRANCH.match(b)][:20],
        "verify": None,
        "claims": team.get("claims") is not False,
        "branches": proj.get("branches") is not False,
        "organisation": team["organisation"] if isinstance(team.get("organisation"), str)
        and _ORG_URL.match(team["organisation"]) else None,
    }


def set_option(root: Path | str, key: str, value) -> dict:
    """A person changes one of the team's settings (from the CLI or the app).
    The change is an edit to the team file, reviewed like any other."""
    path = team_dir(root) / "team.json"
    if load(root) is None:
        raise TeamError("This project is not a team's yet. `kaos team` shows how to make it one.")
    if key == "organisation" and value is not None and not _ORG_URL.match(str(value)):
        raise TeamError("The organisation is a git URL, like "
                        "https://github.com/acme/standards.git or git@github.com:acme/standards.git.")
    if key not in ("organisation", "claims", "branches", "verify", "protect", "name"):
        raise TeamError(f"'{key}' is not a team setting.")
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw[key] = value
    path.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    team = load(root)
    if team is None:
        raise TeamError("The team file could not be read back; nothing was changed.")
    return team


def default_branch(root: Path | str) -> str | None:
    """The branch merged work lands on: what the remote calls HEAD, else
    main or master."""
    rc, out = _git(root, "symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD")
    if rc == 0 and out.startswith("origin/"):
        return out[len("origin/"):]
    for name in ("main", "master"):
        if _git(root, "rev-parse", "--verify", "-q", f"refs/remotes/origin/{name}")[0] == 0 \
                or _git(root, "rev-parse", "--verify", "-q", f"refs/heads/{name}")[0] == 0:
            return name
    return None


def default_ref(root: Path | str) -> str | None:
    """A ref holding the reviewed state: the remote's default branch when
    there is a remote, else the local one."""
    name = default_branch(root)
    if not name:
        return None
    for ref in (f"refs/remotes/origin/{name}", f"refs/heads/{name}"):
        if _git(root, "rev-parse", "--verify", "-q", ref)[0] == 0:
            return ref
    return None


def init(root: Path | str, name: str | None = None) -> dict:
    """Start a team in this repository. Writes the team file; committing it
    is what gives it to everyone else."""
    root = Path(root)
    if _git(root, "rev-parse", "--is-inside-work-tree")[1] != "true":
        raise TeamError("This folder is not a git repository. A team shares through git: "
                        "run `git init` first.")
    existing = load(root)
    if existing:
        return existing
    branch = default_branch(root) or _git(root, "symbolic-ref", "--short", "-q", "HEAD")[1]
    data = {"v": 1, "project_id": new_ulid(), "name": name or root.name,
            "memory": {"share": "auto"},
            "protect": [branch] if branch and _BRANCH.match(branch) else [],
            "verify": None, "claims": True, "branches": True}
    d = team_dir(root)
    (d / "memory").mkdir(parents=True, exist_ok=True)
    (d / "team.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    (d / "README.md").write_text(
        "# Team memory\n\nKAOS keeps what this team's agents learned about the project "
        "here, one small file per item. Files are added, never edited, so they do not "
        "conflict in git. Review them in pull requests like code.\n\n"
        "`kaos team` shows the memory in plain words.\n", encoding="utf-8")
    return load(root) or data


def deny_rules(team: dict | None) -> list[str]:
    """Permission rules the team file adds. Only ever deny rules."""
    out = []
    for b in (team or {}).get("protect") or []:
        out += [f"git:push {b}", f"bash:git push* {b}"]
    return out


def me(root: Path | str) -> dict:
    """This person as the team sees them: the git author name and an id
    derived from the address (the address itself is never written)."""
    name = _git(root, "config", "user.name")[1]
    email = _git(root, "config", "user.email")[1]
    if not name:
        try:
            name = getpass.getuser()
        except Exception:  # noqa: BLE001
            name = "someone"
    key = (email or name).strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24] or "member"
    return {"name": " ".join(name.split())[:60], "slug": slug,
            "id": hashlib.sha256(key.encode()).hexdigest()[:10]}


# ── the files ───────────────────────────────────────────────────────

def _check_folder(root: Path | str, scope: str) -> str | None:
    """A repository team may have separate KAOS projects in subfolders.
    A private space already addresses a single linked project by id."""
    if in_space(root) or not Path(scope).is_absolute():
        return "."
    try:
        return Path(scope).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return None


def display_text(entry: dict) -> str:
    if entry.get("kind") == "check":
        from kaos.harness.checks import decode
        return decode(entry["text"]).title
    return entry["text"]


def _check_text(text: str) -> str:
    """Validate the closed rule schema and preserve spaces inside literals."""
    from dataclasses import asdict
    from kaos.harness.checks import decode
    rule = decode(text)
    data = asdict(rule)
    for value in data.values():
        if isinstance(value, str) and (not value.isprintable() or find_secret(value)):
            raise ValueError("unsafe check field")
    return json.dumps(data, sort_keys=True)


def _clean(raw: dict, stem: str) -> dict | None:
    """One operation from a file, checked. None when it is not usable."""
    if not isinstance(raw, dict) or raw.get("op_id") != stem or not _ID.match(stem):
        return None
    operation = str(raw.get("operation") or "").upper()
    op: dict = {"op_id": stem, "operation": operation,
                "author": " ".join(str(raw.get("author") or "someone").split())[:60],
                "author_id": str(raw.get("author_id") or "")[:16],
                "observed_at": str(raw.get("observed_at") or "")[:40],
                "needs_verification": bool(raw.get("needs_verification")),
                "evidence": raw.get("evidence") if isinstance(raw.get("evidence"), dict) else {}}
    if operation in ("ADD", "UPDATE"):
        text = str(raw.get("text") or "")
        if operation == "ADD" and raw.get("kind") == "check":
            try:
                text = _check_text(text)
            except (AttributeError, TypeError, ValueError, RecursionError):
                return None
        else:
            text = " ".join(text.split())
        entry_id = str(raw.get("entry_id") or "")
        if not text or len(text) > MAX_TEXT or not _ID.match(entry_id):
            return None
        op.update(text=text, entry_id=entry_id,
                  subject=" ".join(str(raw.get("subject") or "").split())[:120])
    if operation == "ADD":
        if (str(raw.get("layer")), str(raw.get("kind"))) not in SHARED_KINDS:
            return None
        op.update(layer=raw["layer"], kind=raw["kind"])
        if op["kind"] == "check":
            folder = raw.get("folder", ".")
            if not isinstance(folder, str) or not folder or not folder.isprintable():
                return None
            op["folder"] = folder
    elif operation in ("UPDATE", "STATUS"):
        target = str(raw.get("target") or "")
        if not _ID.match(target):
            return None
        op["target"] = target
        if operation == "STATUS":
            if raw.get("status") != "deleted":
                return None                     # the only status a file may set
            op.update(status="deleted", reason=str(raw.get("reason") or "")[:300])
    else:
        return None
    return op


def _matches(data: bytes, oid: str) -> bool:
    """Compare the bytes we parsed to the Git blob, allowing Git's CRLF checkout."""
    if not oid:
        return False
    for content in (data, data.replace(b"\r\n", b"\n")):
        blob = f"blob {len(content)}\0".encode() + content
        if hashlib.new("sha256" if len(oid) == 64 else "sha1", blob).hexdigest() == oid:
            return True
    return False


def ops(root: Path | str, *, blobs: dict[str, str] | None = None) -> list[dict]:
    """Every usable operation in the working tree, oldest first (ids sort by
    time). Each carries ``path`` relative to the repository."""
    base = team_dir(root) / "memory"
    out: list[dict] = []
    if not base.is_dir():
        return out
    for path in sorted(base.glob("*/*.json"))[:MAX_FILES]:
        rel = path.relative_to(root).as_posix()
        try:
            if path.is_symlink():
                continue                        # never follow a link out of the folder
            folded = path.name.startswith("fold-")
            if path.stat().st_size > (MAX_FOLD_BYTES if folded else MAX_FILE_BYTES):
                continue
            raw = path.read_bytes()
            data = json.loads(raw.decode("utf-8"))
            meta = {"path": rel}
            if blobs is not None:
                meta["reviewed"] = _matches(raw, blobs.get(rel, ""))
            if folded:
                out += [{**op, **meta} for op in _fold_ops(data)]
            elif op := _clean(data, path.stem):
                out.append({**op, **meta})
        except (OSError, ValueError, RecursionError):
            continue
    seen: set[str] = set()
    out = [o for o in sorted(out, key=lambda o: o["op_id"])
           if not (o["op_id"] in seen or seen.add(o["op_id"]))]
    return out


def _fold(path: Path, oid: str | None = None) -> dict | None:
    try:
        if path.is_symlink() or path.stat().st_size > MAX_FOLD_BYTES:
            return None
        raw = path.read_bytes()
        if oid is not None and not _matches(raw, oid):
            return None
        data = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("ops"), list) else None


def _fold_ops(data: dict) -> list[dict]:
    if not isinstance(data, dict) or not isinstance(data.get("ops"), list):
        return []
    out = []
    for raw in data["ops"][:MAX_FILES]:
        op = _clean(raw, str(raw.get("op_id") or "")) if isinstance(raw, dict) else None
        if op and op["operation"] == "ADD":     # a fold holds current entries only
            out.append(op)
    return out


def gone(root: Path | str, reviewed: dict[str, str] | None = None) -> set[str]:
    """Entry ids that folded files say were replaced or removed."""
    out: set[str] = set()
    for path in (team_dir(root) / "memory").glob("*/fold-*.json"):
        rel = path.relative_to(root).as_posix()
        data = _fold(path, reviewed.get(rel, "") if reviewed is not None else None) or {}
        if not isinstance(data.get("gone"), list):
            continue
        out |= {g for g in data.get("gone") or [] if isinstance(g, str) and _ID.match(g)}
    return out


def fold(root: Path | str) -> dict:
    """Replace the reviewed memory files with one file holding the entries
    that are current. For a person to run now and then, in one commit: other
    people's new files are untouched, so it does not conflict with them."""
    root = Path(root)
    if load(root) is None:
        raise TeamError("This project is not a team's yet. `kaos team` shows how to make it one.")
    reviewed = reviewed_paths(root)
    mine = [o for o in ops(root, blobs=reviewed) if o["reviewed"]]
    paths = sorted({o["path"] for o in mine})
    if len(paths) < 2:
        return {"folded": 0, "kept": len(live(mine)), "path": None}
    current = live(mine)
    ever = {o["entry_id"] for o in mine if o["operation"] in ("ADD", "UPDATE")}
    was_gone = gone(root, reviewed) | (ever - set(current))
    keep = ("op_id", "operation", "entry_id", "layer", "kind", "subject", "text", "author",
            "author_id", "observed_at", "evidence", "needs_verification", "folder")
    body = {"v": 1, "fold": new_ulid(),
            "ops": [{k: e[k] for k in keep if k in e}
                    for e in sorted(current.values(), key=lambda e: e["op_id"])],
            "gone": sorted(was_gone - set(current))}
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    target = team_dir(root) / "memory" / month / f"fold-{body['fold']}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for rel in paths:
        (root / rel).unlink(missing_ok=True)
    published(root, "Fold the memory files")
    return {"folded": len(paths), "kept": len(current), "path": target.relative_to(root).as_posix()}


class _IncompleteReview(Exception):
    """The cached default branch could not be read in full."""


REVIEW_NOTICE = ("Team review data is incomplete. Local checks are unchanged. "
                 "Fetch the team's missing Git files and retry sync.")


def reviewed_paths(root: Path | str, *, sizes: dict | None = None) -> dict[str, str]:
    try:
        return _reviewed_paths(root, sizes=sizes)
    except _IncompleteReview:
        return {}


def _reviewed_paths(root: Path | str, *, sizes: dict | None = None) -> dict[str, str]:
    """Map default-branch memory files to their exact Git blob IDs."""
    ref = default_ref(root)
    if not ref:
        return {}
    where = team_dir(root).relative_to(Path(root)) / "memory"
    rc, out = _git(root, "ls-tree", "-rl", ref, "--", where.as_posix())
    if rc:
        raise _IncompleteReview
    files, lengths = {}, {}
    for line in out.splitlines():
        meta, _, path = line.partition("\t")
        fields = meta.split()
        if meta.startswith("100") and path:
            if len(fields) != 4 or not fields[3].isdigit():
                # A missing blob may contain a withdrawal or another copy of
                # a still-valid check. Do not reconcile a partial snapshot.
                raise _IncompleteReview
            files[path] = fields[2]
            lengths[path] = int(fields[3])
    if sizes is not None:
        sizes.update(lengths)
    return files


def _missing_reviews(root, sizes, reviewed, verified):
    """Read only cached default-branch blobs absent or modified on this branch.

    Never fetch missing objects or import a new rule from these bytes. Bound
    each batch before asking Git for content, and verify its hash again.
    """
    present = {op["path"] for op in verified}
    batch, total = [], 0

    def read():
        try:
            result = subprocess.run(
                ["git", "--no-replace-objects", "-C", str(root), "cat-file", "--batch"],
                input="".join(f"{oid}\n" for _, oid, _ in batch).encode(),
                env=_local_git_env(), capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError) as exc:
            raise _IncompleteReview from exc
        if result.returncode:
            raise _IncompleteReview
        pos = 0
        for path, oid, size in batch:
            header = f"{oid} blob {size}\n".encode()
            if not result.stdout.startswith(header, pos):
                raise _IncompleteReview
            pos += len(header)
            raw = result.stdout[pos:pos + size]
            pos += size + 1
            if not _matches(raw, oid) or result.stdout[pos - 1:pos] != b"\n":
                raise _IncompleteReview
            try:
                data = json.loads(raw.decode("utf-8"))
            except (ValueError, RecursionError):
                continue
            if isinstance(data, dict):
                yield path, data

    base = (team_dir(root) / "memory").relative_to(root)
    count = 0
    for rel, oid in reviewed.items():
        path = Path(rel)
        if not rel.endswith(".json") or path.parent.parent != base:
            continue
        count += 1
        if count > MAX_FILES:
            raise _IncompleteReview
        if rel in present:
            continue
        size = sizes[rel]
        if size > (MAX_FOLD_BYTES if path.name.startswith("fold-") else MAX_FILE_BYTES):
            continue
        if total + size > MAX_FOLD_BYTES:
            yield from read()
            batch, total = [], 0
        batch.append((path, oid, size))
        total += size
    if batch:
        yield from read()


@dataclass
class TeamReview:
    """One consistent read for a sync and the corresponding team view."""
    paths: dict[str, str]
    local: list[dict]
    verified: list[dict]
    extra: list[dict]
    folded: set[str]
    incomplete: bool = False


def team_review(root: Path | str) -> TeamReview:
    sizes = {}
    try:
        paths = _reviewed_paths(root, sizes=sizes)
        local = ops(root, blobs=paths)
        verified = [o for o in local if o["reviewed"]]
        folded = gone(root, paths)
        extra = []
        for path, raw in _missing_reviews(root, sizes, paths, verified):
            if path.name.startswith("fold-"):
                extra.extend(_fold_ops(raw))
                if isinstance(raw.get("ops"), list) and isinstance(raw.get("gone"), list):
                    folded.update(g for g in raw["gone"] if isinstance(g, str) and _ID.match(g))
            elif op := _clean(raw, path.stem):
                extra.append(op)
    except _IncompleteReview:
        # Never combine part of a new snapshot with old local decisions.
        return TeamReview({}, ops(root, blobs={}), [], [], set(), incomplete=True)
    return TeamReview(paths, local, verified, extra, folded)


def _reviewed_checks(review, *, folder=None, exclude=None):
    """Use absent Git files only to reconcile withdrawals, never for new imports."""
    definitions, removals = {}, set()

    def consider(op):
        if op.get("kind") == "check" and (folder is None or op["folder"] == folder):
            definitions[op["entry_id"]] = op["text"]
        elif op["operation"] == "STATUS":
            removals.add(op["target"])

    for op in review.verified:
        consider(op)
    for op in review.extra:
        consider(op)
    # A normal removal must name a check in this project. Folding deliberately
    # removes the old definitions and keeps their IDs in the reviewed archive.
    removed = review.folded | (removals & definitions.keys())
    return removed, {text for eid, text in definitions.items() if eid not in removed and eid != exclude}


def _write(root: Path | str, op: dict) -> str:
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    path = team_dir(root) / "memory" / month / f"{op['op_id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"v": 1, **op}, indent=1, ensure_ascii=False) + "\n",
                    encoding="utf-8")
    return path.relative_to(root).as_posix()


def live(all_ops: list[dict]) -> dict[str, dict]:
    """The team's current entries by id, after corrections and removals."""
    entries: dict[str, dict] = {}
    withdrawn = {o["target"] for o in all_ops if o["operation"] == "STATUS"}
    for op in all_ops:
        if op["operation"] == "ADD":
            if op["kind"] == "check" and op["entry_id"] in withdrawn:
                continue  # A teammate's clock may predate the original ADD.
            entries.setdefault(op["entry_id"], dict(op))
        elif (op["operation"] == "UPDATE" and op["target"] in entries
              and entries[op["target"]]["kind"] != "check"):
            old = entries.pop(op["target"])
            entries[op["entry_id"]] = {**old, **op, "operation": "ADD",
                                       "subject": op["subject"] or old.get("subject", "")}
        elif op["operation"] == "STATUS":
            entries.pop(op["target"], None)
    return entries


def disagreements(root: Path | str) -> list[list[dict]]:
    """Facts about the same subject that say different things. The newest is
    the one in use; a person settles it by removing the others."""
    groups: dict[str, list[dict]] = {}
    for e in live(ops(root)).values():
        if e.get("layer") == "state" and e.get("subject"):
            groups.setdefault(e["subject"].lower(), []).append(e)
    return [sorted(g, key=lambda e: e["op_id"], reverse=True) for g in groups.values()
            if len({e["text"].lower() for e in g}) > 1]


def current(root: Path | str, *, review: TeamReview | None = None) -> list[dict]:
    """What team clients can show from this checkout after reviewed removals."""
    review = review or team_review(root)
    local = review.local
    checks = {o["entry_id"] for o in local if o.get("kind") == "check"}
    if not checks:
        return list(live(local).values())
    removed, _ = _reviewed_checks(review)
    # Keep proposed removals from hiding checks that still run locally.
    visible = [o for o in local if o["operation"] != "STATUS" or o["target"] not in checks]
    proposed = {o["target"] for o in local if o["operation"] == "STATUS" and not o["reviewed"]}
    result = []
    for e in live(visible).values():
        if e["kind"] == "check":
            if e["entry_id"] in removed:
                continue
            e["removal_pending"] = e["entry_id"] in proposed
        result.append(e)
    return result


def summary(root: Path | str, *, entries=None) -> dict:
    if entries is None:
        entries = current(root)
    return {"checks": sum(1 for e in entries if e["kind"] == "check"),
            "lessons": sum(1 for e in entries if e["kind"] == "lesson"),
            "facts": sum(1 for e in entries if e["kind"] == "fact"),
            "people": len({e["author_id"] or e["author"] for e in entries}),
            "disagreements": len(disagreements(root))}


# ── import into this machine's bank ─────────────────────────────────

def _seen(bank: MemoryBank, op_id: str) -> bool:
    return bank.conn.execute("SELECT 1 FROM memory_bank_ops WHERE op_id = ?",
                             (op_id,)).fetchone() is not None


def _mark(bank: MemoryBank, scope: str, op_id: str, note: dict) -> None:
    """Record that an operation needs no import here (this machine wrote it)."""
    if not _seen(bank, op_id):
        bank.apply(scope, {"operation": "NOOP", **note}, _op_id=op_id)


def sync(bank: MemoryBank, scope: str, root: Path | str, *, check_mode: str = "auto",
         review: TeamReview | None = None, checks_only: bool = False) -> dict:
    """Bring the team's files into this machine's bank. Safe to call often:
    an operation is applied once. Returns counts for the client to show."""
    out = {"imported": 0, "held": 0, "activated": 0, "removed": 0}
    team = load(root)
    if team is None:
        return out
    review = review or team_review(root)
    if review.incomplete:
        return {**out, "review_incomplete": True}
    reviewed, all_ops, verified = review.paths, review.local, review.verified
    folder = _check_folder(root, scope)
    group = [team.get("team_id"), team["project_id"]]
    removed, remaining = (_reviewed_checks(review, folder=folder)
                          if folder else (set(), set()))
    # Retire before considering new definitions. An obsolete rule must never
    # run, enter the review queue or make its replacement look conflicting.
    out["removed"] += _retire_shared_checks(bank, scope, removed, remaining, group)
    team_ids = {o["entry_id"] for o in all_ops if o["operation"] in ("ADD", "UPDATE")}
    # the organisation's entries come from its own repository, already reviewed
    # there. Its files may only refer to its own entries, and the team's to theirs.
    upper = org_ops(team)
    org_ids = {o["entry_id"] for o in upper if o["operation"] in ("ADD", "UPDATE")}
    team_ids -= org_ids
    for op in sorted(upper + all_ops, key=lambda o: o["op_id"]):
        # what this machine shared itself is already marked as seen below, so
        # an author id (which anyone can copy) is never a reason to trust a file
        from_org = bool(op.get("org"))
        trusted = from_org or op["reviewed"]
        is_check = op.get("kind") == "check"
        if checks_only and not is_check:
            continue
        if is_check and (from_org or not trusted or check_mode not in ("auto", "review")
                         or op["folder"] != folder or op["entry_id"] in removed):
            continue
        if op["operation"] == "STATUS":
            target = bank.get(op["target"])
            if not target or target["kind"] == "check":
                continue  # Check withdrawals were reconciled before import.
        pending = not trusted or (is_check and check_mode == "review")
        if not from_org and op.get("entry_id") in org_ids:
            continue                            # a team file cannot restate an org entry
        team_ids_for = org_ids if from_org else team_ids
        if _seen(bank, op["op_id"]):
            # held back earlier and merged since: it is the team's now
            if trusted and not is_check and op["operation"] in ("ADD", "UPDATE"):
                e = bank.get(op["entry_id"])
                if e and e["status"] == "pending" and e["created_op"] == op["op_id"] \
                        and _held(bank, op["op_id"]):
                    bank.set_status(scope, op["entry_id"], "active")
                    out["activated"] += 1
            continue
        try:
            if op["operation"] == "ADD":
                res = bank.apply(scope, {
                    "operation": "ADD", "layer": op["layer"], "kind": op["kind"],
                    "subject": op["subject"], "text": op["text"],
                    "status": "pending" if pending else "active",
                    "team": {"author": op["author"], "held": not trusted, "group": group},
                }, _op_id=op["op_id"], _entry_id=op["entry_id"])
            elif op["operation"] == "UPDATE":
                if op["target"] not in team_ids_for or not trusted:
                    continue                    # only the team's own entries; wait for review
                res = bank.apply(scope, {
                    "operation": "UPDATE", "target": op["target"], "text": op["text"],
                    "subject": op["subject"], "team": {"author": op["author"]},
                }, _op_id=op["op_id"], _entry_id=op["entry_id"])
            else:
                if op["target"] not in team_ids_for or not trusted:
                    continue
                res = bank.apply(scope, {"operation": "STATUS", "target": op["target"],
                                         "status": "deleted",
                                         "team": {"author": op["author"]}},
                                 _op_id=op["op_id"])
                out["removed"] += 1 if res.accepted else 0
                continue
        except sqlite3.IntegrityError:
            bank.conn.rollback()
            continue
        if res.accepted:
            if is_check and op["operation"]=="ADD":
                pending = bank.get(res.entry_id)["status"] == "pending"
            out["held" if pending else "imported"] += 1
    for gid in gone(root, reviewed):
        e = bank.get(gid)
        if e and e["scope"] == scope and e["kind"] != "check" and e["status"] in ("active", "pending") \
                and _from_team(bank, e["created_op"]):
            bank.apply(scope, {"operation": "STATUS", "target": gid, "status": "deleted",
                               "team": {"folded": True}})
            out["removed"] += 1
    _settle(bank, scope, verified, team_ids | org_ids, upper)
    return out


def _shared_here(bank, scope, group):
    """An author's share receipts survive removal of the original files."""
    ids = set()
    for (payload,) in bank.conn.execute(
            "SELECT payload FROM memory_bank_ops WHERE scope=? AND operation='NOOP' "
            "AND accepted=1", (scope,)):
        receipt = json.loads(payload).get("team") or {}
        if isinstance(receipt, dict) and receipt.get("group", group) == group:
            ids.add(receipt.get("shared"))
    return ids


def _retire_shared_checks(bank: MemoryBank, scope: str, removed: set[str],
                          remaining: set[str], group: list) -> int:
    """Keep prior failed imports in the log. Only local provenance permits removal."""
    if not removed:
        return 0
    from kaos.harness import checks
    # The bank deduplicates equivalent checks. Withdrawing one teammate's
    # copy does not withdraw another's, or reset local approval and credit.
    supported = {checks.canonical(checks.decode(text)) for text in remaining}
    targets = bank.conn.execute(
        "SELECT b.entry_id, o.payload, b.text FROM memory_bank b "
        "JOIN memory_bank_ops o ON b.created_op=o.op_id WHERE b.scope=? AND b.kind='check' "
        "AND b.status IN ('active','pending')", (scope,)).fetchall()
    shared_here = None
    count = 0
    for eid, payload, text in targets:
        if eid not in removed or checks.canonical(checks.decode(text)) in supported:
            continue
        source = json.loads(payload).get("team")
        if isinstance(source, dict) and source:
            # Earlier clients recorded team origin without a project identifier.
            if source.get("group", group) != group:
                continue
        else:
            # The author has a local ADD and a separate share receipt.
            if shared_here is None:
                shared_here = _shared_here(bank, scope, group)
            if eid not in shared_here:
                continue
        result = bank.apply(scope, {"operation": "STATUS", "target": eid, "status": "deleted",
                                    "team": {"withdrawn": True}})
        count += int(result.accepted)
    return count


def _from_team(bank: MemoryBank, op_id: str | None) -> bool:
    row = bank.conn.execute("SELECT payload FROM memory_bank_ops WHERE op_id = ?",
                            (op_id,)).fetchone() if op_id else None
    try:
        return bool(row) and "team" in json.loads(row[0])
    except (ValueError, TypeError):
        return False


def _settle(bank: MemoryBank, scope: str, reviewed_ops: list[dict], team_ids: set[str],
            upper: list[dict] | None = None) -> None:
    """One current value per subject: of the team's facts about a subject, the
    newest is the one in use, whatever order the files arrived in. A fact from
    the organisation stands above the team's."""
    groups: dict[str, list[dict]] = {}
    for src, is_org in ((reviewed_ops, False), (upper or [], True)):
        for e in live(src).values():
            if e.get("layer") == "state" and e.get("subject"):
                groups.setdefault(e["subject"].lower(), []).append({**e, "org": is_org})
    for group in groups.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda e: (e["org"], e["op_id"]))
        newest = bank.get(group[-1]["entry_id"])
        older_active = any((bank.get(e["entry_id"]) or {}).get("status") == "active"
                           for e in group[:-1])
        if newest is None:
            continue
        # displaced by an older team fact (never undo a person's own later change)
        wrongly = newest["status"] == "superseded" and newest["superseded_by"] in team_ids
        if wrongly or (newest["status"] == "active" and older_active):
            bank.set_status(scope, newest["entry_id"], "active")


def _held(bank: MemoryBank, op_id: str) -> bool:
    row = bank.conn.execute("SELECT payload FROM memory_bank_ops WHERE op_id = ?",
                            (op_id,)).fetchone()
    try:
        return bool((json.loads(row[0]).get("team") or {}).get("held")) if row else False
    except (ValueError, AttributeError):
        return False


# ── sharing ─────────────────────────────────────────────────────────

def shareable(bank: MemoryBank, scope: str, root: Path | str,
              session_id: str | None = None) -> list[dict]:
    """This person's active lessons, checks and facts the team does not have yet.
    With ``session_id``, only what that one conversation learned."""
    have = {o["entry_id"] for o in ops(root) if o["operation"] in ("ADD", "UPDATE")}
    out = []
    for layer, kind in sorted(SHARED_KINDS):
        out += [e for e in bank.entries(scope, layer=layer, kind=kind, status="active", limit=-1)
                if e["entry_id"] not in have and _ID.match(e["entry_id"])
                and (session_id is None or e["source_session"] == session_id)
                and not _from_team(bank, e["created_op"])]
    # A fold can remove a source while its equivalent is still enforced.
    # Do not publish the withdrawn ID as if it were a new local decision.
    if any(e["kind"] == "check" for e in out) and any((team_dir(root) / "memory").glob("*/fold-*.json")):
        try:
            archived = gone(root, _reviewed_paths(root))
        except _IncompleteReview:
            # Older copies may be absent because a fold retired them.
            # Leave new decisions shareable while the archive is unavailable.
            team = load(root) or {}
            archived = _shared_here(bank, scope, [team.get("team_id"), team.get("project_id")])
        out = [e for e in out if e["kind"] != "check" or e["entry_id"] not in archived]
    return sorted(out, key=lambda e: e["entry_id"])


def uncommitted(root: Path | str) -> set[str]:
    """Entry ids whose team file is not in a commit yet: sharing them can
    still be taken back by removing the file."""
    out = set()
    for op in ops(root):
        if op["operation"] in ("ADD", "UPDATE") and \
                _git(root, "cat-file", "-e", f"HEAD:./{op['path']}")[0] != 0:
            out.add(op["entry_id"])
    return out


def take_back(root: Path | str, entry_id: str) -> dict:
    """Undo a share that has not been committed: the file is removed and the
    entry is the person's own again. Once it is in a commit, others may have
    it, and ``forget`` is the way."""
    hits = [o for o in ops(root) if o["operation"] in ("ADD", "UPDATE")
            and (o["entry_id"] == entry_id or o["entry_id"].endswith(entry_id))]
    if len(hits) != 1:
        raise TeamError(f"No single team entry ends with '{entry_id}'.")
    if hits[0]["entry_id"] not in uncommitted(root):
        raise TeamError("This one is already in a commit, so teammates may have it. "
                        "Use forget to remove it for everyone.")
    if Path(hits[0]["path"]).name.startswith("fold-"):
        raise TeamError("This entry is part of a folded file; use forget.")
    (Path(root) / hits[0]["path"]).unlink(missing_ok=True)
    return {"entry": hits[0]}


def share(bank: MemoryBank, scope: str, root: Path | str,
          entry_ids: list[str] | None = None, session_id: str | None = None) -> dict:
    """Write team files for these entries (default: everything shareable, or
    with ``session_id`` everything that one conversation learned).
    Returns ``{"shared": [...], "refused": [(entry, why)], "paths": [...]}``.
    Repository files travel with the next commit. A private team space
    schedules its own commit and push."""
    team = load(root)
    if team is None:
        raise TeamError("This project is not a team's yet. `kaos team` shows how to make it one.")
    who = me(root)
    team_now = live(ops(root))
    out: dict = {"shared": [], "refused": [], "paths": []}
    for e in shareable(bank, scope, root, session_id):
        if entry_ids is not None and not any(
                e["entry_id"] == i or e["entry_id"].endswith(i) for i in entry_ids):
            continue
        secret = find_secret(e["text"]) or find_secret(e["subject"] or "")
        if secret:
            out["refused"].append((e, f"it looks like it contains {secret}"))
            continue
        text = " ".join(e["text"].split())
        if e["kind"] == "check":
            try:
                text = _check_text(e["text"])
            except (AttributeError, TypeError, ValueError, RecursionError):
                out["refused"].append((e, "unsafe check field or possible credential"))
                continue
        outcome = None
        if e["source_session"]:
            row = bank.conn.execute("SELECT outcome FROM harness_sessions WHERE session_id = ?",
                                    (e["source_session"],)).fetchone()
            outcome = row[0] if row else None
        op = {"op_id": new_ulid(), "operation": "ADD", "entry_id": e["entry_id"],
              "layer": e["layer"], "kind": e["kind"], "subject": e["subject"] or "",
              "text": text, "author": who["name"],
              "author_id": who["id"], "observed_at": e["created_at"],
              "evidence": {"outcome": outcome, "uses": e["uses"], "wins": e["wins"],
                           "credit": e["credit"]},
              "needs_verification": outcome != "pass" and not (e["credit"] or 0) > 0}
        if e["kind"] == "check":
            folder = _check_folder(root, scope)
            if not folder or find_secret(folder):
                out["refused"].append((e, "the project folder cannot be shared"))
                continue
            op["folder"] = folder
        # a newer version of something the team already has is a correction
        older = bank.conn.execute(
            "SELECT entry_id FROM memory_bank WHERE superseded_by = ?",
            (e["entry_id"],)).fetchone()
        if e["kind"] != "check" and older and older[0] in team_now:
            op.update(operation="UPDATE", target=older[0])
            del op["layer"], op["kind"]
        out["paths"].append(_write(root, op))
        _mark(bank, scope, op["op_id"], {"team": {
            "shared": e["entry_id"], "group": [team.get("team_id"), team["project_id"]]}})
        out["shared"].append(e)
    if out["shared"]:
        published(root, f"{who['name']} shared {len(out['shared'])} from a conversation")
    return out


def forget(bank: MemoryBank, scope: str, root: Path | str, entry_id: str,
           reason: str = "") -> dict:
    """Remove an entry from the team's memory, for everyone, by adding a file
    that says so. The earlier file stays in git history."""
    team_now = live(ops(root))
    hits = [e for i, e in team_now.items() if i == entry_id or i.endswith(entry_id)]
    if len(hits) != 1:
        raise TeamError(f"No single team entry ends with '{entry_id}'. `kaos team` lists them.")
    who = me(root)
    op = {"op_id": new_ulid(), "operation": "STATUS", "target": hits[0]["entry_id"],
          "status": "deleted", "reason": " ".join(reason.split())[:300],
          "author": who["name"], "author_id": who["id"],
          "observed_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    local = bank.get(op["target"])
    supported = incomplete = False
    if hits[0]["kind"] == "check":
        from kaos.harness import checks
        review = team_review(root)
        incomplete = review.incomplete
        _, remaining = _reviewed_checks(review, folder=hits[0]["folder"], exclude=op["target"])
        rule = checks.canonical(checks.decode(hits[0]["text"]))
        supported = any(checks.canonical(checks.decode(text)) == rule for text in remaining)
    path = _write(root, op)
    if local and local["kind"] == "check":
        team = load(root)
        if team and not incomplete and not supported and hits[0].get("folder") == _check_folder(root, scope):
            group = [team.get("team_id"), team["project_id"]]
            _retire_shared_checks(bank, scope, {op["target"]}, set(), group)
        _mark(bank, scope, op["op_id"], {"team": {"forgot": op["target"]}})
    elif local and hits[0]["kind"] != "check":
        bank.apply(scope, {"operation": "STATUS", "target": op["target"], "status": "deleted",
                           "team": {"author": who["name"]}}, _op_id=op["op_id"])
    else:
        _mark(bank, scope, op["op_id"], {"team": {"forgot": op["target"]}})
    published(root, f"{who['name']} removed an entry")
    return {"entry": hits[0], "path": path, "still_shared": supported, "review_incomplete": incomplete}


# ── the organisation above the team ─────────────────────────────────

def _home() -> Path:
    return Path(os.environ.get("KAOS_HOME") or Path.home() / ".kaos")


def org_dir(team: dict | None) -> Path | None:
    url = (team or {}).get("organisation")
    return _home() / "orgs" / hashlib.sha256(url.encode()).hexdigest()[:16] if url else None


def org_fetch(team: dict | None, timeout: int = 60) -> bool:
    """Get or refresh this machine's copy of the organisation's memory
    repository. Uses the person's own git sign-in; runs no code from it."""
    d = org_dir(team)
    if d is None:
        return False
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    quiet = ["-c", "core.hooksPath=/dev/null"]
    try:
        if not (d / ".git").is_dir():
            d.parent.mkdir(parents=True, exist_ok=True)
            r = subprocess.run(["git", *quiet, "clone", "-q", "--depth", "1", "--no-tags",
                                "--no-recurse-submodules", team["organisation"], str(d)],
                               capture_output=True, timeout=timeout, env=env,
                               stdin=subprocess.DEVNULL, **hostos.spawn_kwargs())
            return r.returncode == 0
        r = subprocess.run(["git", "-C", str(d), *quiet, "fetch", "-q", "--depth", "1",
                            "--no-tags", "origin", "HEAD"], capture_output=True,
                           timeout=timeout, env=env, stdin=subprocess.DEVNULL,
                           **hostos.spawn_kwargs())
        if r.returncode != 0:
            return False
        return subprocess.run(["git", "-C", str(d), *quiet, "reset", "-q", "--hard",
                               "FETCH_HEAD"], capture_output=True, timeout=timeout,
                              env=env).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def org_ops(team: dict | None) -> list[dict]:
    """The organisation's operations, from this machine's copy (empty until
    ``org_fetch`` has run once)."""
    d = org_dir(team)
    if d is None or not d.is_dir():
        return []
    return [{**o, "org": True} for o in ops(d) if o.get("kind") != "check"]


# ── evidence from every member ──────────────────────────────────────

def _evidence_dir(root: Path | str) -> Path:
    return team_dir(root) / "evidence"


def _num(v, lo: float, hi: float):
    return min(hi, max(lo, v)) if isinstance(v, (int, float)) and not isinstance(v, bool) \
        else None


def evidence(root: Path | str) -> dict[str, dict]:
    """How each team entry has done across the members who reported:
    ``{entry_id: {"members", "uses", "wins", "credit"}}``. Each member's
    newest report counts; the numbers are bounded, since anyone can write a file."""
    out: dict[str, dict] = {}
    base = _evidence_dir(root)
    if not base.is_dir():
        return out
    for member in sorted(base.iterdir())[:500]:
        if not member.is_dir() or member.is_symlink() or not _MEMBER.match(member.name):
            continue
        files = sorted(f for f in member.glob("*.json") if not f.is_symlink())
        if not files:
            continue
        try:
            if files[-1].stat().st_size > MAX_FOLD_BYTES:
                continue
            data = json.loads(files[-1].read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        entries = data.get("entries") if isinstance(data, dict) else None
        for eid, v in list(entries.items())[:MAX_FILES] if isinstance(entries, dict) else []:
            uses = _num(v.get("uses"), 0, 100_000) if isinstance(v, dict) else None
            if not _ID.match(str(eid)) or uses is None:
                continue
            wins = min(uses, _num(v.get("wins"), 0, 100_000) or 0)
            agg = out.setdefault(eid, {"members": 0, "uses": 0, "wins": 0, "_credit": []})
            agg["members"] += 1
            agg["uses"] += int(uses)
            agg["wins"] += int(wins)
            credit = _num(v.get("credit"), -1.0, 1.0)
            if credit is not None:
                agg["_credit"].append(credit)
    for agg in out.values():
        c = agg.pop("_credit")
        agg["credit"] = round(sum(c) / len(c), 3) if c else None
    return out


def record_evidence(bank: MemoryBank, scope: str, root: Path | str,
                    min_hours: float = 20) -> str | None:
    """Write this member's report on the team's entries: how often each was
    used here and how often the work then passed. At most one file in
    ``min_hours``, and none when nothing changed since the last one."""
    if load(root) is None:
        return None
    who = me(root)
    stats = {}
    for eid in live(ops(root)):
        e = bank.get(eid)
        # Check wins measure changes in test results, not successful sessions.
        # Keep these decisions local, outside the team's lesson statistics.
        if e and e["kind"] != "check" and e["scope"] == scope and (e["uses"] or e["credit"] is not None):
            stats[eid] = {"uses": e["uses"], "wins": e["wins"], "credit": e["credit"]}
    if not stats:
        return None
    mine = _evidence_dir(root) / who["id"]
    last = sorted(mine.glob("*.json"))[-1:] if mine.is_dir() else []
    now = datetime.now(timezone.utc)
    if last:
        try:
            prev = json.loads(last[0].read_text(encoding="utf-8"))
            age = now.timestamp() - float(prev.get("at_epoch") or 0)
            if prev.get("entries") == stats or age < min_hours * 3600:
                return None
        except (OSError, ValueError, TypeError):
            pass
    mine.mkdir(parents=True, exist_ok=True)
    path = mine / f"{new_ulid()}.json"
    path.write_text(json.dumps({"v": 1, "member": who["name"], "at_epoch": int(now.timestamp()),
                                "entries": stats}, indent=1) + "\n", encoding="utf-8")
    for old in sorted(mine.glob("*.json"))[:-1]:
        # this member's earlier reports are replaced by the new one; they are
        # only ever this member's files, so nobody else's change touches them
        old.unlink(missing_ok=True)
    published(root, f"{who['name']}: how the team's entries did here")
    return path.relative_to(root).as_posix()


def doubtful(root: Path | str) -> list[dict]:
    """Team entries the members' evidence speaks against: used a fair number
    of times by at least two people and mostly followed by failing work, or
    measured as harmful on average. A suggestion for a person; nothing is
    removed by itself."""
    current = live(ops(root))
    out = []
    for eid, ev in evidence(root).items():
        if eid not in current or ev["members"] < 2:
            continue
        losing = ev["uses"] >= 6 and ev["wins"] / ev["uses"] < 0.34
        harmful = ev["credit"] is not None and ev["credit"] < 0
        if losing or harmful:
            out.append({**current[eid], **ev})
    return sorted(out, key=lambda e: e["op_id"])
