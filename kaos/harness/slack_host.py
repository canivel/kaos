"""One trusted company's Slack inbox. Only authenticated socket events enter accept().

A DM can choose a configured alias, never a path, credential or executable.
Chat history belongs to one sender and scope. Factory uses a separate database
per project. The only text transferred to a build is the explicit build brief.
"""

import asyncio
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
import unicodedata

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from kaos.harness import team_access, check_catalog
from kaos.harness.message_gateway import _slack_event
from kaos.harness.slack_admin import audit, denied, require, guarded

HELP = """private • projects • project NAME • new
ask QUESTION • resources • read ALIAS • checks • usage
rules • offer DIGEST PROJECT • catalog • inspect-check ID • adopt ID • withdraw ID
apps • app NAME REQUEST • watch ID • confirm ID DEVICE_ID • leave ID
build BRIEF • requests • review ID • approve ID • decline ID • status ID
Private chat is separate from project chats. Project reviewers can read build briefs. Replies go to this Slack DM."""
DENIED = "Unavailable in this scope. Use projects or private."
IDENT = re.compile("[a-z][a-z0-9_-]{0,39}")
MEMBER = re.compile("[UW][A-Z0-9]{2,31}")


class AllowanceExceeded(Exception):
    pass


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def validate(policy, home):
    if not isinstance(policy, dict) or set(policy) - {
        "app",
        "team",
        "members",
        "projects",
        "personal",
        "model",
        "daily",
        "history_days",
        "workers",
        "channels",
        "roles",
        "curators",
        "apps",
        "pool",
    }:
        raise ValueError("Check the Slack policy keys.")
    for name, prefix in (("team", "T"), ("app", "A")):
        if not re.fullmatch(prefix + "[A-Z0-9]{2,31}", policy[name]):
            raise ValueError("Use the Slack app and workspace IDs.")
    members = policy["members"]
    if (
        not isinstance(members, list)
        or not members
        or not all(MEMBER.fullmatch(u) for u in members)
        or len(members) != len(set(members))
    ):
        raise ValueError("Provide distinct Slack member IDs.")
    users = set(members)
    if not isinstance(policy["model"], str) or not policy["model"].strip():
        raise ValueError("Select one host model.")
    for name, default, limit in (("daily", 30, 10000), ("workers", 4, 32), ("history_days", 7, 90)):
        value = policy.get(name, default)
        if type(value) is not int or not 1 <= value <= limit:
            raise ValueError("Check workers, daily allowance and history retention (1 to 90 days).")
    for user, channel in policy.get("channels", {}).items():
        if user not in users or not re.fullmatch("D[A-Z0-9]{2,31}", channel):
            raise ValueError("Invalid member or DM channel.")
    channels = policy.get("channels", {})
    if len(set(channels.values())) != len(channels):
        raise ValueError("Do not share a DM channel between members.")
    policy = team_access.resolve(policy)
    curators = policy.get("curators", [])
    if not isinstance(curators, list) or not set(curators) <= users:
        raise ValueError("Choose workspace members for catalog review.")
    roots = [home.resolve()]
    for private, items in ((True, policy.get("personal", {})), (False, policy.get("projects", {}))):
        for name, spec in items.items():
            if private:
                if name not in users or "members" in spec or "reviewers" in spec:
                    raise ValueError("Personal settings require a known member.")
            else:
                if name == "private" or not IDENT.fullmatch(name):
                    raise ValueError("Choose a lowercase project alias.")
                group = spec["members"]
                reviewers = spec.get("reviewers", [])
                if (
                    not isinstance(group, list)
                    or not group
                    or not isinstance(reviewers, list)
                    or not set(reviewers) <= set(group) <= users
                ):
                    raise ValueError("Assign reviewers from this project's members.")
            if private and set(spec) & {"roles", "apps", "pool", "browser_review"}:
                raise ValueError("Project features require a team project.")
            if type(spec.get("sharing", False)) is not bool or not isinstance(
                spec.get("proofs", {}), dict
            ):
                raise ValueError("Use a boolean for sharing and a map of project proofs.")
            if type(spec.get("browser_review", False)) is not bool:
                raise ValueError("Use a boolean for browser review.")
            if set(spec) - {
                "pool",
                "apps",
                "roles",
                "browser_review",
                "sharing",
                "proofs",
                "members",
                "reviewers",
                "root",
                "verify",
                "acceptance",
                "limit",
                "resources",
                "sync",
            }:
                raise ValueError("Unknown scope setting.")
            for alias, resource in spec.get("resources", {}).items():
                if (
                    not IDENT.fullmatch(alias)
                    or set(resource) != {"connector", "uri"}
                    or not all(isinstance(v, str) and v for v in resource.values())
                ):
                    raise ValueError("Configure fixed MCP resource names and URIs.")
            if "root" not in spec:
                if set(spec) & {"verify", "acceptance", "limit", "sync"}:
                    raise ValueError("Configure an approved build folder first.")
                continue
            if type(spec.get("sync", False)) is not bool:
                raise ValueError("Use a boolean for sync.")
            path = Path(spec["root"])
            if (
                not path.is_absolute()
                or path.resolve() != path
                or not path.is_dir()
                or any(path.is_relative_to(p) or p.is_relative_to(path) for p in roots)
            ):
                raise ValueError(
                    "Give every scope its own non-overlapping checkout outside host storage."
                )
            roots.append(path)
            if (
                any(
                    not isinstance(spec.get(k), str)
                    or not spec[k].strip()
                    or "\n" in spec[k]
                    or len(spec[k]) > 300
                    for k in ("acceptance", "verify")
                )
                or spec["verify"].strip() == spec["acceptance"].strip()
            ):
                raise ValueError("Configure distinct test and acceptance commands.")
            if type(spec.get("limit", 4)) is not int or not 1 <= spec.get("limit", 4) <= 100:
                raise ValueError("Use a finite per-build call limit.")
            if not private and (not reviewers or len(group) < 2):
                raise ValueError("A project build needs a second member for review.")
            if private and spec.get("sync"):
                raise ValueError("Automatic team import is project-only.")


