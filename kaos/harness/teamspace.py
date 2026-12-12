"""A team space: a small private git repository that belongs to a team.

The code repository is for code. The team space holds who is on the team,
which projects the team works on, and what the team's agents learned in each:

    team.json                              name, how sharing works
    members.json                           who is on the team
    projects/<key>/project.json            a project: its name and how to recognise it
    projects/<key>/memory/<month>/<op>.json   that project's shared memory

Each person has a clone under ``KAOS_HOME/teams/<team id>/``. KAOS pulls it
when a conversation starts and commits and pushes what a person shares, with
the person's own git sign-in. Files are only ever added, so two people
pushing at once do not conflict.

Being on the team means being able to read and write the team space. Inviting
someone gives them that on GitHub (``gh``, after the person confirms) and
writes them into ``members.json``; they then run ``kaos team join <link>``.

A project is recognised on a teammate's computer by its code repository's
remote and the folder inside it, so opening the same project anywhere links
it by itself.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from kaos._ids import new_ulid
from kaos.harness import projects

_URL = re.compile(r"^(https://|ssh://|git@[\w.\-]+:)[\w.\-/~@:+%]+$")
_USER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9\-]{0,38})$")
_KEY = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")
_ENV = {"GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1"}
_push_lock = threading.Lock()


class SpaceError(Exception):
    pass


def _home() -> Path:
    return Path(os.environ.get("KAOS_HOME") or Path.home() / ".kaos")


def _run(argv: list[str], cwd: Path | str | None = None, timeout: int = 60,
         stdin: str | None = None) -> tuple[int, str]:
    try:
        r = subprocess.run(argv, cwd=str(cwd) if cwd else None, capture_output=True, text=True,
                           timeout=timeout, env={**os.environ, **_ENV}, input=stdin,
                           stdin=None if stdin is not None else subprocess.DEVNULL)
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.SubprocessError) as e:
        return 1, f"{type(e).__name__}: {e}"


def _git(cwd: Path | str, *args: str, timeout: int = 60) -> tuple[int, str]:
    return _run(["git", "-c", "core.hooksPath=/dev/null", *args], cwd, timeout)


# ── this computer's teams ───────────────────────────────────────────

def _registry() -> Path:
    return _home() / "teams.json"


def spaces() -> list[dict]:
    """The teams this person is on, on this computer."""
    try:
        rows = json.loads(_registry().read_text(encoding="utf-8")).get("teams") or []
    except (OSError, ValueError, AttributeError):
        rows = []
    return [r for r in rows if isinstance(r, dict) and r.get("team_id")
            and Path(str(r.get("dir") or "")).is_dir()]


def _remember(space: dict) -> None:
    rows = [s for s in spaces() if s["team_id"] != space["team_id"]] + [space]
    path = _registry()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"teams": rows}, indent=2), encoding="utf-8")


def space(team_id: str) -> dict | None:
    return next((s for s in spaces() if s["team_id"] == team_id
                 or s["name"].lower() == team_id.lower()), None)


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def settings(sp: dict) -> dict:
    raw = _read(Path(sp["dir"]) / "team.json", {})
    raw = raw if isinstance(raw, dict) else {}
    share = (raw.get("memory") or {}).get("share") if isinstance(raw.get("memory"), dict) else None
    return {"team_id": sp["team_id"], "name": str(raw.get("name") or sp["name"])[:80],
            "memory": {"share": share if share in ("auto", "ask", "off") else "auto"},
            "claims": raw.get("claims") is not False,
            "organisation": raw.get("organisation") if isinstance(raw.get("organisation"), str)
            else None}


# ── who am I ────────────────────────────────────────────────────────

def github_login() -> str | None:
    """This person's GitHub name, from their own ``gh`` sign-in."""
    if not shutil.which("gh"):
        return None
    rc, out = _run(["gh", "api", "user", "--jq", ".login"], timeout=20)
    out = out.strip().splitlines()[-1] if out.strip() else ""
    return out if rc == 0 and _USER.match(out) else None


