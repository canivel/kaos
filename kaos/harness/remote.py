"""git remotes and GitHub, with the person's own sign-in.

A shell command the agent runs is sandboxed: it cannot read an SSH key or the
GitHub CLI's token, and it cannot write ``.git/config``. That is right for
arbitrary commands and wrong for the everyday end of a piece of work: push the
branch, open the pull request, read the review. The tools here do exactly
those things. Each one runs ``git`` or ``gh`` directly (no shell), with a
fixed shape of arguments, outside the sandbox, after the permission layer has
asked the person.

KAOS never reads the sign-in. ``git`` and ``gh`` find it themselves, the way
they do when the person types the command. What is refused is anything that
would print a credential (``gh auth``), post a local file (``--body-file``),
open a browser, or change the account (``gh secret``, ``gh ssh-key``).

Only a conversation a person is in gets these tools (``Session(remote=True)``):
benchmark arms, background runs, team workers and sub-agents do not.
"""

from __future__ import annotations

import re
import shutil

from kaos.ccr.tools import ToolDefinition
from kaos.harness.workspace import Workspace, WorkspaceError

REMOTE_TOOLS = {"git_push", "git_pull", "git_fetch", "git_remote", "github"}
MAX_OUTPUT = 30_000

# gh sub-commands that only look
GH_READ = {
    "pr": {"view", "list", "diff", "checks", "status"},
    "issue": {"view", "list", "status"},
    "run": {"view", "list", "watch"},
    "workflow": {"view", "list"},
    "repo": {"view"},
    "release": {"view", "list"},
    "search": {"issues", "prs", "code", "repos", "commits"},
    "label": {"list"},
}
# gh sub-commands that change something on GitHub or in the checkout
GH_WRITE = {
    "pr": {"create", "comment", "edit", "ready", "review", "merge", "close", "reopen",
           "checkout"},
    "issue": {"create", "comment", "edit", "close", "reopen"},
    "run": {"rerun", "cancel"},
    "workflow": {"run"},
    "repo": {"fork"},
    "label": {"create"},
}
# flags that read a local file, open a browser or an editor
_GH_BAD_FLAGS = {"--web", "-w", "--body-file", "-F", "--template", "-T", "--recover",
                 "--editor", "-e"}
# `gh api` is allowed for reading only: nothing that sets a method, a field or a body
_GH_API_BAD = {"-X", "--method", "-f", "-F", "--field", "--raw-field", "--input"}
_URL = re.compile(r"^(https://|ssh://|git@[\w.\-]+:)[\w.\-/~@:+%]+$")
_NAME = re.compile(r"^[A-Za-z0-9][\w.\-/]*$")


def gh_kind(args) -> str:
    """``read`` when a gh call only looks, ``execute`` when it changes something."""
    words = [str(a) for a in (args or [])]
    if words[:1] == ["api"]:
        return "read"
    return "read" if len(words) >= 2 and words[1] in GH_READ.get(words[0], ()) else "execute"


def kind(name: str, args: dict | None = None) -> str:
    """The permission kind of a remote tool call."""
    a = args if isinstance(args, dict) else {}
    if name == "git_fetch":
        return "read"
    if name == "git_remote":
        return "execute" if a.get("url") else "read"
    if name == "github":
        return gh_kind(a.get("args"))
    return "execute"


def subject(name: str, args: dict | None = None) -> tuple[str, str]:
    """``(category, subject)`` for a permission rule: ``git:push*``,
    ``github:pr create``."""
    a = args if isinstance(args, dict) else {}
    if name == "github":
        words = [str(w) for w in (a.get("args") or [])]
        return "github", " ".join(words[:1] if words[:1] == ["api"] else words[:2])
    verb = name[4:]
    tail = str(a.get("branch") or a.get("name") or "").strip()
    return "git", f"{verb} {tail}".strip()


