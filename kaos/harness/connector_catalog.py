"""Ready-made connectors, and the ones you already set up in other apps.

``CATALOG`` is a short list of well-known MCP servers so adding one is a
choice and at most one question, not a command line to look up. Every entry
is somebody else's software or service: KAOS only knows how to start it or
where it lives. Remote ones marked ``sign_in`` use the browser sign-in
(``connectors.login``).

``importable`` reads the ``mcpServers`` block (and nothing else) of the
config files Claude Code, Claude Desktop and Cursor keep, so a person can
bring those connectors over with one command.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from kaos.harness.connectors import Connector, ConnectorError, _from_definition

# An input is one thing a person fills in. ``{key}`` in args/url/headers/env is
# replaced by the answer. ``secret`` inputs may be left empty to read the
# value from the environment variable named in ``env_var`` each time.
CATALOG: list[dict] = [
    {"id": "filesystem", "title": "Files outside the project",
     "about": "Read and write files in another folder you choose.",
     "command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "{folder}"],
     "inputs": [{"key": "folder", "label": "Folder to share", "default": "~"}]},
    {"id": "fetch", "title": "Web pages",
     "about": "Fetch a web page and read it as text.",
     "command": "uvx", "args": ["mcp-server-fetch"]},
    {"id": "context7", "title": "Library documentation (Context7)",
     "about": "Up-to-date documentation and examples for open-source libraries.",
     "url": "https://mcp.context7.com/mcp"},
    {"id": "deepwiki", "title": "Repository guides (DeepWiki)",
     "about": "Ask questions about public GitHub repositories.",
     "url": "https://mcp.deepwiki.com/mcp"},
    {"id": "playwright", "title": "Browser (Playwright)",
     "about": "Open pages, click, type and take screenshots in a real browser.",
     "command": "npx", "args": ["-y", "@playwright/mcp@latest"]},
    {"id": "chrome-devtools", "title": "Chrome DevTools",
     "about": "Inspect a page in Chrome: console, network, performance.",
     "command": "npx", "args": ["-y", "chrome-devtools-mcp@latest"]},
    {"id": "github", "title": "GitHub",
     "about": "Issues, pull requests, code search and Actions.",
     "url": "https://api.githubcopilot.com/mcp/",
     "headers": {"Authorization": "Bearer {token}"},
     "inputs": [{"key": "token", "label": "GitHub personal access token", "secret": True,
                 "env_var": "GITHUB_TOKEN",
                 "help": "Create one at github.com/settings/tokens"}]},
    {"id": "linear", "title": "Linear", "about": "Issues, projects and cycles.",
     "url": "https://mcp.linear.app/mcp", "sign_in": True},
    {"id": "notion", "title": "Notion", "about": "Search and edit pages and databases.",
     "url": "https://mcp.notion.com/mcp", "sign_in": True},
    {"id": "sentry", "title": "Sentry", "about": "Errors, traces and releases.",
     "url": "https://mcp.sentry.dev/mcp", "sign_in": True},
    {"id": "atlassian", "title": "Jira and Confluence (Atlassian)",
     "about": "Issues and pages in your Atlassian site.",
     "url": "https://mcp.atlassian.com/v1/mcp", "sign_in": True},
    {"id": "figma", "title": "Figma", "about": "Read designs and components.",
     "url": "https://mcp.figma.com/mcp", "sign_in": True},
    {"id": "supabase", "title": "Supabase", "about": "Databases, tables and logs.",
     "url": "https://mcp.supabase.com/mcp", "sign_in": True},
    {"id": "vercel", "title": "Vercel", "about": "Projects, deployments and logs.",
     "url": "https://mcp.vercel.com", "sign_in": True},
    {"id": "stripe", "title": "Stripe", "about": "Customers, payments and documentation.",
     "url": "https://mcp.stripe.com", "sign_in": True},
    {"id": "huggingface", "title": "Hugging Face",
     "about": "Search models, datasets, papers and Spaces.",
     "url": "https://huggingface.co/mcp"},
    {"id": "cloudflare-docs", "title": "Cloudflare documentation",
     "about": "Search the Cloudflare developer documentation.",
     "url": "https://docs.mcp.cloudflare.com/mcp"},
    {"id": "git", "title": "Git", "about": "Read history, diffs and branches of a repository.",
     "command": "uvx", "args": ["mcp-server-git"]},
    {"id": "memory", "title": "Notes (knowledge graph)",
     "about": "A small local store the agent can save facts to.",
     "command": "npx", "args": ["-y", "@modelcontextprotocol/server-memory"]},
    {"id": "time", "title": "Time zones", "about": "Current time and conversions.",
     "command": "uvx", "args": ["mcp-server-time"]},
]

_NEEDS = {"npx": "Node.js", "uvx": "uv", "docker": "Docker"}


def entry(catalog_id: str) -> dict | None:
    return next((e for e in CATALOG if e["id"] == catalog_id), None)


def public(e: dict) -> dict:
    """One catalogue entry as a client shows it."""
    program = e.get("command", "")
    return {
        "id": e["id"], "title": e["title"], "about": e["about"],
        "kind": "remote" if e.get("url") else "local",
        "sign_in": bool(e.get("sign_in")),
        "runs": e.get("url") or " ".join([program, *e.get("args", [])]),
        "needs": _NEEDS.get(program, ""),
        "ready": not program or shutil.which(program) is not None,
        "inputs": [{"key": i["key"], "label": i["label"], "secret": bool(i.get("secret")),
                    "default": i.get("default", ""), "env_var": i.get("env_var", ""),
                    "help": i.get("help", "")} for i in e.get("inputs", [])],
    }


def listing() -> list[dict]:
    return [public(e) for e in CATALOG]


def build(catalog_id: str, values: dict | None = None, name: str | None = None) -> Connector:
    """Make a connector from a catalogue entry and a person's answers."""
    e = entry(catalog_id)
    if e is None:
        raise ConnectorError(f"'{catalog_id}' is not in the catalogue")
    values = dict(values or {})
    filled: dict[str, str] = {}
    for i in e.get("inputs", []):
        v = str(values.get(i["key"], "") or "").strip()
        if not v and i.get("secret") and i.get("env_var"):
            v = "${" + i["env_var"] + "}"          # read from the environment each time
        if not v:
            v = str(i.get("default", ""))
        if not v:
            raise ConnectorError(f"{i['label']} is needed")
        if i["key"] == "folder":
            v = str(Path(v).expanduser())
        filled[i["key"]] = v

    def fill(text: str) -> str:
        for k, v in filled.items():
            text = text.replace("{" + k + "}", v)
        return text

    if e.get("url"):
        c = Connector(name=name or e["id"], transport="http", url=fill(e["url"]),
                      headers={k: fill(v) for k, v in e.get("headers", {}).items()})
    else:
        c = Connector(name=name or e["id"], command=e["command"],
                      args=[fill(a) for a in e.get("args", [])],
                      env={k: fill(v) for k, v in e.get("env", {}).items()})
    return c.validate()


