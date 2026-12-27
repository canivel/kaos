# ruff: noqa: F811
import pytest
from kaos.harness.incremental import Verification
from tests.test_delivery import setup, shell, reply, _kaos_home, afs, repo  # noqa:F401


@pytest.fixture
def posix_shell(monkeypatch):
    # These fixtures use brace groups, /dev/null and POSIX if/then syntax.
    monkeypatch.setenv("KAOS_SHELL", "bash")


def recipe(**kw):
    return Verification(
        "test -s a.txt", "grep -q two a.txt || { echo MISSING; exit 1; }", "MISSING", **kw
    )


async def test_red_green_then_stale(afs, repo):
    s, r = setup(afs, repo, [shell("echo two > a.txt"), shell("echo three > a.txt"), reply("done")])
    async with s:
        res = await s.prompt("replace one", verification=recipe())
        assert res.stop_reason == "check_failed"
        assert "Failure reproduced" in str(r.seen[0])
        assert "Checks passed" in str(r.seen[1])
        assert "MISSING" in res.text


async def test_clean_commit_reverified(afs, repo):
    s, r = setup(
        afs,
        repo,
        [
            shell("echo two > a.txt"),
            shell("git -c user.name=t -c user.email=t@t commit -qam change"),
            reply("done"),
        ],
    )
    async with s:
        res = await s.prompt("replace and commit", verification=recipe(require_commit=True))
        assert "clean commit still missing" in str(r.seen[1])
        assert res.stop_reason == "end_turn" and s._incremental.ok
        assert s._incremental.remaining == 0


async def test_red_must_be_real(afs, repo):
    s, r = setup(afs, repo, [shell("echo two > a.txt"), reply("finished")])
    async with s:
        res = await s.prompt(
            "replace", verification=Verification("true", "echo WRONG;exit 1", "MISSING")
        )
        assert res.stop_reason == "check_failed"
        assert "not reproduced" in res.text


async def test_baseline_noise_exposes_new_diagnostic(afs, repo):
    s, r = setup(afs, repo, [shell("echo two > a.txt"), reply("done")])
    async with s:
        res = await s.prompt(
            "replace", verification=Verification("echo old; grep -q two a.txt && echo NEW; exit 1")
        )
        assert "NEW" in str(r.seen[-1][-1]) and "old" not in str(r.seen[-1][-1])
        assert res.stop_reason == "check_failed"


async def test_do_not_claim_missing_delivery(afs, repo):
    s, r = setup(afs, repo, [shell("echo two > a.txt"), reply("done")])
    async with s:
        res = await s.prompt("edit", verification=recipe(require_commit=True))
        assert res.stop_reason == "check_failed"
        assert s._incremental.remaining == 1


async def test_denial_cannot_run_check(afs, repo):
    s, r = setup(afs, repo, [reply("blocked")])
    async with s:

        async def deny(*a, **k):
            return False

        s._decide = deny
        res = await s.prompt("check", verification=Verification("touch denied"))
        assert res.stop_reason == "check_failed" and not (repo / "denied").exists()


@pytest.mark.parametrize("suite", ["echo 'no tests ran'", "touch changed", "missing_kaos_binary"])
async def test_invalid_checks(afs, repo, suite):
    s, r = setup(afs, repo, [shell("echo two > a.txt"), reply("done")])
    async with s:
        res = await s.prompt("change", verification=Verification(suite))
        assert res.stop_reason == "check_failed"


@pytest.mark.parametrize(
    "method,args",
    [
        ("git_commit", dict(message="bad")),
        ("bash", dict(command="git -c user.name=t -c user.email=t@t commit -qam bad")),
    ],
)
async def test_regression_prevents_commit_in_same_batch(afs, repo, method, args):
    from kaos.harness.delivery import _head

    before = _head(repo)
    s, r = setup(
        afs,
        repo,
        [
            reply(calls=[("write_file", dict(path="a.txt", content="bad")), (method, args)]),
            reply("stop"),
        ],
    )
    async with s:
        result = await s.prompt("change", verification=recipe(require_commit=True))
        assert "Commit held" in str(r.seen[-1])
        assert result.stop_reason == "check_failed" and _head(repo) == before
        assert (repo / "a.txt").read_text() == "bad"


