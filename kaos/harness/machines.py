"""Owner-only Factory stations over existing SSH accounts. No listener or remote shell input."""

import asyncio
import json
import os
import stat
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import time
from contextlib import contextmanager

from kaos.harness.companion_link import arguments
from kaos.harness.workspace import _kaos_home
from kaos.harness.runner_factory import _limits

NAME = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]{0,39}")
MAX = 8192


def alias(value):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ValueError("Use a short computer or project name.")
    return value


@contextmanager
def registry():
    path = _kaos_home() / "factory-machines.sqlite"
    if path.is_symlink():
        raise ValueError("Invalid machine registry.")
    if not path.exists():
        try:
            path.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            pass
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or (
        os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077)
    ):
        raise ValueError("The computer registry must be private to your account.")
    db = sqlite3.connect(path)
    try:
        db.row_factory = sqlite3.Row
        db.execute(
            "CREATE TABLE IF NOT EXISTS machines(name TEXT PRIMARY KEY,host TEXT,project TEXT,revision TEXT,seen INTEGER,status TEXT)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS stations(name TEXT PRIMARY KEY,revision TEXT,settings TEXT)"
        )
        if not any(c[1] == "bundled" for c in db.execute("PRAGMA table_info(machines)")):
            db.execute("ALTER TABLE machines ADD COLUMN bundled INTEGER DEFAULT 0")
        with db:
            yield db
    finally:
        db.close()


def identity(root):
    st = root.stat()
    return [st.st_dev, st.st_ino]


def prepare_desktop():
    # Packaged apps may not be visible on a noninteractive SSH PATH.
    from kaos import setup_check

    if os.name != "posix" or not setup_check.packaged():
        return
    target = setup_check.cli_binary()
    home = _kaos_home()
    if home.resolve() != (Path.home() / ".kaos").resolve() or not target:
        raise ValueError("Use the default Kaos profile for this desktop host.")
    link = home / "factory-station"
    if link.is_symlink() and link.resolve() == target.resolve():
        return
    try:
        link.symlink_to(target)
    except FileExistsError as exc:
        raise ValueError("An existing Factory launcher points to another installation.") from exc


def enabled():
    with registry() as db:
        return [
            dict(
                name=r["name"],
                **{
                    k: v
                    for k, v in json.loads(r["settings"]).items()
                    if k in ("cwd", "model", "calls", "verify", "acceptance")
                },
            )
            for r in db.execute("SELECT name,settings FROM stations ORDER BY name")
        ]


def enable(name, cwd, model, verify, acceptance, calls, *, new_only=False):
    root = Path(cwd).resolve(strict=True)
    if (
        not root.is_dir()
        or not all(
            isinstance(v, str) and v.strip() and v.isprintable()
            for v in (model, verify, acceptance)
        )
        or verify.strip() == acceptance.strip()
    ):
        raise ValueError(
            "Choose a project, model and separate verification and acceptance commands."
        )
    _limits({}, calls)
    spec = dict(
        cwd=str(root),
        identity=identity(root),
        model=model,
        verify=verify,
        acceptance=acceptance,
        calls=calls,
    )
    with registry() as db:
        db.execute(
            ("INSERT" if new_only else "INSERT OR REPLACE") + " INTO stations VALUES(?,?,?)",
            (alias(name), secrets.token_hex(16), json.dumps(spec)),
        )
    return dict(project=name, enabled=True)


def remove(name, *, station=False):
    with registry() as db:
        count = db.execute(
            "DELETE FROM " + ("stations" if station else "machines") + " WHERE name=?",
            (alias(name),),
        ).rowcount
    return dict(removed=bool(count))


def directory():
    with registry() as db:
        return [
            dict(row)
            for row in db.execute("SELECT name,project,seen,status FROM machines ORDER BY name")
        ]


def station(name):
    with registry() as db:
        row = db.execute("SELECT * FROM stations WHERE name=?", (alias(name),)).fetchone()
    if not row:
        raise ValueError("This project is not enabled.")
    spec = json.loads(row["settings"])
    path = Path(spec["cwd"])
    if path.resolve(strict=True) != path or identity(path) != spec["identity"]:
        raise ValueError("Re-enable the changed project on this computer.")
    return row["revision"], spec


def brief(text):
    if (
        not isinstance(text, str)
        or not text.strip()
        or len(text.encode()) > 3000
        or not text.isprintable()
    ):
        raise ValueError("Write a one-line build request, up to 3,000 bytes.")
    return text.strip()


