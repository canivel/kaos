import json

from kaos.harness.mcp_tools import dispatch
from kaos.harness.patterns import history
from kaos.harness.workspace import scope_key
from tests.test_check_credit import session
from tests.test_factory38 import project  # noqa: F401


def test_repeated_sessions_keep_losses_and_do_not_share_tool_data(project):  # noqa: F811
    root, db = project
    scope = scope_key(root)

    def record(where=scope, source="verify", outcome="pass", learning=1, other=False):
        sid = session(db, where)
        db.conn.execute(
            """UPDATE harness_sessions SET outcome_source=?,outcome=?,learning=?,
            ended_at='2026-02-02',metadata=? WHERE session_id=?""",
            (source, outcome, learning, json.dumps({"applied_skills": [4, 3, 4]}), sid),
        )
        for name in ["read", "read", "edit", "connector:private" if other else "execute"]:
            db.log_tool_call(sid, name, {"command": "secret"})
        db.conn.execute("UPDATE tool_calls SET started_at='2026-02-01' WHERE agent_id=?", (sid,))
        db.conn.commit()

    record()
    record()
    record(learning=0)
    record(where="another")
    record(source="user")
    assert history(db.conn, scope) == dict(window=2, sequences=[], skill_pairs=[])
    record(source="project_check", outcome="fail")
    record(other=True)
    result = dispatch(db, "harness_factory_evidence", dict(cwd=str(root), patterns=True))
    assert "private" not in result and "secret" not in result
    assert json.loads(result) == dict(
        window=4,
        sequences=[dict(items=["read", "edit", "execute"], sessions=3, passed=2)],
        skill_pairs=[dict(items=[3, 4], sessions=4, passed=3)],
    )