def fill(name: str, args: dict, workspace: Workspace) -> dict:
    """The call with its defaults written in, so the person is asked about (and
    a rule is matched against) the branch that would really be pushed."""
    if name != "git_push" or str(args.get("branch") or "").strip():
        return args
    try:
        r = workspace.run_direct(["git", "symbolic-ref", "--short", "-q", "HEAD"], timeout=15)
    except Exception:  # noqa: BLE001 — the handler reports a real problem
        return args
    return {**args, "branch": r.output.strip()} if r.returncode == 0 and r.output.strip() \
        else args


def title(name: str, args: dict | None = None) -> str:
    """What the person is asked to approve, in plain words."""
    a = args if isinstance(args, dict) else {}
    where = "runs outside the sandbox with your own sign-in"
    if name == "git_push":
        how = " (replacing what is there, if nobody else pushed)" \
            if a.get("force_with_lease") else ""
        return (f"push {a.get('branch') or 'the current branch'} to "
                f"{a.get('remote') or 'origin'}{how} — {where}")
    if name == "git_pull":
        return f"pull the latest commits into this branch — {where}"
    if name == "git_remote":
        return f"point remote '{a.get('name')}' at {a.get('url')}"
    if name == "github":
        return "gh " + " ".join(str(w) for w in (a.get("args") or []))[:300] + f" — {where}"
    return name


