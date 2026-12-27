# ruff: noqa: F811 -- pytest injects fixtures by name
import os
from types import SimpleNamespace

import pytest

from kaos.harness.delivery import Delivery, Tracker
from kaos.harness.session import NativeBackend, Permissions, Session
from tests.test_harness_session import ScriptedRouter, _kaos_home, afs, repo, reply, ws  # noqa: F401


class Capture(ScriptedRouter):
    def __init__(self, responses):
        super().__init__(responses)
        self.offers = []

    async def route(self, agent_id, messages, tools, config):
        self.offers.append({t["function"]["name"] for t in tools})
        return await super().route(agent_id, messages, tools, config)


def setup(afs, repo, responses, mode="auto"):
    router = Capture(responses)
    session = Session(
        afs, ws(repo), NativeBackend(router), permissions=Permissions(mode), learning=False
    )
    return session, router


def plan(control, **kw):
    return Delivery(frozenset({control}), **kw)


def shell(cmd):
    return reply(calls=[("bash", {"command": cmd})])


async def test_different_lookups_briefly_offer_edit_without_rewriting_chat(afs, repo):
    session, router = setup(
        afs,
        repo,
        [
            shell("ls"),
            shell("cat a.txt"),
            shell("wc a.txt"),
            reply(
                calls=[("edit_file", {"path": "a.txt", "old_string": "one", "new_string": "two"})]
            ),
            reply("changed"),
            reply("hello"),
        ],
    )
    async with session:
        result = await session.prompt("Change the value", delivery_plan=plan("investigation"))
        assert result.changed_files == ["a.txt"]
        assert router.offers[3] == {"edit_file", "write_file"}
        assert router.offers[2] == router.offers[4]
        assert "Repeated inspection" in router.seen[3][-1]["content"]
        assert "Repeated inspection" not in str(session.backend.conversation)
        await session.prompt("hello")
        assert router.offers[-1] == router.offers[0]
        assert session._delivery is None


async def test_repeat_earlier_than_normal_loop_guard(afs, repo):
    session, router = setup(
        afs, repo, [shell("cat a.txt"), shell("cat a.txt"), reply("Can't edit safely")]
    )
    async with session:
        await session.prompt("Change", delivery_plan=plan("investigation"))
        assert "Repeated inspection" in router.seen[-1][-1]["content"]
        assert (repo / "a.txt").read_text() == "one\n"


async def test_shell_changes_stop_investigation_pivot(afs, repo):
    session, router = setup(
        afs,
        repo,
        [shell("echo done > b"), shell("pwd"), shell("ls"), shell("cat b"), reply("done")],
    )
    async with session:
        await session.prompt("Create b", delivery_plan=plan("investigation"))
        assert "bash" in router.offers[-1]
        assert "Repeated inspection" not in str(router.seen)


async def test_missing_executable_then_chmod_then_real_commit(afs, repo):
    session, router = setup(
        afs,
        repo,
        [
            shell("echo ok > run.sh"),
            *([shell("chmod +x run.sh")] if os.name == "posix" else []),
            shell("git add run.sh && git -c user.name=t -c user.email=t@t commit -qm test"),
            reply("done"),
        ],
    )
    async with session:
        await session.prompt(
            "Build", delivery_plan=plan("deliverables", executables=("run.sh",), track_head=True)
        )
        assert "Missing or empty output: run.sh" in router.seen[0][-1]["content"]
        # Windows has no POSIX executable bit. Keep exercising the commit gate.
        assert ("not executable" in router.seen[1][-1]["content"]) == (os.name == "posix")
        assert "Git HEAD unchanged" in router.seen[1][-1]["content"]
        assert "Git HEAD unchanged" in router.seen[-2][-1]["content"]
        assert "not executable" not in router.seen[-2][-1]["content"]
        assert "Git HEAD unchanged" not in str(router.seen[-1])
        assert "Workspace changed" in router.seen[-1][-1]["content"]


async def test_focused_step_does_not_start_on_readonly_turn(afs, repo):
    session, router = setup(
        afs, repo, [shell("cat a.txt"), shell("cat a.txt"), reply("done")], "readonly"
    )
    async with session:
        await session.prompt("Review", delivery_plan=Delivery(calls=3))
        assert "Estimated requests" not in str(router.seen)
        assert "Repeated inspection" not in str(router.seen)


async def test_reserve_offers_one_edit_then_verification(afs, repo):
    session, router = setup(
        afs,
        repo,
        [
            shell("ls"),
            reply(calls=[("write_file", {"path": "b", "content": "ok"})]),
            shell("cat b"),
            reply("done"),
        ],
    )
    async with session:
        await session.prompt("Create b", delivery_plan=plan("reserve", calls=5))
        assert router.offers[1] == {"edit_file", "write_file"}
        assert "bash" in router.offers[2]
        assert "Verify the change" in router.seen[2][-1]["content"]
        assert "Estimated requests" not in str(session.backend.conversation)