async def test_delivery_recovers_stalled_edit_with_visible_behavior_failure(afs, repo):
    from kaos.harness.delivery import Delivery, _head
    import subprocess
    import sys

    # A valid implementation that gets the wrong answer. The behavior test
    # must catch it before the commit, even though the fast check passes.
    (repo / "prices.py").write_text("def fee(n): return n\n")
    (repo / "verify.py").write_text(
        "from prices import fee\nassert fee(9) == 12, 'price mismatch'\n"
    )
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    for key, value in [("user.name", "Test"), ("user.email", "test@example.invalid")]:
        subprocess.run(["git", "config", key, value], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "original"], cwd=repo, check=True)
    start = _head(repo)

    def write(n):
        return reply(
            calls=[("write_file", {"path": "prices.py", "content": f"def fee(n): return n+{n}\n"})]
        )

    commit = reply(calls=[("git_commit", {"message": "Add fee", "paths": ["prices.py"]})])
    s, r = setup(
        afs,
        repo,
        [
            write(2),
            commit,
            *[shell("cat prices.py") for _ in range(4)],
            write(3),
            commit,
            reply("verified"),
        ],
    )
    async with s:
        result = await s.prompt(
            "Add a fixed fee of three and commit changes.",
            delivery_plan=Delivery(track_head=True),
            verification=Verification(
                "test -s prices.py",
                project_tests="python -B verify.py",
                attempts=10,
                require_commit=True,
            ),
        )
        assert "Commit held" in str(r.seen[2])
        fresh = r.seen[6]
        assert "price mismatch" in str(fresh)
        assert "Add a fixed fee" in str(fresh)
        assert "cat prices.py" not in str(fresh)
        assert "cat prices.py" in str(s.backend.conversation)
        assert result.stop_reason == "end_turn" and s._incremental.ok
        assert _head(repo) != start
        assert subprocess.check_output(["git", "rev-parse", "HEAD^"], cwd=repo).strip() == start
        subprocess.run([sys.executable, "-B", "verify.py"], cwd=repo, check=True)


async def test_delivery_loop_recovery_is_not_unbounded(afs, repo):
    from kaos.harness.delivery import Delivery

    s, r = setup(afs, repo, [shell("echo two > a.txt"), *[shell("cat a.txt") for _ in range(8)]])
    async with s:
        result = await s.prompt(
            "Change and commit",
            verification=recipe(require_commit=True),
            delivery_plan=Delivery(track_head=True),
        )
        assert result.stop_reason == "tool_loop"
        assert len(r.seen) == 9


@pytest.mark.parametrize("command", ["false", "touch unexpected", "echo 'no tests ran'"])
async def test_project_suite_blocks_invalid_delivery(afs, repo, command):
    s, r = setup(afs, repo, [shell("echo two > a.txt"), reply("done")])
    async with s:
        result = await s.prompt("Change", verification=recipe(project_tests=command))
        assert result.stop_reason == "check_failed"
        assert not s._incremental.ok


async def test_project_command_permission_denial_is_final(afs, repo):
    s, _ = setup(afs, repo, [shell("echo two > a.txt"), reply("done")])
    async with s:
        decide = s._decide

        async def permission(title, kind, detail, **kw):
            if detail.get("command") == "touch refused":
                return False
            return await decide(title, kind, detail, **kw)

        s._decide = permission
        result = await s.prompt("Change", verification=recipe(project_tests="touch refused"))
        assert result.stop_reason == "check_failed"
        assert not (repo / "refused").exists()


@pytest.mark.parametrize("baseline", [True, False])
async def test_discover_real_project_checks_only_on_healthy_baseline(afs, repo, baseline):
    import shutil

    if not shutil.which("make"):
        pytest.skip("make unavailable")
    target = "grep -q one a.txt" if baseline else "false"
    (repo / "Makefile").write_text("test:\n\t" + target + "\n")
    session, _ = setup(afs, repo, [shell("echo two > a.txt"), reply("done")])
    async with session:
        result = await session.prompt(
            "Change data", verification=Verification("test -s a.txt", discover_tests=True)
        )
        if baseline:
            assert result.stop_reason == "check_failed"
            assert session._incremental.project_tests == "make test"
        else:
            assert not session._incremental.project_tests
            assert "unavailable" in session._incremental.discovery_note


@pytest.mark.usefixtures("posix_shell")
async def test_long_progress_output_keeps_failure_identity(afs, repo):
    s, r = setup(afs, repo, [shell("echo two > a.txt"), reply("stop")])
    command = "grep -q one a.txt || { echo " + "." * 500 + "; echo FAILED test_tax; exit 1; }"
    async with s:
        result = await s.prompt("change", verification=Verification(command))
        assert result.stop_reason == "check_failed"
        assert "FAILED test_tax" in result.text