class RemoteTools:
    """Handlers bound to one workspace."""

    def __init__(self, workspace: Workspace):
        self.ws = workspace

    def _run(self, argv: list[str], timeout: int = 300) -> tuple[int, str]:
        r = self.ws.run_direct(argv, timeout=timeout)
        out = r.output or ""
        if len(out) > MAX_OUTPUT:
            out = out[:MAX_OUTPUT] + f"\n… [{len(out) - MAX_OUTPUT} more characters]"
        if r.timed_out:
            out += f"\n[stopped after {timeout} seconds]"
        return r.returncode, out.strip()

    def _need_repo(self) -> None:
        if not self.ws.is_git_repo():
            raise WorkspaceError("This directory is not a git repository.")
        if not self.ws.network:
            raise WorkspaceError("The network is switched off for this workspace.")

    def _git(self, *args: str, timeout: int = 300) -> tuple[int, str]:
        return self._run(["git", *args], timeout)

    def _remotes(self) -> list[str]:
        return self._git("remote")[1].split()

    def _branch(self) -> str:
        rc, out = self._git("symbolic-ref", "--short", "-q", "HEAD")
        if rc != 0 or not out:
            raise WorkspaceError(
                "No branch is checked out (detached HEAD). Create one with git_branch "
                "first, then push it.")
        return out.strip()

    @staticmethod
    def _why(out: str) -> str:
        low = out.lower()
        if any(s in low for s in ("permission denied", "authentication failed",
                                  "could not read username", "terminal prompts disabled",
                                  "not logged in", "gh auth login")):
            return ("\n[git or GitHub did not accept this machine's sign-in. The person "
                    "can fix it with `gh auth login` (or by adding an SSH key); KAOS "
                    "cannot do that for them. Tell them exactly this.]")
        if "non-fast-forward" in low or "fetch first" in low or "[rejected]" in low:
            return ("\n[the remote has commits this branch does not. Call git_pull, "
                    "resolve any conflict, then push again.]")
        if "protected branch" in low:
            return ("\n[this branch is protected on the remote. Push a new branch with "
                    "git_branch and open a pull request instead.]")
        return ""

    # git ─────────────────────────────────────────────────────────────
    def git_push(self, branch: str = "", remote: str = "origin",
                 force_with_lease: bool = False) -> str:
        self._need_repo()
        branch = (branch or "").strip() or self._branch()
        remote = (remote or "origin").strip()
        if not _NAME.match(branch) or not _NAME.match(remote):
            raise WorkspaceError(f"'{branch}' on '{remote}' is not a branch and a remote name.")
        remotes = self._remotes()
        if remote not in remotes:
            have = ", ".join(remotes) or "none"
            raise WorkspaceError(
                f"There is no remote named '{remote}' (remotes: {have}). Add one with "
                f"git_remote(name, url), or `github` [\"repo\", \"fork\", \"--remote\"].")
        args = ["push", "-u", remote, branch]
        if force_with_lease:
            args.append("--force-with-lease")
        rc, out = self._git(*args, timeout=600)
        if rc != 0:
            return f"{out}\n[not pushed: exit {rc}]{self._why(out)}"
        return f"{out}\n[pushed {branch} to {remote}]"

    def git_pull(self, rebase: bool = False) -> str:
        self._need_repo()
        if self._git("rev-parse", "--abbrev-ref", "@{upstream}")[0] != 0:
            raise WorkspaceError(
                f"Branch '{self._branch()}' does not follow a remote branch yet, so there "
                f"is nothing to pull. Push it once with git_push, or use git_fetch and "
                f"merge the branch you want with bash.")
        rc, out = self._git("pull", "--rebase" if rebase else "--ff-only", timeout=600)
        if rc != 0:
            more = ("\n[the branches have diverged: call git_pull with rebase=true, or "
                    "merge with bash after git_fetch]") if "not possible to fast-forward" \
                in out.lower() or "diverg" in out.lower() else self._why(out)
            return f"{out}\n[not pulled: exit {rc}]{more}"
        return out or "[already up to date]"

    def git_fetch(self, remote: str = "") -> str:
        self._need_repo()
        remote = (remote or "").strip()
        if remote and (not _NAME.match(remote) or remote not in self._remotes()):
            raise WorkspaceError(f"There is no remote named '{remote}'.")
        rc, out = self._git("fetch", "--prune", *([remote] if remote else ["--all"]),
                            timeout=600)
        if rc != 0:
            return f"{out}\n[not fetched: exit {rc}]{self._why(out)}"
        return out or "[fetched; nothing new]"

    def git_remote(self, name: str = "", url: str = "") -> str:
        if not self.ws.is_git_repo():
            raise WorkspaceError("This directory is not a git repository.")
        name, url = (name or "").strip(), (url or "").strip()
        if not url:
            return self._git("remote", "-v")[1] or "[no remotes yet]"
        if not _NAME.match(name):
            raise WorkspaceError("Give the remote a name, for example origin.")
        if not _URL.match(url):
            raise WorkspaceError(
                "The URL must look like https://github.com/owner/repo.git or "
                "git@github.com:owner/repo.git.")
        verb = "set-url" if name in self._remotes() else "add"
        rc, out = self._git("remote", verb, name, url)
        if rc != 0:
            return f"{out}\n[remote not changed: exit {rc}]"
        return f"[remote '{name}' now points at {url}]"

    # GitHub ──────────────────────────────────────────────────────────
    @staticmethod
    def check_gh(args) -> list[str]:
        """The validated argument list, or a WorkspaceError saying what to do."""
        if isinstance(args, str) or not isinstance(args, (list, tuple)) or not args:
            raise WorkspaceError(
                'args must be a list of words, like ["pr", "create", "--title", '
                '"Fix login", "--body", "Why and what"].')
        words = [str(a) for a in args]
        if words[0] == "gh":
            words = words[1:]
        group, sub = (words + ["", ""])[:2]
        if group == "api":
            bad = [w for w in words[1:] if w.split("=")[0] in _GH_API_BAD]
            if bad or len(words) < 2 or words[1].startswith("-"):
                raise WorkspaceError(
                    "`api` is for reading only: an endpoint and, if you like, --jq and "
                    "--paginate. To change something use pr, issue, run or workflow.")
            return words
        if sub not in GH_READ.get(group, ()) and sub not in GH_WRITE.get(group, ()):
            known = sorted(set(GH_READ) | set(GH_WRITE))
            raise WorkspaceError(
                f"`gh {(group + ' ' + sub).strip()}` is not available here. Available: "
                + "; ".join(f"{g} {'/'.join(sorted(GH_READ.get(g, set()) | GH_WRITE.get(g, set())))}"
                            for g in known) + "; api <endpoint> (read only).")
        for w in words[2:]:
            if w.split("=")[0] in _GH_BAD_FLAGS:
                raise WorkspaceError(
                    f"{w.split('=')[0]} is not available here: it reads a local file or "
                    f"opens a browser or an editor. Put the text in --title and --body.")
        if (group, sub) in (("pr", "create"), ("issue", "create")) and \
                not any(w in ("--title", "-t", "--fill", "-f", "--fill-first", "--fill-verbose")
                        or w.startswith("--title=") for w in words):
            raise WorkspaceError(
                "Give --title and --body (or --fill for a pull request): nobody is at a "
                "prompt to type them.")
        return words

    def github(self, args: list) -> str:
        words = self.check_gh(args)
        if not shutil.which("gh"):
            return ("GitHub's command line tool (`gh`) is not installed on this machine. "
                    "Tell the person: install it from https://cli.github.com and run "
                    "`gh auth login` once. Pushing with git_push works without it.")
        if not self.ws.network:
            raise WorkspaceError("The network is switched off for this workspace.")
        rc, out = self._run(["gh", *words], timeout=900 if words[:2] == ["run", "watch"]
                            else 300)
        if rc != 0:
            return f"{out}\n[gh exited with {rc}]{self._why(out)}"
        return out or "[done]"