# ── Connectors already set up in other apps ──────────────────────────

def _sources() -> list[tuple[str, Path]]:
    home = Path.home()
    if sys.platform == "darwin":
        desktop = home / "Library/Application Support/Claude/claude_desktop_config.json"
    elif os.name == "nt":
        desktop = Path(os.environ.get("APPDATA", home)) / "Claude/claude_desktop_config.json"
    else:
        desktop = home / ".config/Claude/claude_desktop_config.json"
    return [("Claude Code", home / ".claude.json"), ("Claude Desktop", desktop),
            ("Cursor", home / ".cursor/mcp.json")]


def importable(sources: list[tuple[str, Path]] | None = None) -> list[dict]:
    """Connectors found in other apps' settings. Only each file's
    ``mcpServers`` block is looked at."""
    found: list[dict] = []
    seen: set[str] = set()
    for app, path in sources if sources is not None else _sources():
        try:
            servers = json.loads(path.read_text()).get("mcpServers") or {}
        except (OSError, ValueError, AttributeError):
            continue
        if not isinstance(servers, dict):
            continue
        for name, d in sorted(servers.items()):
            safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in str(name))[:40]
            c = _from_definition(safe.lstrip("-_") or "connector", d)
            if c is None or c.name in seen:
                continue
            seen.add(c.name)
            found.append({"app": app, "connector": c})
    return found