def owners() -> list[dict]:
    """Where this person can put a team's repository: their own GitHub account
    and the organisations they belong to. ``[{"login", "kind"}]``, their own
    account first; empty without a signed-in ``gh``."""
    me = github_login()
    if me is None:
        return []
    out = [{"login": me, "kind": "you"}]
    rc, text = _run(["gh", "api", "user/orgs", "--jq", ".[].login"], timeout=20)
    if rc == 0:
        out += [{"login": o, "kind": "organisation"} for o in text.split() if _USER.match(o)]
    return out[:50]


def _me(cwd: Path | str) -> dict:
    name = os.environ.get("GIT_AUTHOR_NAME") or _git(cwd, "config", "user.name")[1].strip() \
        or os.environ.get("USER") or "someone"
    return {"name": " ".join(name.split())[:60], "github": github_login()}


# ── create, join ────────────────────────────────────────────────────

def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "team"


def create(name: str, url: str | None = None, owner: str | None = None) -> dict:
    """Start a team. With ``url`` the team space is that (empty) repository;
    without it a private repository is made on GitHub with the person's ``gh``
    sign-in, under ``owner``: their own account, or an organisation they
    belong to (a company's team belongs in the company's organisation, where
    it outlives any one person's account). The caller has asked the person."""
    name = " ".join(name.split())[:80]
    if not name:
        raise SpaceError("A team needs a name.")
    if url is None:
        login = github_login()
        if login is None:
            raise SpaceError(
                "Making the team's repository needs GitHub's command line tool, signed in "
                "(`gh auth login`). Or make an empty private repository yourself and pass "
                "its link: kaos team create \"" + name + "\" --url <link>")
        allowed = [o["login"] for o in owners()] or [login]
        if owner and owner not in allowed:
            raise SpaceError(f"You cannot create repositories for '{owner}' with this GitHub "
                             f"sign-in. Choose one of: {', '.join(allowed)}.")
        repo = f"{owner or login}/{_slug(name)}-kaos-team"
        rc, out = _run(["gh", "repo", "create", repo, "--private", "--description",
                        f"KAOS team space: {name}"], timeout=60)
        if rc != 0:
            raise SpaceError(f"GitHub did not create {repo}: {out[-300:]}")
        url = f"https://github.com/{repo}.git"
    elif not _URL.match(url):
        raise SpaceError("The link must look like https://github.com/owner/repo.git or "
                         "git@github.com:owner/repo.git.")
    team_id = new_ulid()
    d = _home() / "teams" / team_id
    d.parent.mkdir(parents=True, exist_ok=True)
    rc, out = _git(d.parent, "clone", "-q", url, str(d), timeout=120)
    if rc != 0:
        raise SpaceError(f"Could not reach {url} with your git sign-in: {out[-300:]}")
    if (d / "team.json").exists():
        shutil.rmtree(d, ignore_errors=True)
        raise SpaceError("That repository already holds a team. Join it instead: "
                         f"kaos team join {url}")
    who = _me(d)
    _write(d / "team.json", {"v": 1, "team_id": team_id, "name": name,
                             "memory": {"share": "auto"}, "claims": True})
    _write(d / "members.json", [{"name": who["name"], "github": who["github"],
                                 "role": "owner", "added_at": int(time.time())}])
    (d / "README.md").write_text(
        f"# {name}\n\nThis is a KAOS team space: who is on the team, the projects it works "
        "on, and what its agents learned in each. KAOS reads and writes it; `kaos team` shows "
        "it in plain words.\n", encoding="utf-8")
    _git(d, "checkout", "-q", "-B", "main")
    _git(d, "add", "-A")
    rc, out = _git(d, "-c", f"user.name={who['name']}", "-c", "user.email=kaos@localhost",
                   "commit", "-q", "-m", f"Start the team {name}")
    rc2, out2 = _git(d, "push", "-q", "-u", "origin", "main", timeout=120)
    if rc != 0 or rc2 != 0:
        shutil.rmtree(d, ignore_errors=True)
        raise SpaceError(f"Could not write to {url}: {(out2 or out)[-300:]}")
    sp = {"team_id": team_id, "name": name, "url": url, "dir": str(d)}
    _remember(sp)
    return sp


