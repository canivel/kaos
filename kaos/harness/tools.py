"""Coding tools bound to a Workspace: read, write, edit, glob, grep, bash
(foreground and background), git, a task list, and web fetch/search.

These replace the VFS-only ``fs_*`` tools and the unsandboxed ``shell_exec``
for harness sessions. Every tool operates on the same real directory, so an
agent can run what it writes.

Every tool is in exactly one of ``READ_TOOLS``, ``WRITE_TOOLS``,
``EXEC_TOOLS``, ``NETWORK_TOOLS`` and ``PLAN_TOOLS``; ``tool_kind`` turns
that into the kind a permission layer decides on.
"""

from __future__ import annotations

import fnmatch
import os
import re
from pathlib import Path

from kaos.ccr.tools import ToolDefinition, ToolRegistry
from kaos.harness import hostos
from kaos.harness.workspace import Workspace, WorkspaceError

_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".kaos",
              ".pytest_cache", ".ruff_cache", "dist", "build", ".mypy_cache"}
# look, change nothing
READ_TOOLS = {"read_file", "glob", "grep", "bash_output", "git_status", "git_diff",
              "diagnostics"}
# change files in the workspace
WRITE_TOOLS = {"write_file", "edit_file"}
# run something: a command, or git in a way that runs the repository's hooks
EXEC_TOOLS = {"bash", "bash_stop", "git_commit", "git_branch"}
# read from the internet; nothing in the workspace changes
NETWORK_TOOLS = {"web_fetch", "web_search"}
# the agent's own task list, held in memory
PLAN_TOOLS = {"todo_write", "todo_read"}
# git remotes and GitHub with the person's own sign-in (kaos.harness.remote);
# only a conversation a person is in gets them
REMOTE_TOOLS = {"git_push", "git_pull", "git_fetch", "git_remote", "github"}   # = remote.REMOTE_TOOLS
_REMOTE_HINT = re.compile(r"^\s*(gh\s|git\s+(push|pull|fetch|clone|remote\s+(add|set-url)|config)\b)")

MAX_BG_READ = 30_000               # characters of background output shown per read
TODO_STATUSES = ("pending", "in_progress", "done")
MAX_TODOS = 100
_TODO_MARK = {"pending": "[ ]", "in_progress": "[~]", "done": "[x]"}
_TODO_ALIASES = {"completed": "done", "complete": "done", "todo": "pending",
                 "in-progress": "in_progress", "doing": "in_progress", "active": "in_progress"}


def tool_kind(name: str, args: dict | None = None) -> str:
    """The permission kind of a workspace tool: ``read`` / ``search`` /
    ``edit`` / ``execute`` / ``fetch`` (network) / ``think`` (task list), or
    ``other`` for a tool this module does not define. A remote tool's kind
    depends on the call: looking at a pull request reads, opening one does not."""
    if name in ("glob", "grep"):
        return "search"
    if name in REMOTE_TOOLS:
        from kaos.harness import remote
        return remote.kind(name, args)
    for kind, names in (("read", READ_TOOLS), ("edit", WRITE_TOOLS), ("execute", EXEC_TOOLS),
                        ("fetch", NETWORK_TOOLS), ("think", PLAN_TOOLS)):
        if name in names:
            return kind
    return "other"


def _walk(root: Path, base: Path):
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        for f in sorted(filenames):
            yield Path(dirpath) / f