async def respond(factory, request):
    if not isinstance(request, dict):
        raise ValueError("Invalid request.")
    revision, spec = station(request.get("project"))
    if set(request) == {"project", "action"} and request["action"] == "ping":
        return dict(revision=revision)
    if (
        set(request) != {"project", "revision", "action", "goal"}
        or request["action"] != "build"
        or request["revision"] != revision
    ):
        raise ValueError("The remote project changed. Register it again.")
    goal = brief(request["goal"])
    if factory.config.get("hooks") or (factory.config.get("harness") or {}).get("hooks"):
        raise ValueError("Use an isolated runner configuration without hooks.")
    from kaos.harness.runner_factory import prepare

    plan = dict(
        cwd=spec["cwd"],
        goal=goal,
        verify=spec["verify"],
        acceptance=spec["acceptance"],
        assignments=[dict(model=spec["model"], task=goal, after=[])],
    )
    pins = prepare(factory, plan, "review", spec["calls"])
    if station(request["project"])[0] != revision:
        raise ValueError("Access revoked.")
    run = factory.start(
        **plan,
        mode="review",
        ceiling=_limits(factory.config, spec["calls"])[0],
        approved_tree=pins["base"],
    )
    result = await factory.wait(run["id"])
    return dict(revision=revision, run=result["id"], state=result["state"])


async def exchange(host, request, *, bundled=False):
    # A single fixed command. No strings from a project or model in SSH arguments.
    args = arguments(host, 48731)
    ssh = shutil.which("ssh")
    if not ssh:
        raise ValueError("Install OpenSSH first.")
    proc = await asyncio.create_subprocess_exec(
        ssh,
        *args[1 : args.index("-L")],
        "-o",
        "ConnectTimeout=8",
        host,
        "~/.kaos/factory-station factory station-request"
        if bundled
        else "kaos factory station-request",
        stdin=-1,
        stdout=-1,
        stderr=asyncio.subprocess.DEVNULL,
        limit=MAX,
    )
    try:
        async with asyncio.timeout(20 if request["action"] == "ping" else 3600):
            proc.stdin.write(json.dumps(request, ensure_ascii=False).encode() + b"\n")
            proc.stdin.close()
            data = await proc.stdout.readline()
            if await proc.wait() != 0 or len(data) > MAX:
                raise ValueError
            result = json.loads(data)
            if not isinstance(result, dict) or not re.fullmatch(
                "[a-f0-9]{32}", str(result.get("revision", ""))
            ):
                raise ValueError
            return result
    except (TimeoutError, ValueError, OSError) as exc:
        raise ValueError("No confirmed result. Check the remote Factory before retrying.") from exc
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def register(name, host, project):
    alias(name)
    with registry() as db:
        if db.execute("SELECT 1 FROM machines WHERE name=?", (name,)).fetchone():
            raise ValueError("Forget this computer before registering it again.")
    probe = dict(action="ping", project=alias(project))
    bundled = False
    try:
        answer = await exchange(host, probe)
    except ValueError:
        # Only retry a harmless registration probe. Never replay a build.
        answer = await exchange(host, probe, bundled=True)
        bundled = True
    with registry() as db:
        db.execute(
            "INSERT INTO machines VALUES(?,?,?,?,?,?,?)",
            (name, host, project, answer["revision"], int(time.time()), "reachable", bundled),
        )
    return dict(name=name, project=project, status="reachable")


async def contact(name, goal=None):
    with registry() as db:
        row = db.execute("SELECT * FROM machines WHERE name=?", (alias(name),)).fetchone()
    if not row:
        raise ValueError("Register this computer first.")
    request = dict(action="ping", project=row["project"])
    if goal is not None:
        request.update(action="build", goal=brief(goal), revision=row["revision"])
    status = "unconfirmed"
    try:
        result = await exchange(
            row["host"], request, **({"bundled": True} if row["bundled"] else {})
        )
        if result["revision"] != row["revision"]:
            raise ValueError("The remote project changed. Register it again.")
        status = "reachable"
        if goal is None:
            return dict(name=name, status=status)
        if not re.fullmatch("[a-zA-Z0-9_-]{1,100}", str(result.get("run", ""))) or result.get(
            "state"
        ) not in ("review", "failed", "stopped", "interrupted", "paused"):
            raise ValueError("Check the remote run directly.")
        return dict(name=name, run=result["run"], state=result["state"])
    finally:
        with registry() as db:
            db.execute(
                "UPDATE machines SET status=?,seen=CASE WHEN ?='reachable' THEN ? ELSE seen END WHERE name=? AND revision=?",
                (status, status, int(time.time()), name, row["revision"]),
            )