def join(url: str) -> dict:
    """Join a team from the link a teammate sent. Works once they have given
    this person access to the team space."""
    if not _URL.match(url):
        raise SpaceError("The link must look like https://github.com/owner/repo.git or "
                         "git@github.com:owner/repo.git.")
    for sp in spaces():
        if sp["url"] == url:
            pull(sp)
            return sp
    tmp = _home() / "teams" / f"joining-{new_ulid()}"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    rc, out = _git(tmp.parent, "clone", "-q", url, str(tmp), timeout=120)
    if rc != 0:
        raise SpaceError("Could not open the team space with your git sign-in. Ask the "
                         f"person who invited you to check the invitation. ({out[-200:]})")
    raw = _read(tmp / "team.json", {})
    team_id = str(raw.get("team_id") or "") if isinstance(raw, dict) else ""
    if not _KEY.match(team_id):
        shutil.rmtree(tmp, ignore_errors=True)
        raise SpaceError("That repository is not a KAOS team space.")
    d = tmp.parent / team_id
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)
    tmp.rename(d)
    sp = {"team_id": team_id, "name": str(raw.get("name") or "team")[:80], "url": url,
          "dir": str(d)}
    _remember(sp)
    # write this person into the list if the inviter only knew their GitHub name
    who = _me(d)
    rows = members(sp)
    mine = next((m for m in rows if who["github"] and
                 str(m.get("github") or "").lower() == who["github"].lower()), None)
    if mine is None:
        rows.append({"name": who["name"], "github": who["github"], "role": "member",
                     "added_at": int(time.time())})
    elif mine.get("name") in (None, "", mine.get("github")):
        mine["name"] = who["name"]
    mine_changed = mine is None or mine.get("joined_at") is None
    if mine is not None:
        mine["joined_at"] = int(time.time())
    if mine_changed:
        _write(d / "members.json", rows)
        publish(sp, f"{who['name']} joined")
    return sp


def leave(sp: dict) -> None:
    """Forget a team on this computer. Access on GitHub is not changed."""
    for p in projects.everything():
        if (p.get("team") or {}).get("team_id") == sp["team_id"]:
            projects.link(p["id"], None)
    rows = [s for s in spaces() if s["team_id"] != sp["team_id"]]
    _registry().write_text(json.dumps({"teams": rows}, indent=2), encoding="utf-8")
    shutil.rmtree(sp["dir"], ignore_errors=True)


# ── keeping the clone current ───────────────────────────────────────

def pull(sp: dict, timeout: int = 45) -> bool:
    if not _push_lock.acquire(timeout=timeout):
        return False
    try:
        return _git(sp["dir"], "pull", "-q", "--rebase", "--autostash", timeout=timeout)[0] == 0
    finally:
        _push_lock.release()


def publish(sp: dict, message: str, timeout: int = 60) -> bool:
    """Commit what changed in the team space and push it. Files there are only
    added (or are this person's own), so a rebase on a teammate's push applies
    cleanly; it is tried twice."""
    d = sp["dir"]
    with _push_lock:
        _git(d, "add", "-A")
        if _git(d, "diff", "--cached", "--quiet")[0] == 0:
            return True
        who = os.environ.get("GIT_AUTHOR_NAME") or _git(d, "config", "user.name")[1].strip() \
            or "kaos"
        rc, _ = _git(d, "-c", f"user.name={who}", "-c", "user.email=kaos@localhost",
                     "commit", "-q", "-m", message[:200])
        if rc != 0:
            return False
        for _ in range(2):
            if _git(d, "push", "-q", timeout=timeout)[0] == 0:
                return True
            _git(d, "pull", "-q", "--rebase", timeout=timeout)
        return False


def publish_soon(sp: dict, message: str) -> threading.Thread:
    """Publish without holding the conversation up. Not a daemon thread: a
    program that is exiting waits the few seconds the push takes."""
    t = threading.Thread(target=publish, args=(sp, message), name="kaos-team-publish")
    t.start()
    return t


