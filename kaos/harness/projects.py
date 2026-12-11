"""Projects: the folders a person works in.

A project is one or more folders with a name. Conversations happen in a
project, what KAOS learns is kept per project, and a team is tied to projects
(``kaos.harness.teamspace``). The folder a person opens is its project: the
first time, a project is made for exactly that folder. Folders can be grouped
into one project, and a folder inside a bigger project can be split off.

The list lives in ``KAOS_HOME/project_list.json`` on this computer. Nothing
here is written by an agent.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from kaos._ids import new_ulid


def _path() -> Path:
    return Path(os.environ.get("KAOS_HOME") or Path.home() / ".kaos") / "project_list.json"


def _load() -> list[dict]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        rows = data.get("projects") if isinstance(data, dict) else None
    except (OSError, ValueError):
        rows = None
    return [r for r in rows or [] if isinstance(r, dict) and r.get("id") and r.get("folders")]


def _save(rows: list[dict]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"projects": rows}, indent=2), encoding="utf-8")
    tmp.replace(path)


def _norm(folder: str | os.PathLike) -> str:
    return str(Path(folder).expanduser().resolve())


def _inside(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def everything() -> list[dict]:
    return _load()


def get(project_id: str) -> dict | None:
    return next((p for p in _load() if p["id"] == project_id), None)


def find(path: str | os.PathLike) -> dict | None:
    """The project this path belongs to: the one whose folder contains it most
    closely. None when no project has been made for it yet."""
    here = _norm(path)
    best, depth = None, -1
    for p in _load():
        for f in p["folders"]:
            if _inside(here, f) and len(f) > depth:
                best, depth = p, len(f)
    return best


def ensure(path: str | os.PathLike) -> tuple[dict, bool]:
    """The project for a folder a person opened, made now if there is none.
    Returns ``(project, created)``."""
    found = find(path)
    if found is not None:
        return found, False
    folder = _norm(path)
    project = {"id": new_ulid(), "name": Path(folder).name or folder, "folders": [folder],
               "scope": folder, "team": None, "created_at": int(time.time())}
    _save(_load() + [project])
    return project, True


def _update(project_id: str, change) -> dict:
    rows = _load()
    for p in rows:
        if p["id"] == project_id:
            change(p)
            _save(rows)
            return p
    raise KeyError(f"no such project: {project_id}")


def rename(project_id: str, name: str) -> dict:
    name = " ".join(name.split())[:80]
    if not name:
        raise ValueError("a project needs a name")
    return _update(project_id, lambda p: p.update(name=name))


def add_folder(project_id: str, folder: str | os.PathLike) -> dict:
    """Group another folder into a project. A folder belongs to one project:
    if it was a project by itself, that one goes away (its memory stays in the
    database under its own scope and is not merged)."""
    f = _norm(folder)
    if not Path(f).is_dir():
        raise ValueError(f"folder not found: {folder}")
    rows = _load()
    target = next((p for p in rows if p["id"] == project_id), None)
    if target is None:
        raise KeyError(f"no such project: {project_id}")
    for p in rows:
        if p is not target and f in p["folders"]:
            p["folders"].remove(f)
    rows = [p for p in rows if p["folders"]]
    if f not in target["folders"]:
        target["folders"].append(f)
    _save(rows)
    return target


def split(folder: str | os.PathLike) -> dict:
    """Make this folder a project of its own, even inside a bigger one."""
    f = _norm(folder)
    rows = _load()
    for p in rows:
        if f in p["folders"]:
            return p
    project = {"id": new_ulid(), "name": Path(f).name or f, "folders": [f], "scope": f,
               "team": None, "created_at": int(time.time())}
    _save(rows + [project])
    return project


def link(project_id: str, team: dict | None) -> dict:
    """Tie a project to a team's project (``{"team_id", "key"}``), or untie it."""
    return _update(project_id, lambda p: p.update(team=team))


def legacy_scope(path: str | os.PathLike) -> str:
    """What the memory scope was before projects: the repository's top folder,
    or the folder itself outside git."""
    p = Path(path).resolve()
    try:
        top = subprocess.run(["git", "-C", str(p), "rev-parse", "--path-format=absolute",
                              "--git-common-dir"], capture_output=True, text=True, timeout=10)
        if top.returncode == 0 and top.stdout.strip():
            common = Path(top.stdout.strip())
            return str(common.parent if common.name == ".git" else common)
    except (OSError, subprocess.SubprocessError):
        pass
    return str(p)


def adopt(afs, project: dict) -> int:
    """Once per project: bring over what earlier conversations in its folders
    learned while memory was still kept per repository. Only conversations
    that ran inside the project's folders move; the rest stay where they are.
    Returns how many conversations moved."""
    if project.get("adopted"):
        return 0
    moved = 0
    conn = afs.conn
    for folder in project["folders"]:
        old = legacy_scope(folder)
        if old == project["scope"]:
            continue
        rows = conn.execute(
            "SELECT h.session_id, a.config FROM harness_sessions h JOIN agents a "
            "ON a.agent_id = h.session_id WHERE h.scope = ?", (old,)).fetchall()
        ids = []
        for sid, config in rows:
            try:
                cwd = (json.loads(config or "{}") or {}).get("cwd") or ""
            except ValueError:
                cwd = ""
            if cwd and _inside(_norm(cwd), folder):
                ids.append(sid)
        for i in range(0, len(ids), 400):
            chunk = ids[i:i + 400]
            marks = ",".join("?" * len(chunk))
            conn.execute(f"UPDATE harness_sessions SET scope = ? WHERE session_id IN ({marks})",
                         (project["scope"], *chunk))
            conn.execute(f"UPDATE memory_bank SET scope = ? WHERE scope = ? "
                         f"AND source_session IN ({marks})", (project["scope"], old, *chunk))
            conn.execute(f"UPDATE memory_bank_ops SET scope = ? WHERE scope = ? "
                         f"AND session_id IN ({marks})", (project["scope"], old, *chunk))
        moved += len(ids)
    conn.commit()
    _update(project["id"], lambda p: p.update(adopted=True))
    project["adopted"] = True
    return moved
