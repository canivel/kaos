# ruff: noqa: F811
from types import SimpleNamespace as S
import threading
import json
from kaos.harness.efficiency import WorkingSet, excerpt, KEY
from kaos.harness.delivery import Delivery
from tests.test_delivery import setup, shell, reply, _kaos_home, afs, repo  # noqa:F401


def observe(w, text, revision, tool="bash"):
    w.observe([S(name=tool, input={})], [dict(content=text)])
    w.revision_seen(revision)


def test_change_or_novel_diagnostic_breaks_quiet_streak():
    w = WorkingSet(S())
    w.revision_seen("initial")
    for i in range(25):
        observe(w, f"Error in component {i}", "initial")
        assert not w.pressure
    for i in range(3):
        observe(w, "Error in component 4", "initial")
    assert w.pressure and w.checkpoint[1] == 3
    observe(w, "Error in component 4", "shell modified same file")
    assert not w.pressure and w.rounds == 0
    for i in range(2):
        observe(w, "Error in component 4", "shell modified same file")
    assert not w.pressure


def test_windows_keep_middle_code_and_runtime_failure():
    for target in ["def serialize_order(value):", "ReferenceError: value not found"]:
        text = "unrelated\n" * 900 + target + "\n" + "more\n" * 1500 + "exit 1"
        part = excerpt(text, 1300, "bash", {"serialize_order"})
        assert target in part and part.endswith("exit 1") and len(part) <= 1300


def test_working_view_pins_task_and_preserves_complete_batches_and_log():
    w = WorkingSet(S())
    task = dict(role="user", content="update serializer")
    tracker = S(open_steps=lambda: "Add an integration test", footprint="M\0serializer.py\0")
    msgs = [dict(role="system", content="rules"), task]
    for i in range(60):
        msgs.extend(
            [
                dict(
                    role="assistant",
                    tool_calls=[dict(id=str(i), function=dict(name="read_file", arguments="{}"))],
                ),
                dict(role="tool", content="large " + str(i) + "x" * 3500, tool_call_id=str(i)),
            ]
        )
    original = json.dumps(msgs)
    w.diagnostic = "Error in validation"
    view = w.view(msgs, task, tracker, 32768)
    assert view[1] is task and json.dumps(msgs) == original
    assert len(json.dumps(view)) < len(original) // 8
    assert "serializer.py" in str(view) and "Error in validation" in str(view)
    assert [m["tool_call_id"] for m in view if m["role"] == "tool"] == [
        str(i) for i in range(55, 60)
    ]
    msgs.append(dict(role="user", content="changed direction"))
    assert w.view(msgs, task, tracker, 32768) is msgs


async def test_learning_needs_verified_repair_and_is_session_scoped(afs, repo):
    s, _ = setup(afs, repo, [])
    async with s:
        s.learning = True
        w = WorkingSet(s)
        check = S(
            phase="repair",
            blocked=False,
            passing=None,
            tested=None,
            project_tests="test",
            issue="broken",
            note="secret",
            policy=S(probe=""),
        )
        for n in range(2):
            w.revision_seen(str(n))
            w.feedback(check)
            observe(w, "private code", str(n), "grep")
            observe(w, "updated", str(n + 1), "edit_file")
            check.passing = str(n + 1)
            check.phase = "pending"
            w.feedback(check)
            assert w.scores.get("grep", 0) == n
            check.tested = check.passing
            check.issue = ""
            w.feedback(check)
            w.feedback(check)
            check.phase = "repair"
            check.issue = "broken"
        assert WorkingSet(s).scores == {"grep": 2}
        for _ in range(2):
            for _ in range(4):
                observe(w, "same evidence", "2")
                w.feedback(None)
        assert w.scores["bash"] <= -2
        tools = [{"function": {"name": x}} for x in ["bash", "edit_file", "grep"]]
        assert [t["function"]["name"] for t in w.order(tools)] == ["grep", "edit_file", "bash"]
        assert "secret" not in str(afs.get_state_or(s.agent_id, KEY, {}))
        s.learning = False
        assert WorkingSet(s).scores == {}


async def test_parallel_reads_are_approved_individually_and_preserve_order(afs, repo, monkeypatch):
    s, r = setup(
        afs,
        repo,
        [reply(calls=[("read_file", {"path": p}) for p in ["a.txt", "deny", "b"]]), reply("done")],
    )
    (repo / "b").write_text("two")
    barrier = threading.Barrier(2, timeout=3)
    seen = []
    read = s.workspace.read_text

    def gated(path):
        seen.append(path)
        barrier.wait()
        return read(path)

    async with s:
        original = s._decide

        async def decide(title, kind, detail, **kwargs):
            if detail.get("path") == "deny":
                return False
            return await original(title, kind, detail, **kwargs)

        s._decide = decide
        monkeypatch.setattr(s.workspace, "read_text", gated)
        await s.prompt("change", delivery_plan=Delivery(milestones=True, calls=8))
        outputs = [m["content"] for m in r.seen[-1] if m["role"] == "tool"]
        assert sorted(seen) == ["a.txt", "b"]
        assert "one" in outputs[0] and "not allowed" in outputs[1] and "two" in outputs[2]