# ── members and invitations ─────────────────────────────────────────

def members(sp: dict) -> list[dict]:
    rows = _read(Path(sp["dir"]) / "members.json", [])
    out = []
    for m in rows if isinstance(rows, list) else []:
        if isinstance(m, dict) and (m.get("github") or m.get("name")):
            out.append({"name": " ".join(str(m.get("name") or m.get("github")).split())[:60],
                        "github": str(m["github"])[:40] if m.get("github") else None,
                        "role": "owner" if m.get("role") == "owner" else "member",
                        "added_at": m.get("added_at"), "joined_at": m.get("joined_at"),
                        "invited_by": m.get("invited_by")})
    return out[:500]


def _repo_slug(url: str) -> str | None:
    m = re.search(r"github\.com[:/]([\w.\-]+/[\w.\-]+?)(?:\.git)?$", url)
    return m.group(1) if m else None


def is_owner(sp: dict) -> bool:
    login = github_login()
    rows = members(sp)
    return any(m["role"] == "owner" and login and (m["github"] or "").lower() == login.lower()
               for m in rows) or not any(m["github"] for m in rows if m["role"] == "owner")


def invite(sp: dict, github_user: str) -> dict:
    """Invite someone: give them access to the team space on GitHub and write
    them into the member list. Call only after the person agreed to exactly
    this. Returns ``{"member", "join", "github"}``; ``github`` is False when
    the access could not be given from here (the join line says what to do)."""
    user = github_user.strip().lstrip("@")
    if not _USER.match(user):
        raise SpaceError("That does not look like a GitHub user name.")
    rows = members(sp)
    if any((m["github"] or "").lower() == user.lower() for m in rows):
        raise SpaceError(f"{user} is already on the team.")
    slug, granted = _repo_slug(sp["url"]), False
    note = ""
    if slug and shutil.which("gh"):
        rc, out = _run(["gh", "api", "-X", "PUT", f"repos/{slug}/collaborators/{user}",
                        "-f", "permission=push"], timeout=45)
        granted = rc == 0
        note = "" if granted else out[-200:]
    who = _me(sp["dir"])
    rows.append({"name": user, "github": user, "role": "member",
                 "added_at": int(time.time()), "invited_by": who["name"]})
    _write(Path(sp["dir"]) / "members.json", rows)
    publish(sp, f"Invite {user}")
    return {"member": user, "github": granted, "note": note,
            "join": f"kaos team join {sp['url']}"}


def remove(sp: dict, github_user: str) -> dict:
    """Take someone off the team: remove their access on GitHub and their line
    in the member list. What they already have on their computer stays there."""
    user = github_user.strip().lstrip("@")
    rows = members(sp)
    keep = [m for m in rows if (m["github"] or m["name"]).lower() != user.lower()]
    if len(keep) == len(rows):
        raise SpaceError(f"{user} is not on the team.")
    if not any(m["role"] == "owner" for m in keep):
        raise SpaceError("A team needs at least one owner.")
    slug, revoked = _repo_slug(sp["url"]), False
    if slug and shutil.which("gh") and _USER.match(user):
        revoked = _run(["gh", "api", "-X", "DELETE", f"repos/{slug}/collaborators/{user}"],
                       timeout=45)[0] == 0
    _write(Path(sp["dir"]) / "members.json", keep)
    publish(sp, f"Remove {user}")
    return {"member": user, "github": revoked}


# ── projects of a team ──────────────────────────────────────────────

