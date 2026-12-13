"""Verify the paired-session protocol without credentials or model calls."""
import json

import pytest

from benchmarks.terminal_bench.dev import check_transfer as experiment
from kaos.harness.workspace import detect_sandbox
from tests.test_harness_harbor import ScriptedRouter, reply


def test_grader_checks_the_rest_of_the_project(tmp_path):
    template = b'{"name":"template"}'
    (tmp_path / "template.json").write_bytes(template)
    target = tmp_path / "lima.json"
    expected = {"name": "lima"}
    for invalid in ("", "[]", '{"name":"lima","extra":1}'):
        target.write_text(invalid)
        assert not experiment.grade(tmp_path, template, expected)
    target.write_text(json.dumps(expected))
    assert experiment.grade(tmp_path, template, expected)
    (tmp_path / "template.json").write_bytes(b"{}")
    assert not experiment.grade(tmp_path, template, expected)


@pytest.mark.asyncio
async def test_two_isolated_copies_with_one_active_check(tmp_path, monkeypatch, capsys):
    if detect_sandbox() == "none":
        pytest.skip("requires a workspace sandbox")
    monkeypatch.setenv("KAOS_HOME", str(tmp_path / "home"))

    def write(path, name, value):
        content = json.dumps(dict(name=name, retries=2, policy={"rounding": value}))
        return reply(calls=[("write_file", {"path": path, "content": content})])

    draft = write("lima.json", "lima", "half_up")
    sessions = iter([[write("policy.json", "template", "half_even"), reply("done")],
                     [draft, reply("done")],
                     [draft, reply("done"), write("lima.json", "lima", "half_even"), reply("done")]])

    def fake_router(config):
        router = ScriptedRouter(next(sessions))
        router.clients = {}
        return router

    monkeypatch.setattr(experiment.GEPARouter, "from_config", fake_router)
    await experiment.case(tmp_path, 0, *experiment.CASES[0])
    teacher, off, on = map(json.loads, capsys.readouterr().out.splitlines())
    assert teacher["passed"] and teacher["active"] == off["active"] == on["active"]
    assert off["template_sha256"] == on["template_sha256"]
    assert not off["passed"] and not off["hits"]
    assert on["passed"] and on["hits"] == on["fixed"] == 1
