# ruff: noqa: F401,F811
from types import SimpleNamespace
import pytest
from kaos.harness.reviewer import ReadProgress, Ledger, CORE, menu, PROMPT
from kaos.harness.incremental import Verification
from tests.test_review_context import setup, read, delegate
from tests.test_harness_session import ScriptedRouter, _kaos_home, afs, repo, reply, ws


def call(name="read_file", **params):
    return SimpleNamespace(name=name, input=params or {"path": "a.txt"})


def test_optional_inspection():
    tools = [{"function": {"name": name}} for name in ("diagnostics", "git_commit", "read_file")]
    assert menu(tools, "use diagnostics") == [tools[0], tools[2]]
    assert menu(tools, "") == [tools[2]]


def test_pages_revisions_errors_and_batches(repo):
    r = ReadProgress()
    with ws(repo) as w:

        def batch(*chunks, ok=True):
            for chunk in chunks:
                r.add(w, call(), ok, chunk)
            return r.finish(len(chunks))

        assert not batch("  1\ta\n  2\tb")
        assert not batch("  2\tb\n  3\tc")
        assert not batch("  1\ta", "  2\tb")
        assert batch("  1\ta\n  2\tb")
        assert not batch("  3\tc")
        assert not batch("  3\tC")
        assert not batch("  3\tC")
        (repo / "a.txt").write_text("a\nb\nC\nd\n")
        assert not batch("  3\tC")
        assert not batch("  3\tC")
        assert not batch("  3\tC", ok=False)
        assert not batch("  3\tC")
        assert batch("  3\tC")
        assert not batch("\n".join(f"{i}\th" for i in range(5000)))
        assert len(r.seen) == 4096


def test_search_semantics():
    r = ReadProgress()

    def observe(pattern, output="a", ok=True):
        r.add(None, call("grep", pattern=pattern), ok, output)
        return r.finish(1)

    assert not any([observe("a"), observe("a"), observe("b"), observe("b"), observe("b", "ab")])
    assert not observe("b", "ab")
    assert observe("b", "ab")
    for _ in range(4):
        r.add(None, call("bash", command="cat missing"), True, "[exit code 1]")
        assert not r.finish(1)


def test_stale_pass_and_independent_failures():
    a, b = ("tree", "head"), ("other", "head")
    book = Ledger()
    book.current = a
    book.check("secret", "", a, 1, "error")
    book.check("different", "", a, 0, "")
    book.record(call(), "  3\ta\n  4\tb")
    facts = book.render(a)
    assert "secret" not in facts and "unresolved" in facts and "read 3-4" in facts
    assert "a.txt" not in book.render(a, handoff=True)
    assert not book.render(b)
    book.current = b
    assert "passed" not in book.render(b) and "prior unresolved" in book.render(b)
    book.check("secret", "", b, None, "interrupted")
    assert "prior unresolved" in book.render(b)
    book.check("secret", "", b, 0, "")
    assert "unresolved" not in book.render(b)
    book.check("negative", "expected", b, 1, "")
    assert "reproduced" in book.render(b)


@pytest.mark.parametrize(
    "flags",
    [
        (),
        ("minimal_review_tools",),
        ("review_progress",),
        ("coding_ledger",),
        ("minimal_review_tools", "review_progress", "coding_ledger"),
    ],
)
async def test_independent_and_combined(afs, repo, flags):
    class Record(ScriptedRouter):
        menus = []

        async def route(self, agent_id, messages, tools, config):
            self.menus.append({t["function"]["name"] for t in tools})
            return await super().route(agent_id, messages, tools, config)

    (repo / "a.txt").write_text("a\nb\nc\n")
    r = Record(
        [
            reply(calls=[delegate()]),
            read(),
            read(offset=2),
            read(limit=2),
            reply(calls=[("write_file", {"path": "a.txt", "content": "bad"})]),
            reply("reviewed"),
            reply("done"),
        ]
    )
    async with setup(afs, repo, r) as s:
        await s.prompt("inspect", verification=Verification("true", **dict.fromkeys(flags, True)))
    assert (repo / "a.txt").read_text() == "a\nb\nc\n"
    assert "write_file" in r.menus[0]
    assert (r.menus[1] == CORE) == ("minimal_review_tools" in flags)
    assert (PROMPT in str(r.seen[4])) == ("review_progress" in flags)
    assert ("here passed" in str(r.seen[1])) == ("coding_ledger" in flags)
    assert "Host observations" not in str(r.seen[-1])


async def test_changed_checkout_and_compaction(afs, repo):
    r = ScriptedRouter(
        [read(), reply(calls=[("write_file", dict(path="a.txt", content="new"))]), reply("done")]
    )
    async with setup(afs, repo, r) as s:
        await s.prompt(
            "inspect", verification=Verification("! grep -q new a.txt", coding_ledger=True)
        )
        book = s._incremental.ledger
        s.backend.conversation.clear()
        facts = book.render(book.current)
        assert "a.txt changed" in facts and "unresolved" in facts
        (repo / "b.txt").write_text("changed")
        assert not await book.handoff(s)


async def test_real_compaction_does_not_promote_a_claim(afs, repo):
    (repo / "a.txt").write_text("original\n" * 450)

    class CompactOnce(ScriptedRouter):
        async def route(self, agent_id, messages, tools, config):
            if not tools and "handover notes" in messages[0]["content"]:
                s.backend.COMPACT_AT = 1
                return reply("All checks passed.")
            if len(self.seen) == 1:
                s.backend.COMPACT_AT = 0
            return await super().route(agent_id, messages, tools, config)

    r = CompactOnce(
        [read(), reply(calls=[("write_file", dict(path="a.txt", content="new"))]), reply("done")]
    )
    async with setup(afs, repo, r) as s:
        await s.prompt(
            "inspect", verification=Verification("! grep -q new a.txt", coding_ledger=True)
        )
        last = str(r.seen[-1])
        assert "All checks passed." in last
        assert "Host observations" in last and "here unresolved exit=1" in last
        assert not s._incremental.ok
        assert "Host observations" not in str(s.backend.conversation)