async def test_shell_changes_and_mixed_batches_keep_order(afs, repo):
    s, r = setup(
        afs,
        repo,
        [
            reply(
                calls=[
                    ("write_file", dict(path="a.txt", content="first")),
                    ("read_file", dict(path="a.txt")),
                ]
            ),
            *[shell(f"echo {n} > a.txt") for n in range(5)],
            reply("done"),
        ],
    )
    async with s:
        await s.prompt(
            "change",
            delivery_plan=Delivery(
                milestones=True, calls=9, controls=frozenset({"deliverables", "investigation"})
            ),
        )
        assert "first" in str(r.seen[1])
        assert all("bash" in tools for tools in r.offers)


def test_revisited_tree_keeps_original_interface_and_failure():
    w = WorkingSet(S())
    w.revision_seen("first")
    w.observe(
        [S(name="read_file", input={"path": "api.py"})],
        [{"content": "    10\tdef submit(order):\n"}],
    )
    w.revision_seen("next")
    observe(w, "FAIL: test_submit\nRan 1 test in 0.04s\nFAILED (failures=1)", "next")
    w.revision_seen("first")
    assert (
        w.reverted
        and "test_submit" in w.test_failure
        and w.original["api.py"] == ["def submit(order):"]
    )


async def test_read_files_shortcut_uses_native_calls_in_order(afs, repo):
    from kaos.harness.efficiency import expand_reads

    (repo / "b.txt").write_text("second")
    s, r = setup(
        afs, repo, [reply(calls=[("read_files", {"paths": ["a.txt", "b.txt"]})]), reply("done")]
    )
    async with s:
        result = await s.prompt("work", delivery_plan=Delivery(milestones=True, calls=8))
        assert result.tool_calls == 2 and result.tool_errors == 0
        assert "read_files" in r.offers[0]
        results = [x for x in r.seen[-1] if x["role"] == "tool"]
        assert (
            len(results) == 2
            and "one" in results[0]["content"]
            and "second" in results[1]["content"]
        )
    for invalid in [None, ["a"], [1, 2], ["x"] * 7]:
        bad = [S(name="read_files", input={"paths": invalid})]
        assert expand_reads(bad) is bad


def test_unconnected_component_hint_is_specific_to_current_step():
    w = WorkingSet(S())
    w.revision_seen("base")
    w.observe(
        [S(name="read_file", input={"path": "ui.js"})],
        [dict(content="    4\texport function renderCart(items) {\n")],
    )
    w.revision_seen("new")
    todo = [dict(text="connect renderCart to currency conversion", status="in_progress")]
    assert "ui.js" in w.integration_hint(todo)
    assert not w.integration_hint([dict(text="other work", status="in_progress")])
    observe(w, "unused function formatMoney\nFAILED test_lint", "new")
    assert "suppress" in w.integration_hint(todo)
    w.revision_seen("edited")
    assert "suppress" not in w.integration_hint(todo)
    todo[0]["status"] = "done"
    assert not w.integration_hint(todo)


def test_active_caller_edit_offer_resets_after_integration(repo):
    from tests.test_delivery import Tracker, ws

    workspace = ws(repo)
    session = S(workspace=workspace, usage_total={}, _turn_snapshot=workspace.snapshot("before"))
    tracker = Tracker(Delivery(milestones=True, calls=50), session)
    session.todo = [dict(text="Connect submitOrder to validation", status="in_progress")]

    def read(i):
        tracker.observe(
            [S(name="read_file", input={"path": "a.txt", "offset": i})],
            [dict(content=f"{i}\tdef submitOrder(value{i}):")],
        )
        return tracker.prepare(40)

    read(1)
    (repo / "helper.py").write_text("def validate(): pass")
    read(2)
    read(3)
    read(4)
    note, _ = read(4)
    tools = [{"function": {"name": n}} for n in ["edit_file", "write_file", "bash"]]
    assert "a.txt" in note and tracker.offered(tools, False) == tools[:1]
    (repo / "a.txt").write_text("integrated")
    read(6)
    assert not tracker.focus_edit and not tracker.new_only


def test_failure_attribution_requires_new_path_and_actual_assertion():
    w = WorkingSet(S(workspace=S(root="/work")))
    w.revision_seen("rev")
    observe(
        w,
        'FAIL: test_debit\n  File "/work/check.py", line 20, in test_debit\n    self.assertEqual(wallet.total(), 5)\nAssertionError: 0 != 5\nRan 1 test\nFAILED (failures=1)',
        "rev",
    )
    task = "Keep the API. Debit reduces the wallet total."
    assert not w.assertion_hint("M\0check.py\0", task)
    assert not w.assertion_hint("A\0other/check.py\0", task)
    hint = w.assertion_hint("A\0check.py\0", task)
    assert "Debit reduces" in hint and "assertEqual" in hint
    observe(w, "Ran 1 test\nOK", "rev")
    assert not w.assertion_hint("A\0check.py\0", task)