def tool_definitions(workspace: Workspace) -> list[ToolDefinition]:
    t = RemoteTools(workspace)
    s = lambda **props: props  # noqa: E731
    return [
        ToolDefinition(
            name="git_push",
            description="Push a branch to its remote and make it follow that remote "
                        "branch. Uses the person's own git sign-in. Push the branch you "
                        "worked on, not the default branch, unless the person asked.",
            parameters={"type": "object", "properties": s(
                branch={"type": "string", "description": "Default: the current branch"},
                remote={"type": "string", "default": "origin"},
                force_with_lease={"type": "boolean", "default": False,
                                  "description": "After a rebase of your own branch only"},
            )},
            handler=t.git_push, timeout_seconds=660),
        ToolDefinition(
            name="git_pull",
            description="Bring the remote's new commits into the current branch "
                        "(fast-forward; rebase=true replays your commits on top).",
            parameters={"type": "object", "properties": s(
                rebase={"type": "boolean", "default": False},
            )},
            handler=t.git_pull, timeout_seconds=660),
        ToolDefinition(
            name="git_fetch",
            description="Download the remote's branches without changing any file here.",
            parameters={"type": "object", "properties": s(
                remote={"type": "string", "description": "Default: every remote"},
            )},
            handler=t.git_fetch, timeout_seconds=660),
        ToolDefinition(
            name="git_remote",
            description="List the remotes, or with name and url add a remote or point "
                        "an existing one somewhere else.",
            parameters={"type": "object", "properties": s(
                name={"type": "string"}, url={"type": "string"},
            )},
            handler=t.git_remote, timeout_seconds=150),
        ToolDefinition(
            name="github",
            description="GitHub through the person's `gh` sign-in. args is the command "
                        "after `gh`, one word per item: pr (create, view, list, diff, "
                        "checks, comment, review, merge, checkout), issue, run, workflow, "
                        "repo view/fork, release, search, label, and api <endpoint> to "
                        "read. Pass text with --title and --body.",
            parameters={"type": "object", "properties": s(
                args={"type": "array", "items": {"type": "string"},
                      "description": 'e.g. ["pr", "create", "--title", "Fix login", '
                                     '"--body", "Why and what", "--draft"]'},
            ), "required": ["args"]},
            handler=t.github, timeout_seconds=960),
    ]
