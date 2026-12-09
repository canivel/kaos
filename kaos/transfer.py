"""Copy whole agents between KAOS databases — the engine behind
``kaos export`` and ``kaos import``.

A copy is all-or-nothing: every row of an agent (files, blobs, state, tool
calls, events, checkpoints) arrives, or the destination is left untouched and
``TransferError`` says what was missing. Row ids that are local to one
database (``file_id``, ``event_id``) are re-issued in the destination, so two
databases that both started counting at 1 never collide.
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

# Tables copied per agent, in order. Everything else in a KAOS database
# (memory, skills, dream runs, experiments, ...) is shared, not per-agent.
AGENT_TABLES = ("files", "state", "tool_calls", "events", "checkpoints")


class TransferError(Exception):
    """An export/import could not be completed. Nothing was written."""


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def _shared_columns(src: sqlite3.Connection, dst: sqlite3.Connection,
                    table: str, skip: tuple[str, ...] = ()) -> list[str]:
    dst_cols = set(_columns(dst, table))
    return [c for c in _columns(src, table) if c in dst_cols and c not in skip]


def open_readonly(path: str) -> sqlite3.Connection:
    """Open a KAOS database without creating or modifying it."""
    if not Path(path).is_file():
        raise TransferError(f"No such database: {path}")
    conn = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    try:
        conn.execute("SELECT 1 FROM agents LIMIT 1")
    except sqlite3.DatabaseError as exc:
        conn.close()
        raise TransferError(
            f"{path} is not a KAOS database ({exc})") from exc
    return conn


def _blob_hashes(src: sqlite3.Connection, agent_id: str) -> dict[str, int]:
    """content_hash -> number of file rows of this agent that reference it
    (0 when only a checkpoint manifest does)."""
    refs: dict[str, int] = {}
    for h, n in src.execute(
        "SELECT content_hash, COUNT(*) FROM files "
        "WHERE agent_id = ? AND content_hash IS NOT NULL GROUP BY content_hash",
        (agent_id,),
    ):
        refs[h] = n
    for (manifest,) in src.execute(
        "SELECT file_manifest FROM checkpoints WHERE agent_id = ?", (agent_id,)
    ):
        try:
            entries = json.loads(manifest)
        except (TypeError, ValueError):
            continue
        for entry in entries:
            h = entry.get("content_hash") if isinstance(entry, dict) else None
            if h:
                refs.setdefault(h, 0)
    return refs


def _count(conn: sqlite3.Connection, table: str, agent_id: str) -> int:
    return conn.execute(
        f"SELECT COUNT(*) FROM {table} WHERE agent_id = ?", (agent_id,)
    ).fetchone()[0]


def delete_agent_rows(dst: sqlite3.Connection, agent_id: str) -> None:
    """Remove every per-agent row (blobs stay; ``kaos gc`` reclaims them)."""
    dst.execute(
        "UPDATE agents SET parent_id = NULL WHERE parent_id = ?", (agent_id,))
    dst.execute(
        "UPDATE tool_calls SET parent_call_id = NULL WHERE parent_call_id IN "
        "(SELECT call_id FROM tool_calls WHERE agent_id = ?)", (agent_id,))
    for table in ("checkpoints", "events", "tool_calls", "state", "files"):
        dst.execute(f"DELETE FROM {table} WHERE agent_id = ?", (agent_id,))
    dst.execute("DELETE FROM agents WHERE agent_id = ?", (agent_id,))


def copy_agents(
    src: sqlite3.Connection,
    dst: sqlite3.Connection,
    agent_ids: list[str] | None = None,
    *,
    replace: bool = False,
) -> dict:
    """Copy agents from ``src`` into ``dst`` in one transaction.

    ``agent_ids=None`` copies every agent in ``src``. An agent whose id is
    already in ``dst`` is skipped (``replace=False``) or replaced. Returns
    ``{"imported": [...], "skipped": [...], "rows": {table: n}}``. Raises
    ``TransferError`` — after rolling back — if anything did not arrive.
    """
    if agent_ids is None:
        agent_ids = [r[0] for r in src.execute(
            "SELECT agent_id FROM agents ORDER BY created_at, agent_id")]
    report: dict = {"imported": [], "skipped": [],
                    "rows": {t: 0 for t in ("blobs", *AGENT_TABLES)}}
    if dst.in_transaction:
        dst.commit()
    try:
        dst.execute("BEGIN IMMEDIATE")
        # parents and tool-call parents may arrive after their children
        dst.execute("PRAGMA defer_foreign_keys = ON")
        agent_cols = _shared_columns(src, dst, "agents")
        for agent_id in agent_ids:
            row = src.execute(
                f"SELECT {', '.join(agent_cols)} FROM agents WHERE agent_id = ?",
                (agent_id,),
            ).fetchone()
            if row is None:
                raise TransferError(f"Agent not found in source: {agent_id}")
            name = row[agent_cols.index("name")]
            exists = dst.execute(
                "SELECT 1 FROM agents WHERE agent_id = ?", (agent_id,)
            ).fetchone()
            if exists and not replace:
                report["skipped"].append({"agent_id": agent_id, "name": name})
                continue
            if exists:
                delete_agent_rows(dst, agent_id)
            dst.execute(
                f"INSERT INTO agents ({', '.join(agent_cols)}) "
                f"VALUES ({', '.join('?' * len(agent_cols))})", row)
            _copy_one(src, dst, agent_id, report["rows"])
            report["imported"].append({"agent_id": agent_id, "name": name})

        # a parent that is not part of this copy cannot be referenced
        dst.execute(
            "UPDATE agents SET parent_id = NULL WHERE parent_id IS NOT NULL "
            "AND parent_id NOT IN (SELECT agent_id FROM agents)")
        dst.execute(
            "UPDATE tool_calls SET parent_call_id = NULL "
            "WHERE parent_call_id IS NOT NULL "
            "AND parent_call_id NOT IN (SELECT call_id FROM tool_calls)")

        problems = _verify(src, dst, [a["agent_id"] for a in report["imported"]])
        if problems:
            raise TransferError("; ".join(problems))
        dst.commit()
    except BaseException:
        dst.rollback()
        raise
    return report


def _copy_one(src: sqlite3.Connection, dst: sqlite3.Connection,
              agent_id: str, rows: dict) -> None:
    # blobs first: files reference them
    blob_cols = _shared_columns(src, dst, "blobs", skip=("ref_count",))
    for content_hash, refs in _blob_hashes(src, agent_id).items():
        blob = src.execute(
            f"SELECT {', '.join(blob_cols)} FROM blobs WHERE content_hash = ?",
            (content_hash,),
        ).fetchone()
        if blob is None:
            raise TransferError(
                f"source is missing blob {content_hash[:12]}… "
                f"referenced by agent {agent_id}")
        cur = dst.execute(
            f"INSERT OR IGNORE INTO blobs ({', '.join(blob_cols)}, ref_count) "
            f"VALUES ({', '.join('?' * len(blob_cols))}, ?)", (*blob, refs))
        if cur.rowcount:
            rows["blobs"] += 1
        else:
            dst.execute(
                "UPDATE blobs SET ref_count = ref_count + ? WHERE content_hash = ?",
                (refs, content_hash))

    def copy_table(table: str, skip: tuple[str, ...] = (), order: str = "rowid"):
        cols = _shared_columns(src, dst, table, skip=skip)
        sql = (f"INSERT INTO {table} ({', '.join(cols)}) "
               f"VALUES ({', '.join('?' * len(cols))})")
        n = 0
        for row in src.execute(
            f"SELECT {', '.join(cols)} FROM {table} WHERE agent_id = ? "
            f"ORDER BY {order}", (agent_id,),
        ):
            dst.execute(sql, row)
            n += 1
        rows[table] += n

    copy_table("files", skip=("file_id",))
    copy_table("state")
    copy_table("tool_calls")

    # events get new ids; checkpoints point at them
    event_cols = _shared_columns(src, dst, "events", skip=("event_id",))
    event_sql = (f"INSERT INTO events ({', '.join(event_cols)}) "
                 f"VALUES ({', '.join('?' * len(event_cols))})")
    event_map: dict[int, int] = {}
    for row in src.execute(
        f"SELECT event_id, {', '.join(event_cols)} FROM events "
        "WHERE agent_id = ? ORDER BY event_id", (agent_id,),
    ):
        event_map[row[0]] = dst.execute(event_sql, row[1:]).lastrowid
    rows["events"] += len(event_map)

    cp_cols = _shared_columns(src, dst, "checkpoints")
    cp_sql = (f"INSERT INTO checkpoints ({', '.join(cp_cols)}) "
              f"VALUES ({', '.join('?' * len(cp_cols))})")
    ev_idx = cp_cols.index("event_id") if "event_id" in cp_cols else None
    n = 0
    for row in src.execute(
        f"SELECT {', '.join(cp_cols)} FROM checkpoints WHERE agent_id = ? "
        "ORDER BY rowid", (agent_id,),
    ):
        row = list(row)
        if ev_idx is not None and row[ev_idx] is not None:
            row[ev_idx] = event_map.get(row[ev_idx])
        dst.execute(cp_sql, row)
        n += 1
    rows["checkpoints"] += n


def _verify(src: sqlite3.Connection, dst: sqlite3.Connection,
            agent_ids: list[str]) -> list[str]:
    """Row-for-row check. Returns human-readable problems (empty = complete)."""
    problems = []
    for agent_id in agent_ids:
        for table in AGENT_TABLES:
            want, got = _count(src, table, agent_id), _count(dst, table, agent_id)
            if want != got:
                problems.append(
                    f"agent {agent_id}: {got} of {want} {table} rows arrived")
        missing = dst.execute(
            "SELECT COUNT(*) FROM files WHERE agent_id = ? "
            "AND content_hash IS NOT NULL "
            "AND content_hash NOT IN (SELECT content_hash FROM blobs)",
            (agent_id,),
        ).fetchone()[0]
        if missing:
            problems.append(
                f"agent {agent_id}: {missing} file(s) have no content")
    return problems


def export_agents(db_path: str, agent_ids: list[str], output: str,
                  *, overwrite: bool = False) -> dict:
    """Write ``agent_ids`` from ``db_path`` to a new standalone database at
    ``output``. The file appears only when the export is complete."""
    from kaos.schema import init_schema

    out = Path(output)
    if out.exists() and not overwrite:
        raise TransferError(
            f"{output} already exists — pick another path or pass --force")
    if out.resolve() == Path(db_path).resolve():
        raise TransferError("The output path is the database being exported")
    tmp = out.with_name(f".{out.name}.partial-{os.getpid()}")
    leftovers = [tmp, Path(f"{tmp}-wal"), Path(f"{tmp}-shm"),
                 Path(f"{tmp}-journal")]
    for p in leftovers:
        p.unlink(missing_ok=True)
    src = open_readonly(db_path)
    dst = None
    try:
        dst = sqlite3.connect(str(tmp))
        dst.execute("PRAGMA foreign_keys=ON")
        init_schema(dst)
        report = copy_agents(src, dst, agent_ids)
        dst.close()
        dst = None
        os.replace(tmp, out)
    except sqlite3.Error as exc:
        raise TransferError(f"export failed: {exc}") from exc
    finally:
        if dst is not None:
            dst.close()
        src.close()
        for p in leftovers:
            p.unlink(missing_ok=True)
    report["output"] = str(out)
    report["bytes"] = out.stat().st_size
    return report
