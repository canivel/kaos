# ruff: noqa: F401,F811
import asyncio
import pytest
from kaos.harness.incremental import Verification
from kaos.harness.session import NativeBackend, Session, Permissions
from tests.test_harness_session import ScriptedRouter, _kaos_home, afs, repo, reply, ws


def read(path="a.txt", **args):
    return reply(calls=[("read_file", dict(path=path, **args))])


def delegate(name="a.txt"):
    return ("task", dict(description="assess", prompt=f"Check {name}."))


def setup(afs, repo, router):
    return Session(
        afs, ws(repo), NativeBackend(router), permissions=Permissions("auto"), learning=False
    )


def policy(enabled=True):
    return Verification("true", share_review_reads=enabled)


@pytest.mark.parametrize(
    "mode",
    ["valid", "disabled", "changed", "wrong", "partial", "alias", "large", "unrelated", "denied"],
)
async def test_read_sharing_requires_live_authorized_complete_file(afs, repo, mode):
    path = "alias.txt" if mode == "alias" else "a.txt"
    if mode == "alias":
        (repo / path).symlink_to(repo / "a.txt")
    (repo / "a.txt").write_text(
        "example @private.txt\nline2\n" + ("z" * 7000 if mode == "large" else "")
    )
    (repo / "private.txt").write_text("DONT_EXPAND")
    prompt = {"unrelated": "other", "wrong": "sub/a.txt"}.get(mode, path)

    class Control(ScriptedRouter):
        async def route(self, *args, **kwargs):
            if len(self.seen) == 1:
                if mode == "changed":
                    (repo / path).write_text("different")
                if mode == "denied":
                    s.permissions.extra_deny.append("read")
            return await super().route(*args, **kwargs)

    r = Control(
        [
            read(path, **({"limit": 1} if mode == "partial" else {})),
            reply(calls=[delegate(prompt)]),
            reply("reviewed"),
            reply("ok"),
        ]
    )
    s = setup(afs, repo, r)
    async with s:
        await s.prompt("inspect", verification=policy(mode != "disabled"))
    msg = r.seen[2][-1]["content"]
    assert "DONT_EXPAND" not in msg
    assert ("example @private.txt" in msg) == (mode == "valid")
    assert "Verified file reads" not in str(r.seen[-1])


async def test_two_concurrent_reviews_receive_only_the_requested_evidence(afs, repo):
    (repo / "b.txt").write_text("unrelated payload")
    (repo / "a.txt").write_text("first payload")
    waiting = asyncio.Event()

    class Both(ScriptedRouter):
        sessions = []

        async def route(self, agent_id, messages, **kw):
            if "You are a sub-agent." in messages[-1]["content"]:
                self.sessions.append(messages[-1]["content"])
                if len(self.sessions) == 2:
                    waiting.set()
                await asyncio.wait_for(waiting.wait(), 3)
                return reply("ok")
            return await super().route(agent_id, messages, **kw)

    r = Both([read(), read("b.txt"), reply(calls=[delegate(), delegate("b.txt")]), reply("done")])
    s = setup(afs, repo, r)
    async with s:
        await s.prompt("assess", verification=policy())
    assert len(r.sessions) == 2
    for t in r.sessions:
        assert ("first payload" in t) == ("Check a.txt." in t)
        assert ("unrelated payload" in t) == ("Check b.txt." in t)


async def test_new_turn_does_not_inherit_old_observations(afs, repo):
    r = ScriptedRouter(
        [read(), reply("done"), reply(calls=[delegate()]), reply("ok"), reply("done")]
    )
    async with setup(afs, repo, r) as s:
        await s.prompt("inspect", verification=policy())
        await s.prompt("delegate", verification=policy())
        assert "Verified file reads" not in str(r.seen[3])


async def test_denied_parallel_tasks_do_not_start(afs, repo):
    r = ScriptedRouter([reply(calls=[delegate(), delegate()]), reply("done")])
    async with setup(afs, repo, r) as s:
        original = s.permissions.decide

        async def deny_task(title, kind, detail=None, *, tool=None):
            if tool == "task":
                return False
            return await original(title, kind, detail, tool=tool)

        s.permissions.decide = deny_task
        await s.prompt("ask", verification=policy())
        assert len(r.seen) == 2
        assert afs.conn.execute("SELECT count(*) FROM harness_sessions").fetchone()[0] == 1


async def test_saved_project_denial_precedes_parallel_launch(afs, repo):
    r = ScriptedRouter([reply(calls=[delegate(), delegate()]), reply("done")])
    async with setup(afs, repo, r) as s:
        s.permissions.bind(s.scope)
        s.permissions.store.add(s.scope, "deny", "think:*")
        await s.prompt("ask", verification=policy())
        assert len(r.seen) == 2
        assert afs.conn.execute("SELECT count(*) FROM harness_sessions").fetchone()[0] == 1


@pytest.mark.parametrize("inspect", [False, True])
async def test_evidence_review_can_ask_for_normal_reads(afs, repo, inspect):
    class Menus(ScriptedRouter):
        menus = []

        async def route(self, agent_id, messages, tools, config):
            self.menus.append({t["function"]["name"] for t in tools})
            return await super().route(agent_id, messages, tools, config)

    steps = [read(), reply(calls=[delegate()])]
    if inspect:
        steps += [
            reply(calls=[("kaos_inspect_workspace", {"missing": "other module"})]),
            read("b.txt"),
            reply(calls=[("write_file", dict(path="x.txt", content="blocked"))]),
        ]
    steps += [reply("answer"), reply("ok")]
    (repo / "b.txt").write_text("other data")
    r = Menus(steps)
    async with setup(afs, repo, r) as s:
        await s.prompt(
            "evaluate",
            verification=Verification("true", share_review_reads=True, review_from_evidence=True),
        )
        assert r.menus[2] == {"kaos_inspect_workspace"}
        if inspect:
            assert "read_file" in r.menus[3] and "other module" in str(r.seen[3])
            assert "other data" in str(r.seen[4]) and not (repo / "x.txt").exists()
        assert "kaos_inspect_workspace" not in str(s.backend.conversation)
        assert any(x.get("content") == "answer" for x in r.seen[-1])


async def test_review_without_evidence_retains_full_tools(afs, repo):
    class Check(ScriptedRouter):
        async def route(self, agent_id, messages, tools, config):
            assert "read_file" in [t["function"]["name"] for t in tools]
            return await super().route(agent_id, messages, tools, config)

    r = Check([reply(calls=[delegate()]), reply("ok"), reply("done")])
    async with setup(afs, repo, r) as s:
        await s.prompt(
            "evaluate",
            verification=Verification("true", share_review_reads=True, review_from_evidence=True),
        )