def test_estimate_uses_turn_deltas_elapsed_and_remaining_ledger(monkeypatch):
    t = [25]
    monkeypatch.setattr("kaos.harness.delivery.time.monotonic", lambda: t[0])
    s = SimpleNamespace(usage_total=dict(calls=100, input=9100, output=425), ledger=None)
    tracker = Tracker(
        plan("reserve", calls=20, seconds=100, input_tokens=900, output_tokens=200), s
    )
    s.usage_total.update(calls=102, input=9400, output=475)
    assert tracker.remaining(21) == 4
    t[0] += 50
    assert tracker.remaining(21) == 2
    s.ledger = SimpleNamespace(limited=True, lines=lambda: [("day", "tokens", 790, 1000)])
    assert tracker.remaining(21) == 1
    s.ledger.lines = lambda: [("conversation", "calls", 5, 5)]
    assert tracker.remaining(21) == 0


@pytest.mark.parametrize(
    "path", ["../secret", "/etc/passwd", "x/../../y", "a\nb", "-o;run", "C:\\root", ""]
)
def test_output_paths_are_relative(path):
    with pytest.raises(ValueError):
        Delivery(files=(path,))


def test_parser_only_observes_requested_outputs():
    d = Delivery.from_request(
        "Read helpers.hpp. Create an executable tools/start.py and NOTES.md. Commit your work."
    )
    assert d.files == ("NOTES.md",) and d.executables == ("tools/start.py",)
    assert d.track_head
    assert Delivery.from_request("Read input.csv for context").files == ()


def test_permission_denial_pauses_even_urgent_advice():
    t = Tracker(Delivery(), SimpleNamespace(usage_total={}))
    t.observe([SimpleNamespace(name="write_file")], [{"content": "Error: not allowed: denied"}])
    assert t.prepare(1) == ("", False)
    assert t.offered(["original"], True) == ["original"]


def test_link_outside_workspace_is_never_suggested(repo, tmp_path):
    (repo / "report").symlink_to(tmp_path)
    t = Tracker(
        plan("deliverables", files=("report/info",)),
        SimpleNamespace(workspace=ws(repo), usage_total={}),
    )
    assert t.prepare(5) == ("", False)
    assert t.paused


def test_symbol_references_and_negated_files_are_not_delivery_targets():
    p = Delivery.from_request(
        "Compare first.run and second.run. Do not create debug.log. Generate stats.json."
    )
    assert p.files == ("stats.json",)


@pytest.mark.parametrize("control", ["investigation", "deliverables", "reserve"])
async def test_opt_in_preserves_ordinary_session_after_turn(afs, repo, control):
    s, r = setup(afs, repo, [reply("no edits"), reply("unchanged")])
    async with s:
        await s.prompt("Build file", delivery_plan=plan(control, calls=4))
        await s.prompt("Inspect only")
        assert r.seen[-1][-1]["content"] == "Inspect only"
        assert "bash" in r.offers[-1] and "glob" in r.offers[-1]


def test_failed_run_or_lookup_does_not_grant_permissions(repo):
    t = Tracker(plan("investigation"), SimpleNamespace(workspace=ws(repo), usage_total={}))
    for _ in range(4):
        t.observe(
            [SimpleNamespace(name="bash", input={"command": "python3 check.py"})],
            [{"content": "[exit code 1]"}],
        )
    assert t.prepare(5) == ("", False)
    assert t.offered([{"function": {"name": "read_file"}}], True) == [
        {"function": {"name": "read_file"}}
    ]


async def test_repeated_evidence_after_edit_prompts_verification_without_removing_tools(afs, repo):
    session, router = setup(
        afs,
        repo,
        [shell("echo done > b")]
        + [shell(f"cat {'./' * n}b") for n in range(6)]
        + [shell("test -f b"), reply("done")],
    )
    async with session:
        await session.prompt("Create b", delivery_plan=plan("investigation"))
        assert "same results" in router.seen[-2][-1]["content"]
        assert "same results" not in str(router.seen[-1])
        assert router.offers[-2] == router.offers[0]


async def test_pending_requested_commit_gets_one_delivery_step_after_repeated_reads(afs, repo):
    session, router = setup(
        afs,
        repo,
        [shell("echo done > b")]
        + [shell(f"cat {'./' * n}b") for n in range(6)]
        + [reply(calls=[("write_file", {"path": "b", "content": "updated"})]), reply("done")],
    )
    async with session:
        await session.prompt("Make and commit the change", delivery_plan=Delivery(track_head=True))
        assert router.offers[-2] == {"git_commit", "edit_file", "write_file"}
        assert "explicit paths" in router.seen[-2][-1]["content"]
        assert router.offers[-1] == router.offers[0]
        assert (repo / "b").read_text() == "updated"
        assert "Git HEAD unchanged" in router.seen[-2][-1]["content"]


@pytest.mark.parametrize(
    "request_text",
    [
        "Do not commit the changes",
        "Never commit everything",
        "Don't commit changes",
        "Avoid committing changes",
    ],
)
def test_no_commit_request_never_triggers_commit_recovery(request_text):
    assert not Delivery.from_request(request_text).track_head


