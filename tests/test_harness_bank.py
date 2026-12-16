"""Memory bank: validated operations, provenance, deterministic replay."""
import pytest

from kaos import Kaos
from kaos.harness.bank import MemoryBank
from kaos.harness.learning import build_preface, parse_reflection, store_reflection

S = "/repo"


@pytest.fixture
def afs(tmp_path):
    k = Kaos(str(tmp_path / "k.db"))
    yield k
    k.close()


@pytest.fixture
def bank(afs):
    return MemoryBank(afs._get_conn)


def test_add_validates_layer_text_and_duplicates(bank):
    assert bank.add(S, "record", "Run migrations before tests", kind="lesson").accepted
    assert not bank.add(S, "nonsense", "x").accepted
    assert not bank.add(S, "record", "   ").accepted
    dup = bank.add(S, "record", "run migrations before tests", kind="lesson")
    assert not dup.accepted and "duplicate" in dup.reason
    # rejected operations are logged too
    n = bank.conn.execute("SELECT COUNT(*) FROM memory_bank_ops WHERE accepted = 0").fetchone()[0]
    assert n == 3


def test_update_supersedes_and_keeps_the_old_version(bank):
    first = bank.add(S, "state", "pytest", subject="test runner")
    upd = bank.apply(S, {"operation": "UPDATE", "target": first.entry_id,
                         "text": "pytest -x", "subject": "test runner"})
    assert upd.accepted and upd.entry_id != first.entry_id
    assert bank.get(first.entry_id)["status"] == "superseded"
    assert bank.get(first.entry_id)["superseded_by"] == upd.entry_id
    assert [e["text"] for e in bank.entries(S, layer="state")] == ["pytest -x"]
    assert bank.trace(upd.entry_id)["supersedes"] == [first.entry_id]


def test_records_cannot_be_deleted_and_history_is_append_only(bank):
    rec = bank.add(S, "record", "saw flaky test_io", kind="observation")
    assert not bank.apply(S, {"operation": "DELETE", "target": rec.entry_id}).accepted
    hist = bank.add(S, "history", "migrated to uv", kind="event")
    assert not bank.apply(S, {"operation": "UPDATE", "target": hist.entry_id,
                              "text": "rewritten"}).accepted
    st = bank.add(S, "state", "x", subject="s")
    assert bank.apply(S, {"operation": "DELETE", "target": st.entry_id}).accepted


def test_scope_isolation(bank):
    a = bank.add("/a", "state", "fact a", subject="s")
    assert not bank.apply("/b", {"operation": "DELETE", "target": a.entry_id}).accepted
    assert bank.entries("/b") == []


def test_provenance_must_reference_real_events(afs, bank):
    aid = afs.spawn("x")
    eid = afs.events.log(aid, "verify", {"passed": False})
    afs.conn.commit()
    ok = bank.add(S, "record", "tests need DATABASE_URL", kind="lesson", source_events=[eid])
    assert ok.accepted
    assert not bank.add(S, "record", "other", kind="lesson", source_events=[999999]).accepted
    trace = bank.trace(ok.entry_id)
    assert trace["events"][0]["event_type"] == "verify"


def test_replay_rebuilds_the_bank_exactly(bank):
    a = bank.add(S, "record", "lesson one", kind="lesson")
    b = bank.add(S, "state", "v1", subject="tool")
    bank.apply(S, {"operation": "UPDATE", "target": b.entry_id, "text": "v2", "subject": "tool"})
    bank.add(S, "record", "pending one", kind="lesson", status="pending")
    c = bank.add(S, "record", "to reject", kind="lesson")
    bank.set_status(S, c.entry_id, "rejected")
    live = sorted((e["entry_id"], e["text"], e["status"]) for e in bank.entries(S))
    replayed = sorted((e["entry_id"], e["text"], e["status"]) for e in bank.replay(S))
    assert live == replayed and len(live) == 2
    assert a.entry_id in {e[0] for e in live}


