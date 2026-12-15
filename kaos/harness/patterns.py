"""Recurring tool sequences and skills, derived only from measured local outcomes."""

from collections import defaultdict
from itertools import combinations
import json

KINDS = {"search", "read", "edit", "execute", "fetch", "think"}
WINDOW = 200
MIN_SESSIONS = 3


def history(conn, scope):
    """Keep the denominator, including failures. Never read arguments or commands."""
    rows = conn.execute(
        """SELECT session_id,outcome,json_extract(CASE WHEN json_valid(metadata) THEN metadata ELSE '{}' END,
        '$.applied_skills') FROM harness_sessions
        WHERE scope=? AND learning=1 AND ended_at IS NOT NULL AND outcome IN ('pass','fail')
        AND outcome_source IN ('verify','project_check') ORDER BY ended_at DESC,session_id DESC LIMIT ?""",
        (scope, WINDOW),
    ).fetchall()
    sequences, pairs = defaultdict(list), defaultdict(list)
    for sid, outcome, skills in rows:
        tools = conn.execute(
            "SELECT tool_name FROM tool_calls WHERE agent_id=? ORDER BY started_at,rowid LIMIT 65",
            (sid,),
        ).fetchall()
        # Whole sequences only. An unfamiliar tool is a boundary, never a name
        # to display. Keep failed tool calls in sequences with a scored result.
        if 2 <= len(tools) <= 64 and all(t[0] in KINDS for t in tools):
            sequence = []
            for (tool,) in tools:
                if not sequence or tool != sequence[-1]:
                    sequence.append(tool)
            if 2 <= len(sequence) <= 8 and "edit" in sequence:
                sequences[tuple(sequence)].append(outcome == "pass")
        if not isinstance(skills, str) or len(skills) > 512:
            continue
        try:
            ids = json.loads(skills)
        except (ValueError, RecursionError):
            continue
        if isinstance(ids, list) and len(ids) <= 8:
            for pair in combinations(
                sorted({v for v in ids if type(v) is int and 0 < v < 2**63}), 2
            ):
                pairs[pair].append(outcome == "pass")

    def summarize(groups):
        return [
            dict(items=list(key), sessions=len(values), passed=sum(values))
            for key, values in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0]))
            if len(values) >= MIN_SESSIONS
        ][:8]

    return dict(window=len(rows), sequences=summarize(sequences), skill_pairs=summarize(pairs))
