"""Numbers quoted in the docs must match the code (scripts/doc_facts.py)."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("doc_facts", REPO / "scripts" / "doc_facts.py")
doc_facts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(doc_facts)


@pytest.fixture(scope="module")
def facts():
    return doc_facts.compute_facts()


def test_facts_come_from_the_code(facts):
    import kaos
    from kaos.schema import SCHEMA_VERSION
    assert facts["version"] == facts["package_version"] == kaos.__version__
    assert facts["schema_version"] == SCHEMA_VERSION
    assert facts["tables"] >= 26 and facts["fts_tables"] == 2
    assert {"anthropic", "openai", "local", "claude_code"} <= set(facts["provider_names"])
    assert facts["providers"] == len(facts["provider_names"])
    assert "click" in facts["base_dependency_names"]
    assert facts["base_dependencies"] == len(facts["base_dependency_names"])


def test_mcp_tool_count_matches_the_server(facts):
    pytest.importorskip("mcp")
    from kaos.mcp.server import _builtin_tool_list
    assert facts["mcp_tools"] == len(_builtin_tool_list())


def test_docs_agree_with_the_code(facts):
    problems = doc_facts.check_docs(facts)
    assert not problems, "\n" + "\n".join(
        f"{p['file']}:{p['line']}: says {p['fact']} = {p['doc']}, code says {p['code']}"
        for p in problems)


def test_every_checked_doc_exists():
    for rel in doc_facts.CHECKED:
        assert (REPO / rel).exists(), f"{rel} is listed in doc_facts.CHECKED but is gone"


@pytest.mark.parametrize("fact", ["version", "mcp_tools", "schema_version", "tables",
                                  "fts_tables", "providers", "base_dependencies"])
def test_each_fact_is_actually_stated_somewhere(facts, fact):
    """A rule that matches nothing checks nothing: every fact must be found,
    with the right value, in at least one checked doc."""
    if facts[fact] is None:
        pytest.skip("extra not installed")
    patterns = [p for key, p in doc_facts.RULES if key == fact]
    text = "\n".join((REPO / rel).read_text(encoding="utf-8") for rel in doc_facts.CHECKED)
    found = [m.group(1) for p in patterns for m in re.finditer(p, text)]
    assert str(facts[fact]) in found, f"no checked doc states {fact}"


def test_a_wrong_number_is_caught(facts, tmp_path, monkeypatch):
    doc = tmp_path / "README.md"
    doc.write_text(
        "the 12-tool MCP server\n"
        "badge/version-0.0.1-blue\n"
        "All 3 SQLite tables + 9 FTS5 indexes (schema v2)\n"
        "It supports **99 providers**\n"
        "small, on 40 dependencies\n"
        "v0.5 shipped 18 MCP tools\n")          # history: not a current claim
    monkeypatch.setattr(doc_facts, "REPO", tmp_path)
    problems = doc_facts.check_docs(facts, ["README.md"])
    assert {p["fact"] for p in problems} == {
        "mcp_tools", "version", "tables", "fts_tables", "schema_version",
        "providers", "base_dependencies"}
    assert all(p["line"] != 6 for p in problems)