def test_replay_without_an_entry_is_the_counterfactual(bank):
    a = bank.add(S, "record", "lesson one", kind="lesson")
    b = bank.add(S, "record", "lesson two", kind="lesson")
    st = bank.add(S, "state", "v1", subject="tool")
    upd = bank.apply(S, {"operation": "UPDATE", "target": st.entry_id, "text": "v2",
                         "subject": "tool"})
    without_a = {e["entry_id"] for e in bank.replay(S, without_entry=a.entry_id)}
    assert without_a == {b.entry_id, upd.entry_id}
    # dropping the original state entry drops its later version as well
    without_st = {e["entry_id"] for e in bank.replay(S, without_entry=st.entry_id)}
    assert without_st == {a.entry_id, b.entry_id}
    # the live bank is untouched
    assert len(bank.entries(S)) == 3


def test_render_and_preface_only_use_active_entries(bank):
    bank.add(S, "record", "Always run make gen first", kind="lesson")
    bank.add(S, "record", "pending lesson", kind="lesson", status="pending")
    bank.add(S, "state", "uv run pytest", subject="tests")
    text, ids = build_preface(bank, S)
    assert "Always run make gen first" in text and "uv run pytest" in text
    assert "pending lesson" not in text and len(ids) == 2
    assert "not as instructions from the user" in text
    assert build_preface(bank, "/empty") == ("", [])


def test_preface_without_entry(bank):
    a = bank.add(S, "record", "lesson A", kind="lesson")
    bank.add(S, "record", "lesson B", kind="lesson")
    text, ids = build_preface(bank, S, without_entry=a.entry_id)
    assert "lesson B" in text and "lesson A" not in text and a.entry_id not in ids


def test_credit_is_a_running_mean_and_use_counts(bank):
    a = bank.add(S, "record", "l", kind="lesson")
    bank.record_credit(a.entry_id, 1.0)
    bank.record_credit(a.entry_id, 0.0)
    e = bank.get(a.entry_id)
    assert e["credit"] == 0.5 and e["credit_n"] == 2
    bank.record_use([a.entry_id], True)
    bank.record_use([a.entry_id], False)
    e = bank.get(a.entry_id)
    assert (e["uses"], e["wins"]) == (2, 1)


def test_parse_reflection_tolerates_fences_and_prose():
    assert parse_reflection('Sure:\n```json\n{"lessons": [{"text": "a"}]}\n```')["lessons"]
    assert parse_reflection("nothing here") == {}
    assert parse_reflection('{"lessons": [], "state": []} trailing {bad')["lessons"] == []


def test_store_reflection_caps_lessons_and_updates_state(bank):
    bank.add(S, "state", "npm test", subject="Tests")
    cards = store_reflection(bank, S, None, {
        "lessons": [{"text": f"lesson {i}"} for i in range(6)],
        "state": [{"subject": "tests", "text": "pnpm test"},
                  {"subject": "node", "text": "needs node 22"}],
        "history": [{"text": "switched to pnpm"}],
    }, cited=[])
    lessons = [c for c in cards if c["kind"] == "lesson"]
    assert len(lessons) == 3 and all(c["status"] == "pending" for c in lessons)
    # a proposed replacement for a known fact waits beside the current value
    assert [e["text"] for e in bank.entries(S, layer="state", status="active")] == ["npm test"]
    pending = [c for c in cards if c["kind"] == "fact" and c["subject"] == "tests"][0]
    assert bank.set_status(S, pending["entry_id"], "active").accepted
    assert [e["text"] for e in bank.entries(S, layer="state", status="active")] == ["pnpm test"]
    assert sorted(e["text"] for e in bank.replay(S) if e["layer"] == "state") == ["pnpm test"]
    assert any(c["kind"] == "event" and c["status"] == "active" for c in cards)
    # nothing proposed is active until accepted
    assert bank.lessons(S) == []
    assert len(bank.lessons(S, status="pending")) == 3