def test_pytest_trace_links_until_revision_changes():
    w = WorkingSet(S())
    w.revision_seen("rev")
    observe(
        w,
        ">    assert result == 2\nE    AssertionError: 1 != 2\n\nsub/check.py:22: AssertionError\nFAILED sub/check.py::test_it\n1 failed",
        "rev",
    )
    assert "assert result" in w.assertion_hint("A\0sub/check.py\0", "")
    w.revision_seen("edited")
    assert not w.assertion_hint("A\0sub/check.py\0", "")


def test_nested_tool_locations_survive_exit_status_assertions():
    from kaos.harness.incremental import failure_context

    lines = [
        "E   AssertionError: exit 1",
        "test_runner.py:76: AssertionError",
        "src/view.ts:42:8: unused import Widget",
        "src/view.ts:56: unused function render",
        "FAILED tests/test_runner.py::test_ui",
    ]
    assert "unused" in failure_context(["run.py::test_app src/app.rs:8: unused name"])
    cause = failure_context(lines)
    assert "Widget" in cause and "render" in cause and "AssertionError" not in cause
    assert (
        len(failure_context(lines + [f"module.ts:{i}: error " + "x" * 300 for i in range(80)]))
        <= 420
    )
    assert "ValueError" in failure_context(lines + ["ValueError: missing data"])


def test_collection_update_must_be_distinguished_from_observed_state():
    from kaos.harness.efficiency import state_gaps

    source = """class Pool:
    def start(self, key):
        self.live.add(key)
    def resume(self, key):
        self.restarted.append(key)
    def load(self):
        return len(self.live)
"""
    assert list(state_gaps(source, ["load"])) == [("Pool", "resume", "restarted", "load", "live")]
    assert not list(state_gaps(source, ["unrelated"]))
    for usage in [
        "return list(self.restarted)",
        "return key in self.restarted",
        "return self.restarted.pop()",
    ]:
        assert not list(state_gaps(source + "    def inspect(self,key): " + usage, ["load"]))


async def test_balanced_recovery_in_native_turn_does_not_run_extra_reads(afs, repo, monkeypatch):
    paths = ["deployment.ini", *[f"other{i}.txt" for i in range(6)]]
    for i, path in enumerate(paths):
        (repo / path).write_text("east_port=4356" if not i else f"unrelated {i}")
    s, r = setup(
        afs,
        repo,
        [reply(calls=[("read_file", dict(path=path))]) for path in paths] + [reply("done")],
    )
    calls = []
    read = s.workspace.read_text

    def counted(path):
        calls.append(path)
        return read(path)

    monkeypatch.setattr(s.workspace, "read_text", counted)
    async with s:
        result = await s.prompt(
            "Locate the east port in deployment.ini",
            delivery_plan=Delivery(milestones=True, calls=9, retention="balanced"),
        )
        assert result.tool_calls == len(paths) and calls == paths
        assert any("east_port=4356" in m["content"] for m in r.seen[-1] if m["role"] == "tool")
        assert len([m for m in s.backend.conversation if m["role"] == "tool"]) == len(paths)


def test_only_host_recovery_reminder_can_extend_the_pinned_prefix():
    task = dict(role="user", content="implement stream support")
    reminder = dict(role="user", content="resume the request")
    tracker = S(
        open_steps=lambda: "",
        footprint="",
        restart=(task, object(), reminder),
        plan=Delivery(milestones=True, retention="balanced"),
    )
    messages = [task, reminder]
    for i in range(24):
        messages.extend(
            [
                dict(
                    role="assistant",
                    tool_calls=[dict(id=str(i), function=dict(name="bash", arguments="{}"))],
                ),
                dict(role="tool", content="log " * 800, tool_call_id=str(i)),
            ]
        )
    before = json.dumps(messages)
    work = WorkingSet(S())
    view = work.view(messages, task, tracker, 32768)
    assert view[0] is task and view[1] is reminder
    assert [m["tool_call_id"] for m in view if m["role"] == "tool"] == ["22", "23"]
    assert json.dumps(messages) == before
    for other in ([task, dict(reminder), *messages[2:]], [*messages, dict(reminder)]):
        assert work.view(other, task, tracker, 32768) is other


async def test_checked_commit_stays_visible_until_dirty(afs, repo):
    from kaos.harness.incremental import Verification

    s, r = setup(
        afs,
        repo,
        [
            shell("echo two > a.txt"),
            shell("git -c user.name=t -c user.email=t@t commit -qam change"),
            *[shell("cat a.txt") for _ in range(3)],
            shell("echo pending > extra.txt"),
            reply("done"),
        ],
    )
    async with s:
        result = await s.prompt(
            "replace and commit all changes",
            delivery_plan=Delivery(milestones=True, track_head=True, calls=16, retention="compact"),
            verification=Verification("test -s a.txt", require_commit=True, attempts=12),
        )
    for i in (2, 3, 4, 5):
        assert "Commit exists and Git is clean" in str(r.seen[i])
        assert "read_file" in r.offers[i]
    assert "Commit exists and Git is clean" not in str(r.seen[6])
    assert result.stop_reason == "check_failed"
