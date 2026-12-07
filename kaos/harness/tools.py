"""Coding tools bound to a Workspace: read, write, edit, glob, grep, bash.

These replace the VFS-only ``fs_*`` tools and the unsandboxed ``shell_exec``
for harness sessions. Every tool operates on the same real directory, so an
agent can run what it writes.
"""

from __future__ import annotations

import fnmatch
import os
import re
from pathlib import Path

from kaos.ccr.tools import ToolDefinition, ToolRegistry
from kaos.harness.workspace import Workspace, WorkspaceError

_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".kaos",
              ".pytest_cache", ".ruff_cache", "dist", "build", ".mypy_cache"}
READ_TOOLS = {"read_file", "glob", "grep"}
WRITE_TOOLS = {"write_file", "edit_file"}
EXEC_TOOLS = {"bash"}


def _walk(root: Path, base: Path):
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        for f in sorted(filenames):
            yield Path(dirpath) / f


class WorkspaceTools:
    """Tool handlers over one Workspace."""

    def __init__(self, workspace: Workspace):
        self.ws = workspace

    # read ────────────────────────────────────────────────────────────
    def read_file(self, path: str, offset: int = 1, limit: int = 2000) -> str:
        text = self.ws.read_text(path)
        lines = text.splitlines()
        start = max(1, int(offset or 1))
        chunk = lines[start - 1:start - 1 + int(limit or 2000)]
        body = "\n".join(f"{i:>6}\t{line}" for i, line in enumerate(chunk, start))
        if start - 1 + len(chunk) < len(lines):
            body += f"\n… [{len(lines) - (start - 1 + len(chunk))} more lines]"
        return body or "[empty file]"

    def glob(self, pattern: str, path: str = ".") -> str:
        base = self.ws.resolve(path)
        hits = []
        for p in _walk(self.ws.root, base):
            rel = str(p.relative_to(self.ws.root))
            if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(p.name, pattern) \
                    or p.match(pattern):
                hits.append(rel)
                if len(hits) >= 500:
                    break
        return "\n".join(hits) if hits else "[no matches]"

    def grep(self, pattern: str, path: str = ".", include: str = "",
             ignore_case: bool = False, max_results: int = 200) -> str:
        try:
            rx = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
        except re.error as e:
            raise WorkspaceError(f"invalid regex: {e}") from e
        base = self.ws.resolve(path)
        files = [base] if base.is_file() else _walk(self.ws.root, base)
        out: list[str] = []
        for p in files:
            if include and not fnmatch.fnmatch(p.name, include):
                continue
            try:
                if p.stat().st_size > 2_000_000:
                    continue
                with open(p, encoding="utf-8", errors="strict") as fh:
                    for n, line in enumerate(fh, 1):
                        if rx.search(line):
                            out.append(f"{p.relative_to(self.ws.root)}:{n}: "
                                       f"{line.rstrip()[:300]}")
                            if len(out) >= max_results:
                                out.append(f"… [stopped at {max_results} matches]")
                                return "\n".join(out)
            except (UnicodeDecodeError, OSError):
                continue
        return "\n".join(out) if out else "[no matches]"

    # write ───────────────────────────────────────────────────────────
    def write_file(self, path: str, content: str) -> str:
        n = self.ws.write_text(path, content)
        return f"wrote {n} bytes to {self.ws.rel(path)}"

    def edit_file(self, path: str, old_string: str, new_string: str,
                  replace_all: bool = False) -> str:
        text = self.ws.read_text(path)
        if old_string == new_string:
            raise WorkspaceError("old_string and new_string are identical")
        count = text.count(old_string)
        if count == 0:
            raise WorkspaceError(
                f"old_string not found in {path}. Read the file and copy the "
                "text exactly, including whitespace.")
        if count > 1 and not replace_all:
            raise WorkspaceError(
                f"old_string occurs {count} times in {path}; add surrounding "
                "context to make it unique or pass replace_all=true.")
        new = text.replace(old_string, new_string) if replace_all \
            else text.replace(old_string, new_string, 1)
        self.ws.write_text(path, new)
        return f"edited {self.ws.rel(path)} ({count if replace_all else 1} replacement(s))"

    # exec ────────────────────────────────────────────────────────────
    def bash(self, command: str, timeout: int = 120) -> str:
        return self.ws.run(command, timeout=min(int(timeout or 120), 1800)).render()


def tool_definitions(workspace: Workspace) -> list[ToolDefinition]:
    t = WorkspaceTools(workspace)
    s = lambda **props: props  # noqa: E731
    return [
        ToolDefinition(
            name="read_file",
            description="Read a text file from the workspace with line numbers. "
                        "Use offset/limit for large files.",
            parameters={"type": "object", "properties": s(
                path={"type": "string", "description": "Path relative to the workspace root"},
                offset={"type": "integer", "description": "1-based first line", "default": 1},
                limit={"type": "integer", "description": "Max lines", "default": 2000},
            ), "required": ["path"]},
            handler=t.read_file),
        ToolDefinition(
            name="glob",
            description="Find files by glob pattern (e.g. '**/*.py', 'src/*.ts').",
            parameters={"type": "object", "properties": s(
                pattern={"type": "string"},
                path={"type": "string", "description": "Directory to search", "default": "."},
            ), "required": ["pattern"]},
            handler=t.glob),
        ToolDefinition(
            name="grep",
            description="Search file contents with a regular expression. Returns "
                        "path:line: text for each match.",
            parameters={"type": "object", "properties": s(
                pattern={"type": "string", "description": "Python regex"},
                path={"type": "string", "default": "."},
                include={"type": "string", "description": "Filename glob filter, e.g. '*.py'"},
                ignore_case={"type": "boolean", "default": False},
            ), "required": ["pattern"]},
            handler=t.grep),
        ToolDefinition(
            name="write_file",
            description="Create or overwrite a file in the workspace.",
            parameters={"type": "object", "properties": s(
                path={"type": "string"}, content={"type": "string"},
            ), "required": ["path", "content"]},
            handler=t.write_file),
        ToolDefinition(
            name="edit_file",
            description="Replace an exact string in a file. old_string must match "
                        "exactly and be unique unless replace_all is true.",
            parameters={"type": "object", "properties": s(
                path={"type": "string"}, old_string={"type": "string"},
                new_string={"type": "string"},
                replace_all={"type": "boolean", "default": False},
            ), "required": ["path", "old_string", "new_string"]},
            handler=t.edit_file),
        ToolDefinition(
            name="bash",
            description=f"Run a shell command in the workspace root "
                        f"(sandbox: {workspace.sandbox}; writes outside the "
                        f"workspace are blocked when sandboxed).",
            parameters={"type": "object", "properties": s(
                command={"type": "string"},
                timeout={"type": "integer", "description": "Seconds", "default": 120},
            ), "required": ["command"]},
            handler=t.bash, timeout_seconds=1800),
    ]


def build_registry(afs, workspace: Workspace, permission_policy=None) -> ToolRegistry:
    """A ToolRegistry holding only the workspace coding tools (the VFS
    ``fs_*`` tools and the unsandboxed ``shell_exec`` are removed)."""
    reg = ToolRegistry(afs, permission_policy=permission_policy)
    reg._tools.clear()
    for td in tool_definitions(workspace):
        reg.register(td)
    return reg