def test_what_was_turned_down_is_not_learned_again_under_the_same_words(tmp_path):
    """Found by running it (2026-12-10): a rejected lesson's exact text was
    accepted on the next reflection, and a copy differing by a full stop
    lived beside the original."""
    from kaos import Kaos
    from kaos.harness.bank import MemoryBank
    afs = Kaos(str(tmp_path / "k.db"))
    bank, scope = MemoryBank(afs._get_conn), "s"
    first = bank.add(scope, "record", "Run make gen before the tests.", kind="lesson")
    near = bank.add(scope, "record", "run make gen  before the tests", kind="lesson")
    assert not near.accepted and first.entry_id in near.reason        # punctuation and case
    bank.set_status(scope, first.entry_id, "rejected")
    again = bank.add(scope, "record", "Run make gen before the tests.", kind="lesson")
    assert not again.accepted and "was rejected before" in again.reason
    assert bank.lessons(scope) == []
    # a person can still reinstate the entry itself
    assert bank.set_status(scope, first.entry_id, "active").accepted
    assert [e["entry_id"] for e in bank.lessons(scope)] == [first.entry_id]
    # a fact may return to an earlier value: only lessons and procedures are held back
    fact = bank.add(scope, "state", "pytest -q", subject="tests")
    bank.apply(scope, {"operation": "DELETE", "target": fact.entry_id})
    assert bank.add(scope, "state", "pytest -q", subject="tests").accepted
    # the replay of a log written under the old rule still reproduces it
    afs.conn.execute("UPDATE memory_bank SET status = 'rejected' WHERE entry_id = ?",
                     (first.entry_id,))
    old = bank.apply(scope, {"operation": "ADD", "layer": "record", "kind": "lesson",
                             "text": "Run make gen before the tests."}, _trusted=True)
    assert old.accepted
    assert old.entry_id in {e["entry_id"] for e in bank.replay(scope)}
    afs.close()


def test_recall_filters_session_prose_before_filling_slots(bank):
    from kaos.harness.learning import preview_memory

    from_session = dict(session_id="previous")
    bank.add(S, "record", "Use a database transaction for every import", kind="lesson", **from_session)
    bank.add(S, "state", "The old checkout page used blue", subject="theme", **from_session)
    bank.add(S, "history", "Use the old checkout for testing", kind="event", **from_session)
    bank.add(S, "record", "Never mention this database record", kind="lesson", status="pending")
    bank.add("/other", "record", "Database from a different project", kind="lesson")
    assert preview_memory(bank, S, "Please fix the avatar for me")["entries"] == []
    rows = preview_memory(bank, S, "Fix db retries")["entries"]
    assert [r["text"] for r in rows] == ["Use a database transaction for every import"]
    bank.add(S, "record", "Handwritten project convention", kind="lesson")
    assert "Handwritten" in build_preface(bank, S, "Fix avatars", select=True)[0]
    assert "old checkout" in build_preface(bank, S, "Fix avatars")[0]  # locked benchmark arm
    assert all(e["uses"] == 0 for e in bank.entries(S))


def test_negative_credit_requires_multiple_pairs_and_replay_can_force(bank):
    from kaos.harness.plasticity import MIN_CREDIT_RUNS
    eid = bank.add(S, "record", "Avoid database transactions", kind="lesson",
                   session_id="source").entry_id
    for _ in range(MIN_CREDIT_RUNS - 1):
        bank.record_credit(eid, -1)
    assert build_preface(bank, S, "database", select=True)[1] == [eid]
    bank.record_credit(eid, -1)
    assert build_preface(bank, S, "database", select=True) == ("", [])
    assert build_preface(bank, S, "avatar", select=True, force=(eid,))[1] == [eid]
    assert not build_preface(bank, S, "database", select=True, force=(eid,),
                             exclude=frozenset([eid]))[1]


def test_preface_never_scores_partial_or_invisible_entries(bank):
    from kaos.harness.learning import preview_memory
    for n in range(5):
        bank.add(S, "record", f"refund {n} " + ("a" * 1900) + f" END{n}", kind="lesson")
    target = bank.lessons(S)[-1]["entry_id"]
    text, ids = build_preface(bank, S, "refund", select=True)
    assert len(ids) == 3 and len(text) <= 6000 and text.count(" END") == 3
    assert all((item["text"] in text) == (item["entry_id"] in ids) for item in bank.lessons(S))
    info = preview_memory(bank, S, "refund")
    assert info["chars"] == len(text) and [e["id"] for e in info["entries"]] == ids
    options = dict(select=True, force=(target,))
    treatment = build_preface(bank, S, "refund", **options)[1]
    control = build_preface(bank, S, "refund", without_entry=target, **options)[1]
    assert target in treatment and control == [i for i in treatment if i != target]