@pytest.mark.parametrize("shift,stalled", [(2, True), (25, False)])
def test_distinguish_overlapping_ranges_from_new_evidence(repo, shift, stalled):
    workspace = ws(repo)
    trackers = Tracker(
        plan("investigation"),
        SimpleNamespace(
            workspace=workspace, usage_total={}, _turn_snapshot=workspace.snapshot("before")
        ),
    )
    (repo / "a.txt").write_text("changed")
    for i in range(6):
        start = i * shift
        output = "\n".join(f"meaningful content for row {n}" for n in range(start, start + 20))
        trackers.observe(
            [SimpleNamespace(name="bash", input={"command": f"sed -n '{start},+20p' file"})],
            [{"content": output}],
        )
    trackers.prepare(20)
    assert trackers.stalled == stalled


async def test_multistep_delivery_checks_connection_without_claiming_success(afs, repo):
    import subprocess
    import sys

    (repo / "app.py").write_text("print('raw')\n")
    task = "Implement these features.\n" + "\n".join(
        "- " + x * 10
        for x in ["Normalize pasted labels. ", "Use that in the CLI. ", "Check output. "]
    )
    todo = reply(calls=[("todo_write", {"items": ["Normalize", "Connect the CLI", "Verify"]})])
    session, router = setup(
        afs,
        repo,
        [
            todo,
            shell("echo 'def label(s): return s.strip().upper()' > fmt.py"),
            shell("cat app.py"),
            shell("""echo 'from fmt import label; print(label(" abc "))' > app.py"""),
            reply("finished"),
            reply("independent turn"),
        ],
    )
    async with session:
        result = await session.prompt(task, delivery_plan=Delivery.from_request(task))
        assert result.stop_reason == "end_turn"
        assert router.offers[0] == {"todo_write"}
        assert "read_file" in router.offers[1]
        notes = [v[-1]["content"] for v in router.seen]
        assert "Only new files" in notes[2] and "Connect the CLI" in notes[2]
        assert sum("Only new files" in n for n in notes) == 1
        assert "app.py" in notes[4] and "fmt.py" in notes[4]
        assert subprocess.check_output([sys.executable, "-B", "app.py"], cwd=repo, text=True) == "ABC\n"
        await session.prompt(task, delivery_plan=Delivery.from_request(task, calls=4))
        assert "Connect the CLI" not in router.seen[-1][-1]["content"]
        assert router.offers[-1] != {"todo_write"}


async def test_standalone_outputs_never_require_existing_file_edits(afs, repo):
    task = "Create index.html and chart.css and data.csv"
    session, router = setup(
        afs,
        repo,
        [
            reply(calls=[("todo_write", {"items": ["Produce dashboard"]})]),
            shell("echo hello > index.html; echo body > chart.css; echo price > data.csv"),
            reply("done"),
        ],
    )
    async with session:
        result = await session.prompt(task, delivery_plan=Delivery.from_request(task))
        assert result.stop_reason == "end_turn"
        assert "Standalone additions are fine" in router.seen[-1][-1]["content"]
        assert (repo / "a.txt").read_text() == "one\n"
        assert sorted(result.changed_files) == ["chart.css", "data.csv", "index.html"]


def test_rescan_requires_replayed_inputs_and_outputs(repo):
    workspace = ws(repo)
    tracker = Tracker(
        plan("investigation"),
        SimpleNamespace(
            workspace=workspace, usage_total={}, _turn_snapshot=workspace.snapshot("before")
        ),
    )

    def read(i, output):
        tracker.observe(
            [SimpleNamespace(name="read_file", input={"path": str(i)})], [{"content": output}]
        )

    for i in range(12):
        read(i, "same")
    tracker.prepare(50)
    assert not tracker.rescanning
    for i in range(12):
        read(i, f"changed {i}")
    tracker.prepare(30)
    assert not tracker.rescanning
    for i in [8, 1, 7, 4]:
        read(i, f"changed {i}")
    tracker.prepare(20)
    assert tracker.rescanning


@pytest.mark.parametrize(
    "body,expected",
    [
        ("def send(): dispatch()", True),
        ("def send() -> str: dispatch()", True),
        ("def send(): return dispatch()", False),
        ("def send() -> None: dispatch()", False),
        ("def send():\n    def nested(): dispatch()", False),
        ("def send(): yield dispatch()", False),
        ("def other(): dispatch()", False),
    ],
)
def test_optional_discarded_result_advice(body, expected):
    from kaos.harness.delivery import discarded_results

    source = "def dispatch(): return 'receipt'\n" + body
    assert bool(list(discarded_results(source, ["send"]))) is expected


async def test_result_hint_is_advisory_and_stays_out_of_transcript(afs, repo):
    text = "Make publish() return the notification identifier."
    code = "class Feed:\n    def publish(self): self.emit()\n    def emit(self): return 8\n"
    write = reply(calls=[("write_file", {"path": "feed.py", "content": code})])
    s, r = setup(afs, repo, [write, shell("cat feed.py"), reply("done")])
    async with s:
        result = await s.prompt(text, delivery_plan=Delivery.from_request(text))
        assert "publish() discards the result of emit()" in str(r.seen[1])
        assert "discards the result" not in str(r.seen[2])
        assert "discards the result" not in str(s.backend.conversation)
        assert result.stop_reason == "end_turn"
