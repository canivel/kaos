#!/usr/bin/env python
"""Numbers the docs quote, computed from the code.

    uv run python scripts/doc_facts.py            # print the facts
    uv run python scripts/doc_facts.py --check    # exit 1 if a doc disagrees
    uv run python scripts/doc_facts.py --check --all   # also report-only files

The version, table count, provider count, MCP tool count and dependency
count drifted in the docs for several releases. `tests/test_doc_facts.py`
runs the check, so a doc that states a different number fails CI.

A claim is only checked where it is written as a current fact (see RULES).
Lines that describe history ("grew from 50 to 58", "v0.9.1 added 8 tools")
are skipped.
"""

from __future__ import annotations

import ast
import json
import re
import sqlite3
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

# Docs that must agree with the code (current-state documents).
CHECKED = [
    "README.md",
    "docs/README.md",
    "docs/architecture.md",
    "docs/cli-reference.md",
    "docs/deployment.md",
    "docs/mcp-integration.md",
    "docs/meta-harness.md",
    "docs/schema.md",
    "docs/tutorial-local-agents.md",
    "plugins/claude-code/README.md",
]
# Checked only with --all and never by the test: files owned elsewhere.
REPORT_ONLY = ["CLAUDE.md", "docs/harness.md"]

# A match on a line with one of these is describing the past, not the present.
HISTORICAL = re.compile(
    r"shipped|grew|evolution|added|→|->|\bv0\.\d|\bnew tools\b|held the surface",
    re.IGNORECASE)

# (fact key, regex with ONE capturing group holding the number/version)
RULES: list[tuple[str, str]] = [
    ("version", r"badge/version-(\d+\.\d+\.\d+)-"),
    ("version", r"orchestration framework \(v(\d+\.\d+\.\d+)\)"),
    ("mcp_tools", r"MCP%20tools-(\d+)-"),
    ("mcp_tools", r"\b(\d+)-tool (?:KAOS |MCP )"),
    ("mcp_tools", r"\b(\d+) MCP tools\b"),
    ("mcp_tools", r"\*\*(\d+) tools\*\*"),
    ("mcp_tools", r"\ball (\d+) tools\b"),
    ("mcp_tools", r"MCP server \((\d+) tools"),
    ("mcp_tools", r"\((\d+) tools total\)"),
    ("mcp_tools", r"exposes (\d+) tools"),
    ("mcp_tools", r"[—-] (\d+) tools, Claude Code"),
    ("mcp_tools", r"│\s+(\d+) tools:"),
    ("schema_version", r"Schema version: \*\*(\d+)\*\*"),
    ("schema_version", r"\(schema v(\d+)\)"),
    ("tables", r"\bAll (\d+) SQLite tables\b"),
    ("tables", r"\*\*(\d+) tables \+ \d+ FTS5 indexes\*\*"),
    ("fts_tables", r"\b\d+ (?:SQLite )?tables\*{0,2} \+ (\d+) FTS5 index"),
    ("fts_tables", r"\*\*\d+ tables \+ (\d+) FTS5 indexes\*\*"),
    ("providers", r"\*\*(\d+) providers\*\*"),
    ("providers", r"\((\d+) providers\)"),
    ("providers", r"→ (\d+) providers\b"),
    ("base_dependencies", r"\bon (\d+) dependencies\b"),
    ("base_dependencies", r"\((\d+) deps\)"),
]


def _schema_counts() -> tuple[int, int, int]:
    from kaos.schema import SCHEMA_VERSION, init_schema
    conn = sqlite3.connect(":memory:")
    init_schema(conn)
    rows = conn.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = 'table'").fetchall()
    conn.close()
    fts = [n for n, sql in rows if sql and "USING fts5" in sql]
    shadow = {n for n, _ in rows if any(n.startswith(f + "_") for f in fts)}
    tables = [n for n, _ in rows
              if n not in fts and n not in shadow and not n.startswith("sqlite_")]
    return SCHEMA_VERSION, len(tables), len(fts)


def _provider_names() -> list[str]:
    """Provider names `create_provider` accepts (the string literals its
    `provider_type` is compared with), read from the source so no provider
    package has to be importable."""
    source = (REPO / "kaos" / "router" / "providers.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    fn = next(n for n in ast.walk(tree)
              if isinstance(n, ast.FunctionDef) and n.name == "create_provider")
    names: set[str] = set()
    for node in ast.walk(fn):
        if not (isinstance(node, ast.Compare) and isinstance(node.left, ast.Name)
                and node.left.id == "provider_type"):
            continue
        for comp in node.comparators:
            items = comp.elts if isinstance(comp, (ast.Tuple, ast.List, ast.Set)) else [comp]
            names.update(i.value for i in items
                         if isinstance(i, ast.Constant) and isinstance(i.value, str))
    return sorted(names)


def _mcp_tool_count() -> int | None:
    try:
        from kaos.mcp.server import _builtin_tool_list
    except ImportError:          # the [mcp] extra is not installed
        return None
    return len(_builtin_tool_list())


def compute_facts() -> dict:
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    import kaos
    schema_version, tables, fts = _schema_counts()
    providers = _provider_names()
    return {
        "version": project["version"],
        "package_version": kaos.__version__,
        "schema_version": schema_version,
        "tables": tables,
        "fts_tables": fts,
        "providers": len(providers),
        "provider_names": providers,
        "mcp_tools": _mcp_tool_count(),
        "base_dependencies": len(project["dependencies"]),
        "base_dependency_names": [re.split(r"[<>=!~ \[]", d, maxsplit=1)[0]
                                  for d in project["dependencies"]],
    }


def check_docs(facts: dict | None = None, files: list[str] | None = None) -> list[dict]:
    """Every place a checked doc states a number the code disagrees with."""
    facts = facts or compute_facts()
    problems: list[dict] = []
    if facts["version"] != facts["package_version"]:
        problems.append({
            "file": "kaos/__init__.py", "line": 0, "fact": "version",
            "doc": facts["package_version"], "code": facts["version"],
            "text": "kaos.__version__ differs from pyproject.toml"})
    for rel in files if files is not None else CHECKED:
        path = REPO / rel
        if not path.exists():
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for key, pattern in RULES:
                expected = facts.get(key)
                if expected is None:
                    continue
                for m in re.finditer(pattern, line):
                    if key == "mcp_tools" and HISTORICAL.search(line):
                        continue
                    if m.group(1) != str(expected):
                        problems.append({
                            "file": rel, "line": lineno, "fact": key,
                            "doc": m.group(1), "code": expected,
                            "text": line.strip()[:160]})
    # one line can match two rules for the same fact
    seen, unique = set(), []
    for p in problems:
        key = (p["file"], p["line"], p["fact"], p["doc"])
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def main(argv: list[str]) -> int:
    facts = compute_facts()
    if "--check" not in argv:
        print(json.dumps(facts, indent=2))
        return 0
    files = CHECKED + (REPORT_ONLY if "--all" in argv else [])
    problems = check_docs(facts, files)
    for p in problems:
        print(f"{p['file']}:{p['line']}: says {p['fact']} = {p['doc']}, "
              f"the code says {p['code']}\n    {p['text']}")
    if problems:
        print(f"\n{len(problems)} doc claim(s) disagree with the code. "
              "Fix the doc (or the code), then re-run: "
              "uv run python scripts/doc_facts.py --check")
        return 1
    print(f"Docs agree with the code ({len(files)} files checked).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