class Hub:
    def __init__(self, home, policy, engine, *, clock=time.time):
        self.home = Path(home).resolve()
        validate(policy, self.home)
        policy = team_access.resolve(policy)
        self.discussions = {}
        self.review_lock = asyncio.Lock()
        self.home.mkdir(parents=True, mode=0o700, exist_ok=True)
        if os.name == "posix" and (
            self.home.stat().st_uid != os.getuid() or self.home.stat().st_mode & 0o077
        ):
            raise ValueError("Use an owner-only Slack host directory.")
        key = self.home / "inbox.key"
        if not key.exists():
            with key.open("xb") as f:
                key.chmod(0o600)
                f.write(secrets.token_bytes(32))
        self.cipher = AESGCM(key.read_bytes())
        self.cfg, self.engine, self.clock = policy, engine, clock
        self.app_id = policy["app"]
        self.team = policy["team"]
        self.users = set(policy["members"])
        self.channels = {v: k for k, v in policy.get("channels", {}).items()}
        self.groups = {n: set(s["members"]) for n, s in policy.get("projects", {}).items()}
        self.version = digest(policy)
        # Allow an administrator to add test fixtures after inspection. Any access
        # or routing change invalidates offers. Inspector receipts never survive restart.
        self.catalog_version = digest(
            {
                **policy,
                "projects": {
                    k: {a: b for a, b in v.items() if a != "proofs"}
                    for k, v in policy.get("projects", {}).items()
                },
            }
        )
        self.locks = {}
        self.path = self.home / "inbox.sqlite"
        with self.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS host(team TEXT,app TEXT);
            CREATE TABLE IF NOT EXISTS people(uid TEXT PRIMARY KEY,scope TEXT DEFAULT 'private');
            CREATE TABLE IF NOT EXISTS history(uid TEXT,scope TEXT,body BLOB, PRIMARY KEY(uid,scope));
            CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, event TEXT UNIQUE, uid TEXT, channel TEXT, ts INTEGER, policy TEXT, body BLOB, state TEXT);
            CREATE INDEX IF NOT EXISTS ready ON events(state,seq);
            CREATE INDEX IF NOT EXISTS member ON events(uid,state,seq);
            CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,uid TEXT,scope TEXT,policy TEXT,body BLOB,pins TEXT,state TEXT,expiry INTEGER,run TEXT,reviewer TEXT);
            CREATE INDEX IF NOT EXISTS jobs_scope ON jobs(scope,state,expiry);
            CREATE TABLE IF NOT EXISTS reviews(job TEXT, uid TEXT, fingerprint TEXT, PRIMARY KEY(job,uid));
            CREATE TABLE IF NOT EXISTS grants(scope TEXT PRIMARY KEY,root TEXT);
            CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY,ts INTEGER,action TEXT,uid TEXT,job TEXT);
            CREATE TABLE IF NOT EXISTS roster(uid TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS revoked(uid TEXT PRIMARY KEY,ts INTEGER);
            CREATE TABLE IF NOT EXISTS catalog(id TEXT PRIMARY KEY,policy TEXT,author TEXT,source TEXT,destination TEXT,body BLOB,expiry INTEGER,state TEXT,approved_by TEXT);
            CREATE TABLE IF NOT EXISTS check_reads(label TEXT, uid TEXT, digest TEXT,expiry INTEGER,PRIMARY KEY(label,uid));
            CREATE TABLE IF NOT EXISTS pool_meter(pool TEXT PRIMARY KEY,day INTEGER,used INTEGER);
            CREATE TABLE IF NOT EXISTS meter(uid TEXT PRIMARY KEY,day INTEGER,used INTEGER);
            """)
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT team,app FROM host").fetchone()
            if not row:
                db.execute("INSERT INTO host VALUES (?,?)", (self.team, self.app_id))
            elif tuple(row) != (self.team, self.app_id):
                raise ValueError("Use a separate directory for each workspace and app.")
            if "touched" not in {c[1] for c in db.execute("PRAGMA table_info(history)")}:
                db.execute("ALTER TABLE history ADD COLUMN touched INTEGER DEFAULT 0")
                db.execute("UPDATE history SET touched=?", (self.now(),))
            db.executemany("INSERT OR IGNORE INTO roster VALUES(?)", [(u,) for u in self.users])
            for kind in ("personal", "projects"):
                for name, spec in policy.get(kind, {}).items():
                    if "root" not in spec:
                        continue
                    scope = kind.rstrip("s") + ":" + name
                    if db.execute(
                        "SELECT 1 FROM grants WHERE scope<>? AND root=?", (scope, spec["root"])
                    ).fetchone():
                        raise ValueError("Do not assign an existing checkout to another scope.")
                    db.execute("INSERT OR IGNORE INTO grants VALUES (?,?)", (scope, spec["root"]))
                    if (
                        db.execute("SELECT root FROM grants WHERE scope=?", (scope,)).fetchone()[0]
                        != spec["root"]
                    ):
                        raise ValueError(
                            "Do not reassign a scope to a different checkout. Use fresh state."
                        )
            db.execute(
                "UPDATE events SET state='expired',body=NULL WHERE state='waiting' AND (policy<>? OR ts<?)",
                (self.version, self.now() - 120),
            )
        self.wake = asyncio.Event()
        self.wake.set()

    def now(self):
        return int(self.clock())

    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.path, timeout=4, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        finally:
            conn.close()

    def pack(self, label, value):
        nonce = secrets.token_bytes(12)
        return nonce + self.cipher.encrypt(nonce, json.dumps(value).encode(), label.encode())

    def unpack(self, label, blob):
        return json.loads(self.cipher.decrypt(blob[:12], blob[12:], label.encode()))

    def accept(self, event, *, notify=True):
        """Called only by the authenticated Socket Mode transport, before its ack."""
        try:
            (m,) = _slack_event(self.app_id, event)
            team, user = m.sender.split(":")
            if (
                team != self.team
                or event["event"].get("team", team) != team
                or event["event"].get("user_team", team) != team
                or self.channels.get(m.conversation, user) != user
                or user not in self.users
                or not re.fullmatch("D[A-Z0-9]{2,31}", m.conversation)
                or self.cfg.get("channels", {}).get(user, m.conversation) != m.conversation
                or not isinstance(m.text, str)
                or not m.text.strip()
                or "\0" in m.text
                or len(m.text.encode()) > 3200
                or not -15 <= self.now() - m.created <= 120
            ):
                return False
        except (KeyError, TypeError, ValueError, PermissionError, AttributeError):
            return False
        with self.db() as db:
            if denied(db, user):
                return False
            if (
                db.execute(
                    "SELECT count(*) FROM events WHERE uid=? AND state='waiting'", (user,)
                ).fetchone()[0]
                >= 12
            ):
                return False
            inserted = db.execute(
                "INSERT OR IGNORE INTO events(event,uid,channel,ts,policy,body,state) VALUES(?,?,?,?,?,?,'waiting')",
                (
                    m.event,
                    user,
                    m.conversation,
                    m.created,
                    self.version,
                    self.pack(f"{m.event}:{user}:{m.conversation}", m.text.strip()),
                ),
            ).rowcount
        if inserted and notify:
            self.wake.set()
        return bool(inserted)

    def claim(self):
        with self.db() as db:
            row = db.execute("""SELECT * FROM events e WHERE state='waiting' AND NOT EXISTS
                (SELECT 1 FROM events p WHERE p.uid=e.uid AND p.state='running') ORDER BY seq LIMIT 1""").fetchone()
            if row:
                db.execute("UPDATE events SET state='running',body=NULL WHERE seq=?", (row["seq"],))
            return row

    async def once(self, send):
        row = self.claim()
        if row is None:
            return False
        state = "expired"
        reviewed = inspected = None
        try:
            user = row["uid"]
            if (
                user in self.users
                and row["policy"] == self.version
                and self.now() - row["ts"] <= 120
            ):
                text = self.unpack(f"{row['event']}:{user}:{row['channel']}", row["body"])
                action, _, key = text.partition(" ")
                if action.lower() == "review":
                    reviewed = key.strip()
                elif action.lower() == "inspect-check" and re.fullmatch(
                    "[0-9a-f]{16}", key.strip()
                ):
                    inspected = key.strip()
                try:
                    async with asyncio.timeout(900):
                        answer = await self.handle(user, text)
                except AllowanceExceeded as exc:
                    answer = str(exc) or (
                        "Daily model allowance reached for the requester. Resets at midnight UTC."
                    )
                except Exception:
                    answer = "Kaos could not finish this request. Check status before retrying."
                with self.db() as db:
                    if denied(db, user):
                        state = "revoked"
                        return True
                state = "uncertain"
                if await send(row["channel"], answer[:2800]):
                    state = "answered"
        finally:
            with self.db() as db:
                if inspected and state != "answered":
                    db.execute(
                        "DELETE FROM check_reads WHERE substr(label,1,17)=? AND uid=?",
                        (inspected + ":", row["uid"]),
                    )
                if reviewed and state != "answered":
                    db.execute("DELETE FROM reviews WHERE job=? AND uid=?", (reviewed, row["uid"]))
                db.execute("UPDATE events SET state=? WHERE seq=?", (state, row["seq"]))
            self.wake.set()
        return True

    def recover(self):
        """Single owner on startup. Never replay a possibly dispatched operation."""
        with self.db() as db:
            db.execute("UPDATE events SET state='uncertain',body=NULL WHERE state='running'")
            db.execute("UPDATE jobs SET state='interrupted',body=NULL WHERE state='running'")
            db.execute("DELETE FROM reviews")
            db.execute("DELETE FROM check_reads")

    def prune(self):
        with self.db() as db:
            db.execute(
                "DELETE FROM history WHERE touched<=?",
                (self.now() - 86400 * self.cfg.get("history_days", 7),),
            )
            db.execute("DELETE FROM check_reads WHERE expiry<=?", (self.now(),))
            db.execute(
                "DELETE FROM catalog WHERE (expiry<=? AND state<>'approved') OR policy<>?",
                (self.now(), self.catalog_version),
            )
            db.execute("DELETE FROM audit WHERE ts<?", (self.now() - 90 * 86400,))
            db.execute("DELETE FROM events WHERE ts<? AND state!='running'", (self.now() - 86400,))
            db.execute(
                "UPDATE jobs SET state='expired', body=NULL WHERE expiry<=? AND state='pending'",
                (self.now(),),
            )
            db.execute(
                "DELETE FROM jobs WHERE expiry<? AND state!='running'", (self.now() - 30 * 86400,)
            )

            db.execute(
                "DELETE FROM reviews WHERE job NOT IN (SELECT id FROM jobs WHERE state='pending')"
            )

    def reserve(self, db, user, calls, scope="private"):
        day = self.now() // 86400
        team_access.charge(db, self.cfg, scope, day, calls, AllowanceExceeded)
        db.execute(
            "INSERT INTO meter VALUES(?,?,?) ON CONFLICT(uid) DO UPDATE SET used=CASE WHEN day=excluded.day THEN used+excluded.used ELSE excluded.used END,day=excluded.day",
            (user, day, calls),
        )
        if db.execute("SELECT used FROM meter WHERE uid=?", (user,)).fetchone()[0] > self.cfg.get(
            "daily", 30
        ):
            raise AllowanceExceeded

    def scope(self, user, name):
        if name == "private":
            return "personal:" + user, self.cfg.get("personal", {}).get(user, {})
        if user not in self.groups.get(name, set()):
            raise PermissionError
        return "project:" + name, self.cfg["projects"][name]

    async def handle(self, user, text):
        if user not in self.users:
            raise PermissionError
        cmd, _, arg = text.partition(" ")
        cmd, arg = cmd.lower(), arg.strip()
        with self.db() as db:
            require(db, user)
            db.execute("INSERT OR IGNORE INTO people(uid) VALUES(?)", (user,))
            name = db.execute("SELECT scope FROM people WHERE uid=?", (user,)).fetchone()[0]
            if name != "private" and user not in self.groups.get(name, set()):
                if cmd not in ("projects", "private", "project"):
                    return "Access changed. Choose private or project NAME."
                name = "private"
                db.execute("UPDATE people SET scope=? WHERE uid=?", (name, user))
            if cmd == "projects":
                return (
                    "Current: "
                    + name
                    + "\nAvailable: "
                    + ", ".join(["private"] + [n for n, g in self.groups.items() if user in g])
                )
            if cmd in ("private", "project"):
                name = "private" if cmd == "private" else arg
                if name != "private" and user not in self.groups.get(name, set()):
                    db.execute("UPDATE people SET scope='private' WHERE uid=?", (user,))
                    return DENIED + " Switched to private."
                db.execute("UPDATE people SET scope=? WHERE uid=?", (name, user))
                return f"Using {name}. Your chat history is separate. Type help for commands."
        try:
            scope, spec = self.scope(user, name)
        except PermissionError:
            return DENIED
        prefix = f"[{name}] "
        if cmd == "usage":
            return prefix + team_access.usage(self, user, scope)
        if cmd in ("watch", "leave", "confirm"):
            from kaos.harness.slack_review import handle

            return prefix + await handle(self, scope, spec, user, cmd, arg)
        if spec.get("roles", {}).get(user) == "viewer" and cmd not in (
            "status",
            "help",
            "projects",
        ):
            return DENIED
        if cmd in check_catalog.COMMANDS:
            async with self.locks.setdefault(scope, asyncio.Lock()):
                return prefix + check_catalog.command(self, user, scope, spec, cmd, arg)
        apps = {**self.cfg.get("apps", {}), **spec.get("apps", {})}
        if cmd == "apps":
            return prefix + (", ".join(sorted(apps)) or "No apps configured.")
        if cmd == "app":
            alias, _, request = arg.partition(" ")
            if alias not in apps or not request.strip():
                return DENIED
            cmd, arg = "build", apps[alias].replace("{{request}}", request)
        if cmd == "new":
            with self.db() as db:
                db.execute("DELETE FROM history WHERE uid=? AND scope=?", (user, scope))
            return prefix + "Chat reset. Project checks are unchanged."
        if cmd == "ask" and arg:
            label = user + ":" + scope
            with self.db() as db:
                self.reserve(db, user, 1, scope)
                data = db.execute(
                    "SELECT body FROM history WHERE uid=? AND scope=? AND touched>?",
                    (user, scope, self.now() - 86400 * self.cfg.get("history_days", 7)),
                ).fetchone()
            history = self.unpack(label, data[0]) if data else []
            history.append(dict(role="user", content=arg))
            answer = (await guarded(self, [user], self.engine.ask, digest(label), history))[:2400]
            history.append(dict(role="assistant", content=answer))
            with self.db() as db:
                require(db, user)
                db.execute(
                    "INSERT OR REPLACE INTO history VALUES(?,?,?,?)",
                    (user, scope, self.pack(label, history[-6:]), self.now()),
                )
            return prefix + answer
        if cmd == "resources":
            return prefix + (", ".join(spec.get("resources", {})) or "No shared resources.")
        if cmd == "read":
            resource = spec.get("resources", {}).get(arg)
            if not resource:
                return DENIED
            answer = await guarded(self, [user], self.engine.read, resource)
            with self.db() as db:
                require(db, user)
                audit(db, self.now(), "resource_read", user)
            return prefix + answer[:2300]
        if cmd not in ("build", "review", "approve", "decline", "status", "requests", "checks"):
            return HELP
        if "root" not in spec:
            return prefix + "Builds are disabled. Ask an administrator for a dedicated checkout."
        if cmd == "status":
            return prefix + await self.build(user, scope, spec, cmd, arg)
        async with self.locks.setdefault(scope, asyncio.Lock()):
            return prefix + await self.build(user, scope, spec, cmd, arg)

    async def build(self, user, scope, spec, cmd, arg):
        with self.db() as db:
            require(db, user)
        private = scope.startswith("personal:")
        reviewer = private or user in spec.get("reviewers", [])
        if cmd == "checks":
            return await self.engine.checks(scope, spec)
        if cmd == "build":
            if any(
                unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") and c not in "\n\t" for c in arg
            ):
                return "Remove hidden control characters from the brief."
            if not private and not set(spec["reviewers"]) - {user}:
                return "Ask an administrator to assign another reviewer before submitting your own work."
            if not arg or len(arg) > 1200:
                return "Use build followed by a brief of up to 1,200 characters."
            with self.db() as db:
                count = db.execute(
                    "SELECT count(*) FROM jobs WHERE uid=? AND state='pending' AND expiry>?",
                    (user, self.now()),
                ).fetchone()[0]
            if count >= 4:
                return "Review or decline an earlier request first."
            pins = await self.engine.prepare(scope, spec, arg)
            job = secrets.token_hex(8)
            with self.db() as db:
                require(db, user)
                audit(db, self.now(), "submitted", user, job)
                db.execute(
                    "INSERT INTO jobs VALUES(?,?,?,?,?,?,'pending',?,NULL,NULL)",
                    (
                        job,
                        user,
                        scope,
                        self.version,
                        self.pack(job + scope + user, arg),
                        digest(pins),
                        self.now() + 900,
                    ),
                )
            return f"Request {job} awaits {'your confirmation' if private else 'a different project reviewer'}. Use review {job} within 15 minutes."
        with self.db() as db:
            require(db, user)
            if cmd == "requests":
                items = db.execute(
                    "SELECT id FROM jobs WHERE scope=? AND policy=? AND state='pending' AND expiry>? AND (uid=? OR ?) ORDER BY expiry LIMIT 20",
                    (scope, self.version, self.now(), user, reviewer),
                ).fetchall()
                return "Pending requests: " + (", ".join(i[0] for i in items) or "none")
            row = db.execute(
                "SELECT * FROM jobs WHERE scope=? AND policy=? AND id=?", (scope, self.version, arg)
            ).fetchone()
            if not row or (not reviewer and row["uid"] != user):
                return DENIED
            if row["state"] != "pending":
                return f"{arg} · {row['state']}" + (
                    f" · Factory run {row['run']}" if row["run"] else ""
                )
            if self.now() >= row["expiry"]:
                return "Expired. Submit a fresh brief."
            if cmd == "status":
                return f"{arg} · pending"
            if cmd == "decline":
                db.execute("UPDATE jobs SET state='declined',body=NULL WHERE id=?", (arg,))
                audit(db, self.now(), "declined", user, arg)
                return "Declined."
            brief = self.unpack(arg + scope + row["uid"], row["body"])
            fingerprint = digest([brief, scope, row["pins"], row["policy"], row["uid"]])
            allowed = reviewer and (private or row["uid"] != user)
            if cmd == "review":
                if allowed:
                    audit(db, self.now(), "review_requested", user, arg)
                    db.execute(
                        "INSERT OR REPLACE INTO reviews VALUES(?,?,?)", (arg, user, fingerprint)
                    )
                action = (
                    f"Use approve {arg} or decline {arg}."
                    if allowed
                    else "Another reviewer must approve."
                )
                return (
                    f"Request {arg} from {row['uid']} · {spec.get('limit', 4)} calls · tests and acceptance required\n"
                    f"Begin brief\n{brief}\nEnd brief\n{action} No automatic apply."
                )
            if not allowed:
                return DENIED
            if not db.execute(
                "SELECT 1 FROM reviews WHERE job=? AND uid=? AND fingerprint=?",
                (arg, user, fingerprint),
            ).fetchone():
                return f"Read the brief with review {arg} before approving."
        pins = await self.engine.prepare(scope, spec, brief)
        with self.db() as db:
            require(db, user, row["uid"])
            if digest(pins) != row["pins"] or row["expiry"] <= self.now():
                return "Project or checks changed. Submit again."
            if not db.execute(
                "UPDATE jobs SET state='running',reviewer=? WHERE id=? AND state='pending'",
                (user, arg),
            ).rowcount:
                return DENIED
            self.reserve(db, row["uid"], spec.get("limit", 4), scope)
            audit(db, self.now(), "approved", user, arg)
        state, run = "interrupted", None

        def started(rid):
            with self.db() as db:
                require(db, user, row["uid"])
                db.execute("UPDATE jobs SET run=? WHERE id=? AND state='running'", (rid, arg))

        extra = (started,) if spec.get("browser_review") else ()
        try:
            state, run = await guarded(
                self, [user, row["uid"]], self.engine.run, scope, spec, brief, pins, *extra
            )
        except PermissionError:
            state = "interrupted"
            raise
        finally:
            with self.db() as db:
                audit(db, self.now(), state, user, arg)
                db.execute("UPDATE jobs SET state=?,run=?,body=NULL WHERE id=?", (state, run, arg))
        next_step = (
            "Review the patch on the host." if state == "review" else "Inspect the run on the host."
        )
        return f"{arg} · {state} · Factory run {run}. {next_step} No files applied."