async def test_reordered_scan_after_compaction_restores_task_and_verifies_repair(afs, repo):
    from kaos.harness.delivery import Delivery

    # The first edit is valid text but breaks an existing behavior. No
    # change to the project test or fixture is needed for the repair.
    task = "Make the export uppercase and keep the first row."
    (repo / "report.txt").write_text("header\n")
    responses = [shell("echo WRONG > report.txt")]
    for i in range(12):
        (repo / f"sample{i}").write_text(f"{i} " * 350)
        responses.append(shell(f"cat sample{i}"))
    responses += [shell(f"cat sample{i}") for i in [7, 2, 5, 1]]
    responses += [shell("echo HEADER > report.txt"), reply("repaired")]
    s, router = setup(afs, repo, responses)
    backend = s.backend
    original = router.route
    compacted = False

    async def route(agent_id, messages, tools, config):
        nonlocal compacted
        if not tools:
            compacted = True
            backend.COMPACT_AT = 100
            return reply("An export file was edited.")
        if len(router.seen) == 9:
            backend.COMPACT_AT = 0
        return await original(agent_id, messages, tools, config)

    router.route = route
    suite = (
        "grep -qi '^header$' report.txt || { "
        "echo 'E       AssertionError: missing header'; "
        "echo 'FAILED checks/export::first_row - details'; exit 1; }"
    )
    async with s:
        result = await s.prompt(
            task,
            delivery_plan=Delivery(),
            verification=Verification("test -s report.txt", project_tests=suite, attempts=5),
        )
        assert compacted
        view = router.seen[-2]
        assert sum(m.get("content") == task for m in view) == 1
        assert "checks/export::first_row" in str(view) and "missing header" in str(view)
        assert "cat sample1" not in str(view)
        assert result.stop_reason == "end_turn" and s._incremental.ok
        assert (repo / "report.txt").read_text() == "HEADER\n"


@pytest.mark.usefixtures("posix_shell")
async def test_failure_names_survive_oversized_assertions(afs, repo):
    s, router = setup(afs, repo, [shell("echo two > a.txt"), reply("blocked")])
    suite = (
        "grep -q one a.txt || { echo 'E       AssertionError: "
        + "x" * 800
        + "'; echo 'FAILED suite/test_invoice::rounding - details'; "
        "echo '1 failed, 42 passed in 1.1s'; exit 1; }"
    )
    async with s:
        result = await s.prompt("change", verification=Verification(suite))
        assert result.stop_reason == "check_failed"
        note = router.seen[-1][-1]["content"]
        assert "suite/test_invoice::rounding" in note and "1 failed, 42 passed" in note
        assert "AssertionError" in note and len(note) < 800


def test_short_runtime_cause_includes_innermost_frame():
    from kaos.harness.incremental import failure_context

    assert (
        failure_context(
            [
                "E   AssertionError: " + "a" * 700,
                'File "main.py", line 80',
                'File "report.py", line 15',
                "E    TypeError: expected a label",
            ]
        )
        == 'File "report.py", line 15\nTypeError: expected a label'
    )
    assert "worker.ts:15" in failure_context(["at worker.ts:15", "TypeError: not callable"])


@pytest.mark.usefixtures("posix_shell")
async def test_known_project_regression_rechecked_after_intermediate_bad_edit(afs, repo):
    from kaos.harness.delivery import Delivery

    s, router = setup(
        afs,
        repo,
        [
            shell("echo bad > a.txt"),
            reply(calls=[("git_commit", {"message": "premature", "paths": ["a.txt"]})]),
            shell("echo syntax > a.txt"),
            shell("echo still-bad > a.txt"),
            shell("echo two > a.txt"),
            reply("ready"),
        ],
    )
    async with s:
        await s.prompt(
            "Write two and commit changes.",
            delivery_plan=Delivery(track_head=True),
            verification=Verification(
                "! grep -q syntax a.txt",
                attempts=8,
                project_tests="grep -q two a.txt || { echo BROKEN; exit 1; }",
                require_commit=True,
            ),
        )
        assert "BROKEN" in router.seen[2][-1]["content"]
        assert "BROKEN" in router.seen[4][-1]["content"]
        assert "Project checks now pass" in router.seen[5][-1]["content"]
        assert not s._incremental.ok  # still needs an explicit commit


