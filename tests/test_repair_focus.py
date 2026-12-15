from types import SimpleNamespace
from kaos.harness.repair_focus import RepairFocus


def event(guard, cmd, text="ok", name="bash"):
    result = dict(role="tool", content=text)
    tool = SimpleNamespace(name=name, input={"command": cmd})
    return guard.observe([tool], [result]), result


def test_failure_requires_a_prior_edit_and_preserves_history():
    guard = RepairFocus()
    for cmd in range(10):
        assert event(guard, str(cmd), "[exit code 1]" if not cmd else "ok")[0] is None
    event(guard, "write", name="write_file")
    fail = event(guard, "test", "assert moved\n[exit code 1]")[1]
    messages = [fail]
    for i in range(1, 8):
        hint, result = event(guard, f"inspect {i}", "x" * 3000)
        messages.append(result)
        assert bool(hint) == (i in (3, 6))
    compact = guard.messages(messages)
    assert len(compact) == len(messages) and compact[0] is fail
    assert all(len(m["content"]) < 600 for m in compact[1:-2])
    assert all(len(m["content"]) == 3000 for m in messages[1:])
    assert compact[-2:] == messages[-2:]
    event(guard, "test")
    assert guard.messages(messages) is messages
    assert not event(guard, "inspect")[0]


def test_subsequent_edit_and_identical_failure_do_not_count_as_success():
    guard = RepairFocus()
    event(guard, "edit", name="edit_file")
    for _ in range(5):
        assert event(guard, "test", "[exit code 1]")[0] is None
    event(guard, "print value")
    event(guard, "print state")
    event(guard, "edit", name="edit_file")
    for i in range(8):
        assert event(guard, str(i))[0] is None


def test_failed_edits_and_timeouts_do_not_clear_evidence():
    guard = RepairFocus()
    event(guard, "edit", "Error: not allowed", "write_file")
    assert not guard.changed
    event(guard, "edit", name="write_file")
    event(guard, "test", "failed\n[exit code 1]")
    event(guard, "test", "[command timed out]")
    event(guard, "test", "Error: not allowed")
    event(guard, "edit", "Error: missing target", "edit_file")
    assert guard.failed == "test" and not guard.diagnostics


def test_offline_socket_denial_is_not_a_verified_service():
    guard = RepairFocus()
    event(guard, "write", name="write_file")
    hint, _ = event(guard, "read", "Permission denied\n[exit code 1]")
    assert not hint
    failure = "self.socket.bind(self.server_address)\nPermissionError: Operation not permitted\n[exit code 1]"
    hint, _ = event(guard, "serve", failure)
    assert "unverified" in hint and "offline" in hint
    assert guard.failed == "read"
    assert not event(guard, "serve", failure)[0]
