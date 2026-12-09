"""Kaos VFS Engine — the core of the agentic filesystem framework."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from pathlib import PurePosixPath
from typing import Any

from kaos._ids import new_ulid
from kaos.blobs import BlobStore
from kaos.checkpoints import CheckpointManager
from kaos.events import EventJournal
from kaos.schema import init_schema


def _fire_plasticity(conn: sqlite3.Connection, agent_id: str, status: str) -> None:
    """Call the automatic plasticity hook on agent termination. Never raises —
    plasticity is best-effort and must not break the caller."""
    try:
        from kaos.dream import auto as _auto
        _auto.on_agent_completion(conn, agent_id, status)
    except Exception:
        pass


class Kaos:
    """
    One instance per .db file. Thread-safe via SQLite WAL mode.

    Provides isolated virtual filesystems, state management, tool call tracking,
    checkpoint/restore, and a full audit trail — all backed by a single SQLite file.
    """

    def __init__(self, db_path: str = "agents.db", compression: str = "zstd",
                 *, synchronous: str = "NORMAL", wal_autocheckpoint: int = 1000):
        self.db_path = db_path
        self._local = threading.local()
        self._compression = compression
        # Durability/throughput knobs applied to every thread-local connection.
        # Default is synchronous=NORMAL — the SQLite-recommended WAL setting.
        # demo_storage_scale_bench measured NORMAL as ~125x faster on write p95
        # (1895ms -> 15ms) and ~38x higher throughput (29 -> 1118 ops/s) under
        # 8-thread contention vs the old FULL default, with zero lock errors.
        # The only trade is that an OS crash / power loss (NOT an application
        # crash) may lose the last few committed transactions — the database
        # stays consistent and uncorrupted. Pass synchronous="FULL" for the
        # strictest durability. These are per-connection pragmas, so they MUST
        # be set on each connection rather than once on the file.
        self._synchronous = str(synchronous).upper()
        self._wal_autocheckpoint = int(wal_autocheckpoint)

        # Initialize with a primary connection
        conn = self._get_conn()
        init_schema(conn)

        # Pass the thread-local connection getter (not the init-thread conn) so
        # every helper call resolves to the calling thread's own connection.
        self.blobs = BlobStore(self._get_conn, compression=compression)
        self.events = EventJournal(self._get_conn)
        self.checkpoints = CheckpointManager(self._get_conn)

    def _get_conn(self) -> sqlite3.Connection:
        """Get a thread-local database connection."""
        if not hasattr(self._local, "conn") or self._local.conn is None:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=30000")
            conn.execute(f"PRAGMA synchronous={getattr(self, '_synchronous', 'NORMAL')}")
            conn.execute(
                f"PRAGMA wal_autocheckpoint={getattr(self, '_wal_autocheckpoint', 1000)}"
            )
            self._local.conn = conn
        return self._local.conn

    def _open_fresh_conn(self, timeout: float = 30.0) -> sqlite3.Connection:
        """Open a brand-new connection (not thread-local) for recovery operations."""
        conn = sqlite3.connect(self.db_path, timeout=timeout, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(f"PRAGMA busy_timeout={int(timeout * 1000)}")
        return conn

    @property
    def conn(self) -> sqlite3.Connection:
        return self._get_conn()

    # ── Agent Lifecycle ──────────────────────────────────────────────

    def spawn(
        self,
        name: str,
        config: dict | None = None,
        parent_id: str | None = None,
        metadata: dict | None = None,
    ) -> str:
        """Create a new agent with an isolated virtual filesystem. Returns agent_id.

        Retries on OperationalError (database locked) to handle concurrent spawns.
        """
        agent_id = new_ulid()
        for attempt in range(3):
            try:
                self.conn.execute(
                    "INSERT INTO agents (agent_id, name, parent_id, config, metadata) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        agent_id,
                        name,
                        parent_id,
                        json.dumps(config or {}),
                        json.dumps(metadata or {}),
                    ),
                )
                self.conn.execute(
                    "INSERT INTO files (agent_id, path, is_dir) VALUES (?, '/', 1)",
                    (agent_id,),
                )
                self.events.log(
                    agent_id,
                    EventJournal.AGENT_SPAWN,
                    {"name": name, "parent_id": parent_id, "config": config or {}},
                )
                self.conn.commit()
                break
            except sqlite3.OperationalError as exc:
                if "locked" in str(exc).lower() and attempt < 2:
                    import time
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise
        return agent_id

    def set_status(self, agent_id: str, status: str, pid: int | None = None) -> None:
        """Update an agent's status."""
        self._assert_agent_exists(agent_id)
        old_status = self.status(agent_id)["status"]
        updates = ["status = ?"]
        params: list[Any] = [status]
        if pid is not None:
            updates.append("pid = ?")
            params.append(pid)
        if status == "running":
            updates.append("last_heartbeat = strftime('%Y-%m-%dT%H:%M:%f', 'now')")
        params.append(agent_id)
        self.conn.execute(
            f"UPDATE agents SET {', '.join(updates)} WHERE agent_id = ?", params
        )
        self.events.log(
            agent_id,
            EventJournal.STATE_CHANGE,
            {"field": "status", "from": old_status, "to": status},
        )
        self.conn.commit()

    def pause(self, agent_id: str) -> None:
        """Pause a running agent."""
        self.set_status(agent_id, "paused")
        self.events.log(agent_id, EventJournal.AGENT_PAUSE)
        self.conn.commit()

    def resume(self, agent_id: str) -> None:
        """Resume a paused agent."""
        self.set_status(agent_id, "running")
        self.events.log(agent_id, EventJournal.AGENT_RESUME)
        self.conn.commit()

    def kill(self, agent_id: str) -> None:
        """Kill an agent. Falls back to a fresh connection if the DB is locked."""
        try:
            self.set_status(agent_id, "killed")
            self.events.log(agent_id, EventJournal.AGENT_KILL)
            self.conn.commit()
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower():
                raise
            # Thread-local connection is blocked — try a fresh one
            self._force_kill(agent_id)
        _fire_plasticity(self.conn, agent_id, "killed")

    def _force_kill(self, agent_id: str) -> None:
        """Kill via a fresh connection after a WAL checkpoint attempt."""
        conn = self._open_fresh_conn(timeout=30.0)
        try:
            conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
            conn.execute(
                "UPDATE agents SET status='killed' WHERE agent_id=?", (agent_id,)
            )
            conn.execute(
                "INSERT INTO events (agent_id, event_type, payload) VALUES (?, 'agent_kill', '{}')",
                (agent_id,),
            )
            conn.commit()
        finally:
            conn.close()

    def get_or_create_singleton(self, name: str, config: dict | None = None) -> str:
        """Get an existing agent by name, or create one if it doesn't exist.

        Used for persistent agents like the knowledge store that should
        survive across sessions.
        """
        row = self.conn.execute(
            "SELECT agent_id FROM agents WHERE name = ? ORDER BY created_at DESC LIMIT 1",
            (name,),
        ).fetchone()
        if row:
            return row[0]
        return self.spawn(name, config=config)

    def complete(self, agent_id: str) -> None:
        """Mark an agent as completed."""
        self.set_status(agent_id, "completed")
        self.events.log(agent_id, EventJournal.AGENT_COMPLETE)
        self.conn.commit()
        _fire_plasticity(self.conn, agent_id, "completed")

    def fail(self, agent_id: str, error: str | None = None) -> None:
        """Mark an agent as failed."""
        self.set_status(agent_id, "failed")
        self.events.log(agent_id, EventJournal.AGENT_FAIL, {"error": error})
        self.conn.commit()
        _fire_plasticity(self.conn, agent_id, "failed")

    def status(self, agent_id: str) -> dict:
        """Get full status of an agent."""
        row = self.conn.execute(
            "SELECT agent_id, name, parent_id, created_at, status, config, metadata, pid, last_heartbeat "
            "FROM agents WHERE agent_id = ?",
            (agent_id,),
        ).fetchone()
        if not row:
            raise ValueError(f"Agent not found: {agent_id}")
        return {
            "agent_id": row[0],
            "name": row[1],
            "parent_id": row[2],
            "created_at": row[3],
            "status": row[4],
            "config": json.loads(row[5]),
            "metadata": json.loads(row[6]),
            "pid": row[7],
            "last_heartbeat": row[8],
        }

    def list_agents(self, status_filter: str | None = None) -> list[dict]:
        """List all agents, optionally filtered by status."""
        if status_filter:
            rows = self.conn.execute(
                "SELECT agent_id, name, status, created_at FROM agents WHERE status = ? ORDER BY created_at",
                (status_filter,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT agent_id, name, status, created_at FROM agents ORDER BY created_at"
            ).fetchall()
        return [
            {"agent_id": r[0], "name": r[1], "status": r[2], "created_at": r[3]}
            for r in rows
        ]

    def heartbeat(self, agent_id: str) -> None:
        """Update the agent's heartbeat timestamp."""
        self.conn.execute(
            "UPDATE agents SET last_heartbeat = strftime('%Y-%m-%dT%H:%M:%f', 'now') "
            "WHERE agent_id = ?",
            (agent_id,),
        )
        self.conn.commit()

    # ── Filesystem Operations ────────────────────────────────────────

    @staticmethod
    def _normalize_path(path: str) -> str:
        """Normalize a path to a canonical POSIX form, rooted at ``/``.

        ``.`` and empty segments are dropped and ``..`` is resolved, so
        ``/a/../b`` and ``/b`` are the same file. A path that would climb
        above the agent's root is refused rather than clamped.
        """
        parts: list[str] = []
        for part in str(path).split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                if not parts:
                    raise ValueError(
                        f"Path escapes the agent's root: {path!r} "
                        "(paths are relative to '/')")
                parts.pop()
                continue
            parts.append(part)
        return "/" + "/".join(parts)

    def read(self, agent_id: str, path: str) -> bytes:
        """Read a file from an agent's virtual filesystem."""
        path = self._normalize_path(path)
        row = self.conn.execute(
            "SELECT content_hash FROM files "
            "WHERE agent_id = ? AND path = ? AND deleted = 0 AND is_dir = 0 "
            "ORDER BY version DESC LIMIT 1",
            (agent_id, path),
        ).fetchone()

        if not row:
            raise FileNotFoundError(f"{agent_id}:{path}")

        # Log the read as an audit event, then COMMIT immediately. The event
        # INSERT implicitly opens a write transaction; leaving it open would
        # hold the single WAL writer lock and block every other connection's
        # writes until this thread's next commit.
        self.events.log(agent_id, EventJournal.FILE_READ, {"path": path})
        self.conn.commit()
        return self.blobs.retrieve(row[0])

    def write(self, agent_id: str, path: str, content: bytes) -> None:
        """Write a file to an agent's virtual filesystem."""
        self._assert_agent_exists(agent_id)
        path = self._normalize_path(path)

        # Ensure parent directories exist
        self._ensure_parents(agent_id, path)

        content_hash, size = self.blobs.store(content)

        # Next version number must be computed over ALL historical rows for this
        # (agent, path) — including soft-deleted tombstones — because
        # UNIQUE(agent_id, path, version) spans them. Filtering by deleted=0 here
        # would reset the counter to 1 after a delete and collide with the
        # existing version-1 tombstone (the reproduced delete-then-rewrite P0).
        max_row = self.conn.execute(
            "SELECT MAX(version) FROM files WHERE agent_id = ? AND path = ?",
            (agent_id, path),
        ).fetchone()
        new_version = 1 if (max_row is None or max_row[0] is None) else max_row[0] + 1

        try:
            # Soft-delete any currently-live version (no-op if none).
            self.conn.execute(
                "UPDATE files SET deleted = 1 WHERE agent_id = ? AND path = ? AND deleted = 0",
                (agent_id, path),
            )
            self.conn.execute(
                "INSERT INTO files (agent_id, path, content_hash, size, version) "
                "VALUES (?, ?, ?, ?, ?)",
                (agent_id, path, content_hash, size, new_version),
            )
            self.events.log(
                agent_id,
                EventJournal.FILE_WRITE,
                {"path": path, "size": size, "version": new_version},
            )
            self.conn.commit()
        except Exception:
            # Leave no partial state (orphan tombstone / half-written row).
            self.conn.rollback()
            raise

    def delete(self, agent_id: str, path: str) -> None:
        """Soft-delete a file from an agent's virtual filesystem."""
        path = self._normalize_path(path)
        row = self.conn.execute(
            "SELECT content_hash FROM files "
            "WHERE agent_id = ? AND path = ? AND deleted = 0 AND is_dir = 0",
            (agent_id, path),
        ).fetchone()

        if not row:
            raise FileNotFoundError(f"{agent_id}:{path}")

        # Soft-delete only — keep blob for history/checkpoint restore
        self.conn.execute(
            "UPDATE files SET deleted = 1 WHERE agent_id = ? AND path = ? AND deleted = 0",
            (agent_id, path),
        )
        self.events.log(agent_id, EventJournal.FILE_DELETE, {"path": path})
        self.conn.commit()

    def ls(self, agent_id: str, path: str = "/") -> list[dict]:
        """List files and directories at a path."""
        path = self._normalize_path(path)
        prefix = path.rstrip("/") + "/"

        # Direct children only. A byte-range on the prefix (not LIKE): LIKE
        # treats `_` and `%` in a directory name as wildcards and ignores
        # ASCII case, so `ls /a_b` used to list `/axb` too. '0' is the byte
        # after '/', which makes [prefix, prefix[:-1] + '0') exactly "starts
        # with prefix" — and the range can use the (agent_id, path) index.
        rows = self.conn.execute(
            "SELECT path, is_dir, size, modified_at, version FROM files "
            "WHERE agent_id = ? AND deleted = 0 "
            "AND path > ? AND path < ? "
            "AND instr(substr(path, ?), '/') = 0 "
            "ORDER BY path",
            (agent_id, prefix, prefix[:-1] + "0", len(prefix) + 1),
        ).fetchall()

        return [
            {
                "path": r[0],
                "name": PurePosixPath(r[0]).name,
                "is_dir": bool(r[1]),
                "size": r[2],
                "modified_at": r[3],
                "version": r[4],
            }
            for r in rows
        ]

    def stat(self, agent_id: str, path: str) -> dict:
        """Get file metadata."""
        path = self._normalize_path(path)
        row = self.conn.execute(
            "SELECT path, is_dir, size, mode, created_at, modified_at, version, content_hash "
            "FROM files WHERE agent_id = ? AND path = ? AND deleted = 0 "
            "ORDER BY version DESC LIMIT 1",
            (agent_id, path),
        ).fetchone()

        if not row:
            raise FileNotFoundError(f"{agent_id}:{path}")

        return {
            "path": row[0],
            "is_dir": bool(row[1]),
            "size": row[2],
            "mode": row[3],
            "created_at": row[4],
            "modified_at": row[5],
            "version": row[6],
            "content_hash": row[7],
        }

    def exists(self, agent_id: str, path: str) -> bool:
        """Check if a file or directory exists."""
        path = self._normalize_path(path)
        row = self.conn.execute(
            "SELECT 1 FROM files WHERE agent_id = ? AND path = ? AND deleted = 0 LIMIT 1",
            (agent_id, path),
        ).fetchone()
        return row is not None

    def mkdir(self, agent_id: str, path: str) -> None:
        """Create a directory."""
        self._assert_agent_exists(agent_id)
        path = self._normalize_path(path)
        if self.exists(agent_id, path):
            return
        self._ensure_parents(agent_id, path)
        self.conn.execute(
            "INSERT INTO files (agent_id, path, is_dir) VALUES (?, ?, 1)",
            (agent_id, path),
        )
        self.conn.commit()

    def _ensure_parents(self, agent_id: str, path: str) -> None:
        """Recursively create parent directories if they don't exist."""
        parts = PurePosixPath(path).parts
        for i in range(1, len(parts)):
            parent = str(PurePosixPath(*parts[:i]))
            if parent == ".":
                parent = "/"
            if not self.exists(agent_id, parent):
                self.conn.execute(
                    "INSERT OR IGNORE INTO files (agent_id, path, is_dir) VALUES (?, ?, 1)",
                    (agent_id, parent),
                )

    def file_history(self, agent_id: str, path: str) -> list[dict]:
        """Get version history for a file."""
        path = self._normalize_path(path)
        rows = self.conn.execute(
            "SELECT version, content_hash, size, created_at, modified_at, deleted "
            "FROM files WHERE agent_id = ? AND path = ? ORDER BY version",
            (agent_id, path),
        ).fetchall()
        return [
            {
                "version": r[0],
                "content_hash": r[1],
                "size": r[2],
                "created_at": r[3],
                "modified_at": r[4],
                "deleted": bool(r[5]),
            }
            for r in rows
        ]

    # ── State Management ─────────────────────────────────────────────

    def get_state(self, agent_id: str, key: str) -> Any:
        """Get a state value for an agent."""
        row = self.conn.execute(
            "SELECT value FROM state WHERE agent_id = ? AND key = ?",
            (agent_id, key),
        ).fetchone()
        if not row:
            raise KeyError(f"State key not found: {agent_id}:{key}")
        return json.loads(row[0])

    def get_state_or(self, agent_id: str, key: str, default: Any = None) -> Any:
        """Get a state value with a default fallback."""
        try:
            return self.get_state(agent_id, key)
        except KeyError:
            return default

    def set_state(self, agent_id: str, key: str, value: Any) -> None:
        """Set a state value for an agent (upsert)."""
        self._assert_agent_exists(agent_id)
        self.conn.execute(
            "INSERT INTO state (agent_id, key, value) VALUES (?, ?, ?) "
            "ON CONFLICT(agent_id, key) DO UPDATE SET value = excluded.value, "
            "updated_at = strftime('%Y-%m-%dT%H:%M:%f', 'now')",
            (agent_id, key, json.dumps(value)),
        )
        self.conn.commit()

    def delete_state(self, agent_id: str, key: str) -> None:
        """Delete a state key."""
        self.conn.execute(
            "DELETE FROM state WHERE agent_id = ? AND key = ?",
            (agent_id, key),
        )
        self.conn.commit()

    def get_all_state(self, agent_id: str) -> dict:
        """Get all state key-value pairs for an agent."""
        rows = self.conn.execute(
            "SELECT key, value FROM state WHERE agent_id = ?", (agent_id,)
        ).fetchall()
        return {r[0]: json.loads(r[1]) for r in rows}

    # ── Tool Call Tracking ───────────────────────────────────────────

    def log_tool_call(
        self,
        agent_id: str,
        tool_name: str,
        input_data: dict,
        parent_call_id: str | None = None,
    ) -> str:
        """Log a tool call. Returns call_id."""
        call_id = new_ulid()
        self.conn.execute(
            "INSERT INTO tool_calls (call_id, agent_id, tool_name, input, status, parent_call_id) "
            "VALUES (?, ?, ?, ?, 'pending', ?)",
            (call_id, agent_id, tool_name, json.dumps(input_data), parent_call_id),
        )
        self.events.log(
            agent_id,
            EventJournal.TOOL_CALL_START,
            {"call_id": call_id, "tool_name": tool_name},
        )
        self.conn.commit()
        return call_id

    def start_tool_call(self, call_id: str) -> None:
        """Mark a tool call as running."""
        self.conn.execute(
            "UPDATE tool_calls SET status = 'running', "
            "started_at = strftime('%Y-%m-%dT%H:%M:%f', 'now') "
            "WHERE call_id = ?",
            (call_id,),
        )
        self.conn.commit()

    def complete_tool_call(
        self,
        call_id: str,
        output: dict,
        status: str = "success",
        token_count: int | None = None,
        error_message: str | None = None,
    ) -> None:
        """Complete a tool call with results."""
        self.conn.execute(
            "UPDATE tool_calls SET output = ?, status = ?, "
            "completed_at = strftime('%Y-%m-%dT%H:%M:%f', 'now'), "
            "duration_ms = CAST((julianday(strftime('%Y-%m-%dT%H:%M:%f', 'now')) - "
            "julianday(started_at)) * 86400000 AS INTEGER), "
            "token_count = ?, error_message = ? "
            "WHERE call_id = ?",
            (json.dumps(output), status, token_count, error_message, call_id),
        )

        # Get agent_id for event logging
        row = self.conn.execute(
            "SELECT agent_id FROM tool_calls WHERE call_id = ?", (call_id,)
        ).fetchone()
        if row:
            self.events.log(
                row[0],
                EventJournal.TOOL_CALL_END,
                {"call_id": call_id, "status": status},
            )
        self.conn.commit()

    def get_tool_calls(
        self,
        agent_id: str,
        tool_name: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict]:
        """Query tool calls for an agent."""
        query = (
            "SELECT call_id, tool_name, input, output, status, "
            "started_at, completed_at, duration_ms, token_count, error_message "
            "FROM tool_calls WHERE agent_id = ?"
        )
        params: list[Any] = [agent_id]
        if tool_name:
            query += " AND tool_name = ?"
            params.append(tool_name)
        if status:
            query += " AND status = ?"
            params.append(status)
        query += " ORDER BY started_at DESC LIMIT ?"
        params.append(limit)

        rows = self.conn.execute(query, params).fetchall()
        return [
            {
                "call_id": r[0],
                "tool_name": r[1],
                "input": json.loads(r[2]),
                "output": json.loads(r[3]) if r[3] else None,
                "status": r[4],
                "started_at": r[5],
                "completed_at": r[6],
                "duration_ms": r[7],
                "token_count": r[8],
                "error_message": r[9],
            }
            for r in rows
        ]

    # ── Checkpoints ──────────────────────────────────────────────────

    def checkpoint(self, agent_id: str, label: str | None = None) -> str:
        """Create a checkpoint of the agent's current state."""
        self._assert_agent_exists(agent_id)
        event_id = self.events.get_latest_event_id(agent_id)
        cp_id = self.checkpoints.create(agent_id, event_id=event_id, label=label)
        self.events.log(
            agent_id,
            EventJournal.CHECKPOINT_CREATE,
            {"checkpoint_id": cp_id, "label": label},
        )
        self.conn.commit()
        return cp_id

    def restore(self, agent_id: str, checkpoint_id: str) -> None:
        """Restore an agent to a previous checkpoint."""
        self._assert_agent_exists(agent_id)
        self.checkpoints.restore(agent_id, checkpoint_id)
        self.events.log(
            agent_id,
            EventJournal.CHECKPOINT_RESTORE,
            {"checkpoint_id": checkpoint_id},
        )
        self.conn.commit()

    def list_checkpoints(self, agent_id: str) -> list[dict]:
        """List all checkpoints for an agent."""
        return self.checkpoints.list(agent_id)

    def diff_checkpoints(self, agent_id: str, from_cp: str, to_cp: str) -> dict:
        """Diff two checkpoints."""
        return self.checkpoints.diff(agent_id, from_cp, to_cp)

    # ── Querying ─────────────────────────────────────────────────────

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        """Run a read-only SQL query against the agent database.

        Read-only is enforced at the SQLite parse layer via an authorizer
        callback, not a keyword prefix check. The old prefix blacklist let
        REPLACE / WITH..DELETE / PRAGMA / ATTACH / VACUUM through on the
        full-privilege connection — and query() is reachable by agents via the
        MCP ``agent_query`` tool, so that was a live isolation breach.
        """
        conn = self.conn

        def _authorizer(action, arg1, arg2, db_name, trigger):
            # Allow only pure-read operations. Everything else (INSERT, UPDATE,
            # DELETE, CREATE*, DROP*, ALTER, ATTACH, PRAGMA, TRANSACTION, ...)
            # is denied at parse time.
            if action in (
                sqlite3.SQLITE_SELECT,
                sqlite3.SQLITE_READ,
                sqlite3.SQLITE_FUNCTION,
                sqlite3.SQLITE_RECURSIVE,
            ):
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY

        conn.set_authorizer(_authorizer)
        try:
            cursor = conn.execute(sql, params)
            columns = [desc[0] for desc in cursor.description] if cursor.description else []
            rows = cursor.fetchall()
        except (sqlite3.DatabaseError, sqlite3.ProgrammingError) as exc:
            # "not authorized" from the authorizer, or "only one statement"
            # from a multi-statement payload — both mean "not a read-only query".
            raise PermissionError(
                f"query() allows only read-only SQL; rejected: {exc}"
            ) from exc
        finally:
            conn.set_authorizer(None)
        return [dict(zip(columns, row)) for row in rows]

    # ── Index ────────────────────────────────────────────────────────

    def build_index(self, agent_id: str) -> str:
        """Build an /index.md file listing all files in the agent's VFS.

        Returns the generated index content.
        """
        self._assert_agent_exists(agent_id)
        rows = self.conn.execute(
            "SELECT path, is_dir, size FROM files "
            "WHERE agent_id = ? AND deleted = 0 AND path != '/' "
            "ORDER BY path",
            (agent_id,),
        ).fetchall()

        lines = ["# Index\n"]
        current_dir = ""
        for path, is_dir, size in rows:
            parts = path.strip("/").split("/")
            if len(parts) > 1:
                parent = "/" + "/".join(parts[:-1])
                if parent != current_dir:
                    current_dir = parent
                    lines.append(f"\n## {current_dir}/\n")
            if is_dir:
                lines.append(f"- **{parts[-1]}/** (directory)")
            else:
                lines.append(f"- `{parts[-1]}` ({size}b)")

        content = "\n".join(lines) + "\n"
        self.write(agent_id, "/index.md", content.encode())
        return content

    # ── Search ──────────────────────────────────────────────────────

    def search(self, query: str, agent_id: str | None = None, limit: int = 50) -> list[dict]:
        """Full-text search across file contents.

        Searches all non-deleted files (optionally scoped to one agent).
        Returns matches with path, agent_id, and matching line. Use
        ``search_detailed`` to also learn whether the result was cut at
        ``limit``.
        """
        return self.search_detailed(query, agent_id=agent_id, limit=limit)["results"]

    def search_detailed(self, query: str, agent_id: str | None = None,
                        limit: int = 50) -> dict:
        """Case-insensitive substring search over every live file.

        Returns ``{"results", "truncated", "files_scanned", "files_total"}``.
        ``truncated`` is True when more matches exist than ``limit`` allowed —
        there is no cap on how many files are looked at. Each distinct blob is
        decompressed and scanned once, however many files share it.
        """
        results: list[dict] = []
        needle = query.lower()

        sql = (
            "SELECT agent_id, path, content_hash FROM files "
            "WHERE deleted = 0 AND is_dir = 0 AND content_hash IS NOT NULL"
        )
        params: list = []
        if agent_id:
            sql += " AND agent_id = ?"
            params.append(agent_id)
        sql += " ORDER BY path, agent_id"

        rows = self.conn.execute(sql, params).fetchall()
        # content_hash -> [(line_no, text)], so shared blobs are scanned once
        hits_by_blob: dict[str, list[tuple[int, str]]] = {}
        truncated = False
        scanned = 0
        for aid, path, content_hash in rows:
            scanned += 1
            hits = hits_by_blob.get(content_hash)
            if hits is None:
                hits = []
                try:
                    content = self.blobs.retrieve(content_hash).decode(
                        "utf-8", errors="replace")
                except Exception:
                    content = ""
                # one whole-blob test first: most files do not match at all
                if needle in content.lower():
                    for i, line in enumerate(content.split("\n"), 1):
                        if needle in line.lower():
                            hits.append((i, line.strip()[:200]))
                hits_by_blob[content_hash] = hits
            for line_no, text in hits:
                if len(results) >= limit:
                    truncated = True
                    break
                results.append({
                    "agent_id": aid,
                    "path": path,
                    "line": line_no,
                    "content": text,
                })
            if truncated:
                break
        return {
            "results": results,
            "truncated": truncated,
            "files_scanned": scanned,
            "files_total": len(rows),
        }

    # ── Garbage collection ───────────────────────────────────────────

    def gc(self, apply: bool = False, prune_history: bool = False,
           vacuum: bool = True) -> dict:
        """Reclaim blobs that nothing refers to any more.

        A blob is kept while any file row (live or an old version) or any
        checkpoint manifest names its hash. ``prune_history=True`` first
        drops old file versions that no checkpoint needs, which is what
        frees space in a database where files were overwritten many times —
        at the cost of ``file_history`` for those versions.

        ``apply=False`` (the default) changes nothing and reports what would
        be freed. With ``apply=True`` the rows are deleted in one transaction
        and the file is then VACUUMed so the space returns to the disk.
        """
        conn = self.conn
        if conn.in_transaction:
            conn.commit()
        bad = conn.execute(
            "SELECT COUNT(*) FROM checkpoints WHERE NOT json_valid(file_manifest)"
        ).fetchone()[0]
        if bad:
            raise ValueError(
                f"{bad} checkpoint(s) have an unreadable file list, so it is not "
                "safe to decide which blobs are unused. Nothing was removed.")

        def db_bytes() -> int:
            try:
                return os.path.getsize(self.db_path)
            except OSError:
                return 0

        report: dict = {
            "applied": False, "prune_history": prune_history,
            "db_bytes_before": db_bytes(), "vacuumed": False,
        }
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute("DROP TABLE IF EXISTS temp._gc_keep")
            conn.execute("CREATE TEMP TABLE _gc_keep (h TEXT PRIMARY KEY)")
            conn.execute(
                "INSERT OR IGNORE INTO _gc_keep "
                "SELECT json_extract(j.value, '$.content_hash') "
                "FROM checkpoints c, json_each(c.file_manifest) j "
                "WHERE json_extract(j.value, '$.content_hash') IS NOT NULL")
            # old versions no checkpoint needs
            prunable = (
                "deleted = 1 AND is_dir = 0 AND NOT EXISTS ("
                "  SELECT 1 FROM checkpoints c, json_each(c.file_manifest) j "
                "  WHERE c.agent_id = files.agent_id "
                "  AND json_extract(j.value, '$.path') = files.path "
                "  AND json_extract(j.value, '$.version') = files.version)")
            report["history_rows"] = conn.execute(
                f"SELECT COUNT(*) FROM files WHERE {prunable}").fetchone()[0]
            if prune_history:
                conn.execute(
                    "INSERT OR IGNORE INTO _gc_keep SELECT content_hash FROM files "
                    f"WHERE content_hash IS NOT NULL AND NOT ({prunable})")
            else:
                conn.execute(
                    "INSERT OR IGNORE INTO _gc_keep SELECT content_hash FROM files "
                    "WHERE content_hash IS NOT NULL")
            unused = ("content_hash NOT IN (SELECT h FROM _gc_keep)")
            total = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(LENGTH(content)), 0) FROM blobs"
            ).fetchone()
            free = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(LENGTH(content)), 0) FROM blobs "
                f"WHERE {unused}").fetchone()
            report.update({
                "blobs_total": total[0], "blob_bytes_total": total[1],
                "blobs_unreferenced": free[0], "blob_bytes_unreferenced": free[1],
                "history_rows_pruned": 0,
            })
            if apply:
                if prune_history:
                    report["history_rows_pruned"] = conn.execute(
                        f"DELETE FROM files WHERE {prunable}").rowcount
                conn.execute(f"DELETE FROM blobs WHERE {unused}")
                report["applied"] = True
            conn.execute("DROP TABLE temp._gc_keep")
            conn.commit()
        except BaseException:
            conn.rollback()
            raise

        if apply and vacuum:
            try:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                conn.execute("VACUUM")
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                report["vacuumed"] = True
            except sqlite3.OperationalError as exc:
                # another process has the database open; the rows are gone
                # and the pages will be reused, the file just did not shrink
                report["vacuum_error"] = str(exc)
        report["db_bytes_after"] = db_bytes()
        return report

    # ── Agent lookup ─────────────────────────────────────────────────

    def resolve_agent(self, ref: str) -> str:
        """Turn what a person typed into an agent_id.

        Accepts a full id, a unique id prefix (4+ characters), or an agent
        name (the newest agent with that name). Raises ValueError with a
        next step when nothing — or more than one id prefix — matches.
        """
        ref = (ref or "").strip()
        row = self.conn.execute(
            "SELECT agent_id FROM agents WHERE agent_id = ?", (ref,)
        ).fetchone()
        if row:
            return row[0]
        row = self.conn.execute(
            "SELECT agent_id FROM agents WHERE name = ? "
            "ORDER BY created_at DESC, agent_id DESC LIMIT 1", (ref,)
        ).fetchone()
        if row:
            return row[0]
        if len(ref) >= 4:
            rows = self.conn.execute(
                "SELECT agent_id FROM agents WHERE substr(agent_id, 1, ?) = ? LIMIT 3",
                (len(ref), ref),
            ).fetchall()
            if len(rows) == 1:
                return rows[0][0]
            if len(rows) > 1:
                raise ValueError(
                    f"'{ref}' matches more than one agent — use more of the id "
                    "(see: kaos ls)")
        raise ValueError(f"Agent not found: {ref} — list agents with: kaos ls")

    # ── Internal Helpers ─────────────────────────────────────────────

    def _assert_agent_exists(self, agent_id: str) -> None:
        """Raise ValueError if agent doesn't exist."""
        row = self.conn.execute(
            "SELECT 1 FROM agents WHERE agent_id = ?", (agent_id,)
        ).fetchone()
        if not row:
            raise ValueError(f"Agent not found: {agent_id}")

    def close(self) -> None:
        """Close the database connection."""
        if hasattr(self._local, "conn") and self._local.conn:
            self._local.conn.close()
            self._local.conn = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