def _remote(folder: Path | str) -> tuple[str, str]:
    """How a project is recognised elsewhere: its code repository's remote
    (without protocol or sign-in) and the folder inside that repository."""
    rc, url = _run(["git", "-C", str(folder), "remote", "get-url", "origin"], timeout=10)
    rc2, top = _run(["git", "-C", str(folder), "rev-parse", "--show-toplevel"], timeout=10)
    if rc != 0 or rc2 != 0 or not url.strip():
        return "", ""
    url = url.strip().splitlines()[-1]
    norm = re.sub(r"^[a-z+]+://", "", url)
    norm = re.sub(r"^[^@/]+@", "", norm)                       # no sign-in name
    if re.match(r"^[\w.\-]+:(?!\d+/)", norm):                   # git@host:owner/repo
        norm = norm.replace(":", "/", 1)
    norm = re.sub(r"\.git$", "", norm).rstrip("/").lower()
    try:
        rel = Path(folder).resolve().relative_to(Path(top.strip().splitlines()[-1]).resolve())
    except ValueError:
        return norm, ""
    return norm, "" if str(rel) == "." else rel.as_posix()


def team_projects(sp: dict) -> list[dict]:
    out = []
    base = Path(sp["dir"]) / "projects"
    for d in sorted(base.iterdir()) if base.is_dir() else []:
        raw = _read(d / "project.json", None)
        if isinstance(raw, dict) and _KEY.match(d.name) and not d.is_symlink():
            match = [m for m in raw.get("match") or [] if isinstance(m, dict)]
            out.append({"key": d.name, "name": " ".join(str(raw.get("name") or d.name).split())[:80],
                        "match": [{"remote": str(m.get("remote") or "")[:300],
                                   "path": str(m.get("path") or "")[:300]} for m in match][:20],
                        "protect": [b for b in raw.get("protect") or [] if isinstance(b, str)][:20],
                        "dir": str(d)})
    return out


def link(sp: dict, project: dict, name: str | None = None) -> dict:
    """Make a project one of the team's. If the team already has it (same code
    repository and folder), this computer's project is tied to that one."""
    folder = project["folders"][0]
    remote, rel = _remote(folder)
    existing = next((tp for tp in team_projects(sp) if remote and any(
        m["remote"] == remote and m["path"] == rel for m in tp["match"])), None)
    if existing is None:
        key = new_ulid()
        _write(Path(sp["dir"]) / "projects" / key / "project.json", {
            "v": 1, "key": key, "name": name or project["name"],
            "match": [{"remote": remote, "path": rel}] if remote else [], "protect": []})
        (Path(sp["dir"]) / "projects" / key / "memory").mkdir(parents=True, exist_ok=True)
        (Path(sp["dir"]) / "projects" / key / "memory" / ".keep").write_text("")
        publish(sp, f"Add project {name or project['name']}")
    else:
        key = existing["key"]
    projects.link(project["id"], {"team_id": sp["team_id"], "key": key})
    return {"key": key, "new": existing is None, "recognised_by": remote or None}


def unlink(project: dict) -> None:
    projects.link(project["id"], None)


def recognise(folder: Path | str) -> tuple[dict, dict] | None:
    """A team project that is this folder, on a team this person is on."""
    remote, rel = _remote(folder)
    if not remote:
        return None
    for sp in spaces():
        for tp in team_projects(sp):
            if any(m["remote"] == remote and m["path"] == rel for m in tp["match"]):
                return sp, tp
    return None


def home_for(folder: Path | str) -> Path | None:
    """Where the shared memory of this folder's project lives: its directory
    in a team space, tying the project to it on the way when a team the person
    is on already has it. None when the project is not a team's."""
    try:
        project = projects.find(folder)
        tie = (project or {}).get("team")
        if tie:
            sp = space(tie.get("team_id") or "")
            d = Path(sp["dir"]) / "projects" / str(tie.get("key")) if sp else None
            if d is not None and (d / "project.json").is_file():
                return d
            return None
        if project is None or not spaces():
            return None
        hit = recognise(project["folders"][0])
        if hit is None:
            return None
        sp, tp = hit
        projects.link(project["id"], {"team_id": sp["team_id"], "key": tp["key"]})
        return Path(tp["dir"])
    except Exception:  # noqa: BLE001 — a team never breaks a conversation
        return None


def space_of(project_dir: Path | str) -> dict | None:
    """The team a project directory in a team space belongs to."""
    d = Path(project_dir).resolve()
    return next((s for s in spaces() if Path(s["dir"]).resolve() in d.parents), None)