async def test_mixed_changes_check_original_behavior_before_delivery(afs, repo):
    import shutil
    from kaos.harness.delivery import Delivery

    if not shutil.which("make"):
        pytest.skip("make unavailable")
    (repo / "Makefile").write_text(
        "test:\n\t@grep -q one a.txt || { echo DEFAULT_BROKEN; exit 1; }\n"
    )
    session, router = setup(
        afs,
        repo,
        [
            reply(calls=[("todo_write", {"items": ["Add alternate format", "Verify default"]})]),
            shell("echo alternate > format.txt"),
            shell("echo alternate > a.txt"),
            shell("echo 'one alternate' > a.txt"),
            shell("echo second >> format.txt"),
            reply("done"),
        ],
    )
    async with session:
        result = await session.prompt(
            "Support alternate format.",
            delivery_plan=Delivery(milestones=True),
            verification=Verification("test -s a.txt", attempts=8, discover_tests=True),
        )
        assert "DEFAULT_BROKEN" not in str(router.seen[2][-1])
        assert "DEFAULT_BROKEN" in str(router.seen[3][-1])
        assert "Project checks now pass" in str(router.seen[4][-1])
        assert "Project checks now pass" not in str(router.seen[5][-1])
        assert result.stop_reason == "end_turn" and session._incremental.ok


async def test_commit_turn_avoids_import_debris_and_restores_environment(afs, repo, monkeypatch):
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)
    (repo / "render.py").write_text("def title(): return 'title'\n")
    run = '''python -c "import render; assert render.title() == 'title'"'''
    s, _ = setup(
        afs,
        repo,
        [
            shell("echo two > a.txt"),
            shell(run),
            shell("git -c user.name=t -c user.email=t@t commit -qam change"),
            reply("done"),
            shell(run),
            reply("ordinary"),
        ],
    )
    # Commit the fixture so any subsequent untracked file is a real failure.
    import subprocess

    subprocess.run(["git", "add", "render.py"], cwd=repo, check=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "fixture"],
        cwd=repo,
        check=True,
    )
    async with s:
        result = await s.prompt(
            "commit", verification=recipe(require_commit=True, project_tests=run)
        )
        assert result.stop_reason == "end_turn" and s._incremental.ok
        assert not (repo / "__pycache__").exists()
        await s.prompt("ordinary")
        assert list((repo / "__pycache__").glob("render.*.pyc"))


@pytest.mark.parametrize(
    "leftover", ["__pycache__/memo.pyc", "__pycache__/source.py", "work.db", "notes.txt"]
)
async def test_after_commit_untracked_files_still_block_delivery(afs, repo, leftover):
    s, _ = setup(
        afs,
        repo,
        [
            shell("echo two > a.txt"),
            shell("git -c user.name=t -c user.email=t@t commit -qam change"),
            shell(f"mkdir -p __pycache__ && echo keep > {leftover}"),
            reply("done"),
        ],
    )
    async with s:
        result = await s.prompt("commit", verification=recipe(require_commit=True, attempts=6))
        assert result.stop_reason == "check_failed" and leftover in result.text
        assert (repo / leftover).read_text() == "keep\n"


async def test_resolved_untracked_change_is_rechecked(afs, repo):
    s, r = setup(
        afs,
        repo,
        [
            shell("echo two > a.txt"),
            shell("mkdir -p __pycache__ && echo keep > __pycache__/note"),
            shell("git -c user.name=t -c user.email=t@t commit -qam change"),
            shell("mv __pycache__/note ../preserved"),
            reply("done"),
        ],
    )
    async with s:
        result = await s.prompt("commit", verification=recipe(require_commit=True, attempts=4))
        assert result.stop_reason == "end_turn" and s._incremental.ok
        assert "__pycache__/note" in str(r.seen[3])
        assert (repo.parent / "preserved").read_text() == "keep\n"


async def test_index_only_change_cannot_reuse_cached_success(afs, repo):
    s, _ = setup(
        afs,
        repo,
        [
            shell("echo two > a.txt"),
            shell("git -c user.name=t -c user.email=t@t commit -qam change"),
            shell("git rm --cached a.txt"),
            reply("done"),
        ],
    )
    async with s:
        result = await s.prompt("commit", verification=recipe(require_commit=True))
        assert result.stop_reason == "check_failed" and "a.txt" in result.text
        assert (repo / "a.txt").read_text() == "two\n"


@pytest.mark.usefixtures("posix_shell")
async def test_untracked_output_from_final_project_check_blocks_commit_success(afs, repo):
    s, _ = setup(
        afs,
        repo,
        [
            shell("echo two > a.txt"),
            shell("git -c user.name=t -c user.email=t@t commit -qam change"),
            reply("done"),
        ],
    )
    async with s:
        result = await s.prompt(
            "commit",
            verification=recipe(
                require_commit=True,
                project_tests="if git rev-parse HEAD^ >/dev/null 2>&1; then echo keep > extra.db; fi",
            ),
        )
        assert result.stop_reason == "check_failed" and "extra.db" in result.text
        assert (repo / "extra.db").read_text() == "keep\n"