class WorkspaceTools:
    """Tool handlers over one Workspace."""

    def __init__(self, workspace: Workspace, *, opener=None):
        self.ws = workspace
        #: the agent's task list, ``[{"text", "status"}]`` — a UI may show it
        self.todos: list[dict] = []
        self.remote = False       # set when the remote tools are registered too
        self._opener = opener          # tests inject one; None means the real network
        #: language-server diagnostics (kaos.harness.lsp), when the conversation has them
        self.lsp = None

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
        return f"wrote {n} bytes to {self.ws.rel(path)}" + self._problems(path)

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
        return (f"edited {self.ws.rel(path)} ({count if replace_all else 1} replacement(s))"
                + self._problems(path))

    def _problems(self, path: str) -> str:
        """What a language server says about a file just written: nothing when
        it is clean, when there is no server, or when the server is slow."""
        if self.lsp is None:
            return ""
        try:
            block = self.lsp.after_edit(path)
        except Exception:  # noqa: BLE001 — the edit already succeeded
            return ""
        return "\n\n" + block if block else ""

    def diagnostics(self, path: str) -> str:
        self.ws.read_text(path)            # a clear error for a file that is not there
        if self.lsp is None:
            return "[no diagnostics: no language server is in use in this conversation]"
        return self.lsp.report(path)

    # exec ────────────────────────────────────────────────────────────
    def bash(self, command: str, timeout: int = 120, background: bool = False) -> str:
        if background:
            bid = self.ws.start_background(command)
            return (f"Started in the background as {bid}. Read its output with "
                    f"bash_output(id=\"{bid}\") and stop it with bash_stop(id=\"{bid}\").")
        r = self.ws.run(command, timeout=min(int(timeout or 120), 1800))
        if getattr(self, "_observe_command", None) == command:
            self._observed_result = r
        if r.returncode == 0 and not r.output and not r.interrupted and not r.timed_out:
            return "[exit code 0, no output]"
        out = r.render()
        if r.returncode != 0 and self.remote and self.ws.sandbox != "none" \
                and _REMOTE_HINT.match(command):
            out += ("\n[shell commands run in a sandbox that keeps the person's git and "
                    "GitHub sign-in out of reach and git's config read-only. Use the "
                    "git_push, git_pull, git_fetch, git_remote or github tool instead.]")
        return out

    @staticmethod
    def _bg_render(state: str, info: dict) -> str:
        head = f"[{info['id']} {state}]"
        if info["dropped"]:
            head += f" [{info['dropped']} earlier characters were dropped: read more often]"
        out = info["output"]
        if len(out) > MAX_BG_READ:
            out = f"… [{len(out) - MAX_BG_READ} chars elided] …\n" + out[-MAX_BG_READ:]
        return f"{head}\n{out or '[no new output]'}"

    def bash_output(self, id: str) -> str:  # noqa: A002 — the name the model sees
        info = self.ws.background_output(id)
        state = "running" if info["running"] else f"exited with code {info['returncode']}"
        return self._bg_render(state, info)

    def bash_stop(self, id: str) -> str:  # noqa: A002
        info = self.ws.stop_background(id)
        return self._bg_render("stopped" if info["was_running"]
                               else f"had already exited with code {info['returncode']}", info)

    # git ─────────────────────────────────────────────────────────────
    def _git(self, *args: str, timeout: int = 120):
        """Run git through the workspace shell: sandboxed and journaled like
        any other command, so the repository's hooks are confined too."""
        if not self.ws.is_git_repo():
            raise WorkspaceError(
                "This directory is not a git repository. Run `git init` with bash "
                "first if you want one.")
        return self.ws.run_argv(["git", *args], timeout=timeout)

    def git_status(self) -> str:
        out = self._git("status", "--short", "--branch").render()
        clean = out.startswith("##") and "\n" not in out.strip()
        return out.rstrip() + ("\n[clean: nothing to commit]" if clean else "")

    def git_diff(self, staged: bool = False, path: str = "") -> str:
        args = ["diff", "--no-color"] + (["--cached"] if staged else [])
        if path:
            args += ["--", self.ws.rel(path) or "."]
        r = self._git(*args)
        if r.returncode == 0 and not r.output.strip():
            return "[no staged changes]" if staged else \
                "[no unstaged changes; pass staged=true to see what is staged]"
        return r.render()

    def git_commit(self, message: str, paths: list[str] | None = None) -> str:
        if not (message or "").strip():
            raise WorkspaceError("The commit message is empty. Say what changed in one line.")
        if isinstance(paths, str):
            paths = [paths]
        if paths:
            add = self._git("add", "--", *[self.ws.rel(p) or "." for p in paths])
        else:
            add = self._git("add", "-u")
        if add.returncode != 0:
            raise WorkspaceError(f"git add failed: {add.output.strip()[:500]}")
        if self._git("diff", "--cached", "--quiet").returncode == 0:
            untracked = self._git("ls-files", "--others",
                                  "--exclude-standard").output.splitlines()
            hint = (f" There are new files git does not track yet ({', '.join(untracked[:5])}"
                    f"{', …' if len(untracked) > 5 else ''}): name them in paths to include "
                    f"them.") if untracked and not paths else ""
            raise WorkspaceError("Nothing to commit: no changes are staged." + hint)
        r = self._git("commit", "-m", message.strip(), timeout=600)   # hooks run: never --no-verify
        if r.returncode != 0:
            return (r.render() + "\n[not committed: git or one of the repository's hooks "
                    "refused. Fix what it reports and call git_commit again.]")
        return r.render()

    def git_branch(self, name: str) -> str:
        name = (name or "").strip()
        if not name or name.startswith("-") or \
                self._git("check-ref-format", "--branch", name).returncode != 0:
            raise WorkspaceError(
                f"'{name}' is not a valid branch name. Use letters, digits, '-', '_' "
                f"and '/', for example fix/login-timeout.")
        r = self._git("checkout", "-b", name)
        if r.returncode != 0 and "already exists" in r.output:
            raise WorkspaceError(
                f"A branch named '{name}' already exists. Pick another name, or switch "
                f"to it with bash: git checkout {name}")
        return r.render()

    # task list ───────────────────────────────────────────────────────
    def _todo_render(self) -> str:
        if not self.todos:
            return "[the task list is empty]"
        done = sum(1 for t in self.todos if t["status"] == "done")
        lines = [f"{_TODO_MARK[t['status']]} {t['text']}" for t in self.todos]
        return "\n".join(lines) + f"\n({done} of {len(self.todos)} done)"

    def todo_write(self, items: list) -> str:
        if not isinstance(items, list):
            raise WorkspaceError(
                'items must be a list like [{"text": "Add the test", "status": "pending"}].')
        if len(items) > MAX_TODOS:
            raise WorkspaceError(f"At most {MAX_TODOS} tasks; merge the small ones.")
        new = []
        for i, item in enumerate(items, 1):
            if isinstance(item, str):
                item = {"text": item}
            if not isinstance(item, dict) or not str(item.get("text") or "").strip():
                raise WorkspaceError(f"Task {i} has no text. Each task needs a \"text\".")
            status = str(item.get("status") or "pending").strip().lower()
            status = _TODO_ALIASES.get(status, status)
            if status not in TODO_STATUSES:
                raise WorkspaceError(
                    f"Task {i} has status '{item.get('status')}'. Use one of: "
                    f"{', '.join(TODO_STATUSES)}.")
            new.append({"text": " ".join(str(item["text"]).split())[:500], "status": status})
        self.todos[:] = new        # in place: a UI holding the list sees the change
        return self._todo_render()

    def todo_read(self) -> str:
        return self._todo_render()

    # web ─────────────────────────────────────────────────────────────
    def web_fetch(self, url: str, max_chars: int = 20_000) -> str:
        from kaos.harness import web
        if not self.ws.network:
            return "Could not fetch: the network is switched off for this workspace."
        return web.fetch(url, max_chars=max_chars, opener=self._opener)

    def web_search(self, query: str, max_results: int = 8) -> str:
        from kaos.harness import web
        if not self.ws.network:
            return "Search failed: the network is switched off for this workspace."
        return web.search(query, max_results=max_results, opener=self._opener)


def tool_definitions(workspace: Workspace,
                     tools: WorkspaceTools | None = None) -> list[ToolDefinition]:
    """The built-in agent's tools. Pass ``tools`` to keep a handle on the
    object behind them (its ``todos`` list, for a UI)."""
    t = tools or WorkspaceTools(workspace)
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
                        f"workspace are blocked when sandboxed). For a command "
                        f"that keeps running (a dev server, a watcher) pass "
                        f"background=true: it returns an id at once."
                        + (" " + hostos.shell_description()
                           if hostos.shell_description() else ""),
            parameters={"type": "object", "properties": s(
                command={"type": "string"},
                timeout={"type": "integer", "description": "Seconds", "default": 120},
                background={"type": "boolean", "default": False,
                            "description": "Start it and return an id without waiting"},
            ), "required": ["command"]},
            handler=t.bash, timeout_seconds=1800),
        ToolDefinition(
            name="bash_output",
            description="Read what a background command printed since the last "
                        "read, and whether it is still running.",
            parameters={"type": "object", "properties": s(
                id={"type": "string", "description": "The id bash returned, e.g. bg1"},
            ), "required": ["id"]},
            handler=t.bash_output),
        ToolDefinition(
            name="bash_stop",
            description="Stop a background command and everything it started.",
            parameters={"type": "object", "properties": s(
                id={"type": "string", "description": "The id bash returned, e.g. bg1"},
            ), "required": ["id"]},
            handler=t.bash_stop),
        ToolDefinition(
            name="git_status",
            description="Show the current branch and which files are changed, "
                        "staged or untracked.",
            parameters={"type": "object", "properties": {}},
            handler=t.git_status, timeout_seconds=150),
        ToolDefinition(
            name="git_diff",
            description="Show uncommitted changes as a diff. staged=true shows "
                        "what is staged for the next commit instead.",
            parameters={"type": "object", "properties": s(
                staged={"type": "boolean", "default": False},
                path={"type": "string", "description": "Limit to one file or directory"},
            )},
            handler=t.git_diff, timeout_seconds=150),
        ToolDefinition(
            name="git_commit",
            description="Commit changes. Stages the files named in paths, or every "
                        "change to already-tracked files when paths is omitted "
                        "(new files must be named). The repository's hooks run.",
            parameters={"type": "object", "properties": s(
                message={"type": "string", "description": "What changed and why"},
                paths={"type": "array", "items": {"type": "string"},
                       "description": "Files or directories to stage first"},
            ), "required": ["message"]},
            handler=t.git_commit, timeout_seconds=900),
        ToolDefinition(
            name="git_branch",
            description="Create a new branch from the current commit and switch to it.",
            parameters={"type": "object", "properties": s(
                name={"type": "string", "description": "e.g. fix/login-timeout"},
            ), "required": ["name"]},
            handler=t.git_branch, timeout_seconds=150),
        ToolDefinition(
            name="todo_write",
            description="Replace your task list. Use it to plan work of several "
                        "steps and to mark progress; send the whole list each time.",
            parameters={"type": "object", "properties": s(
                items={"type": "array", "items": {"type": "object", "properties": s(
                    text={"type": "string"},
                    status={"type": "string", "enum": list(TODO_STATUSES)},
                ), "required": ["text", "status"]}},
            ), "required": ["items"]},
            handler=t.todo_write),
        ToolDefinition(
            name="todo_read",
            description="Show your task list as a checklist.",
            parameters={"type": "object", "properties": {}},
            handler=t.todo_read),
        ToolDefinition(
            name="web_fetch",
            description="Fetch a public web page (http or https) and return it as "
                        "readable text. Not for localhost or private addresses: "
                        "use bash for a server on this machine.",
            parameters={"type": "object", "properties": s(
                url={"type": "string"},
                max_chars={"type": "integer", "default": 20000,
                           "description": "Cut the page after this many characters"},
            ), "required": ["url"]},
            handler=t.web_fetch, timeout_seconds=90),
        ToolDefinition(
            name="web_search",
            description="Search the web. Returns numbered results: title, URL and "
                        "a short summary. Open a result with web_fetch.",
            parameters={"type": "object", "properties": s(
                query={"type": "string"},
                max_results={"type": "integer", "default": 8},
            ), "required": ["query"]},
            handler=t.web_search, timeout_seconds=60),
    ]


def diagnostics_tool(tools: WorkspaceTools) -> ToolDefinition:
    """``diagnostics``: only registered for a conversation that has a language
    server (``kaos.harness.lsp.attach``), so it is not in ``tool_definitions``."""
    return ToolDefinition(
        name="diagnostics",
        description="Ask the language server for the errors and warnings in one "
                    "file (type errors, syntax errors, unknown names). Edits "
                    "already report them; use this to check a file again.",
        parameters={"type": "object", "properties": {
            "path": {"type": "string", "description": "Path relative to the workspace root"},
        }, "required": ["path"]},
        handler=tools.diagnostics, timeout_seconds=60)


def web_search_enabled() -> bool:
    """Web search is on unless a person switches it off (``harness.web_search:
    false`` in kaos.yaml, or ``KAOS_WEB_SEARCH=0``). It needs no key: it reads
    a public search page, presenting itself as a browser because that page
    answers nothing else. The person is asked before the first search in a
    project, like for any site."""
    return os.environ.get("KAOS_WEB_SEARCH", "").strip().lower() not in (
        "0", "false", "off", "no")


def build_registry(afs, workspace: Workspace, permission_policy=None, *,
                   remote: bool = False) -> ToolRegistry:
    """A ToolRegistry holding only the workspace coding tools (the VFS
    ``fs_*`` tools and the unsandboxed ``shell_exec`` are removed).
    ``remote=True`` adds push, pull and GitHub with the person's own sign-in:
    pass it only for a conversation a person is in."""
    reg = ToolRegistry(afs, permission_policy=permission_policy)
    reg._tools.clear()
    # the object behind the tools: ``reg.workspace_tools.todos`` is the task list
    reg.workspace_tools = WorkspaceTools(workspace)
    for td in tool_definitions(workspace, reg.workspace_tools):
        if td.name == "web_search" and not web_search_enabled():
            continue
        reg.register(td)
    if remote:
        from kaos.harness import remote as _remote
        reg.workspace_tools.remote = True
        for td in _remote.tool_definitions(workspace):
            reg.register(td)
    return reg
