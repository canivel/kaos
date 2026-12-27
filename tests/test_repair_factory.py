"""Controlled worker outputs. All Factory permissions and independent gates are real."""

import subprocess
import pytest
from kaos.harness.factory import Factory
from kaos.harness import acceptance_examples as examples
from kaos.harness.session import NativeBackend
from kaos.harness.workspace import detect_sandbox
from tests import test_factory as helpers
from tests.test_harness_session import ScriptedRouter, reply

setup = helpers.setup
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(detect_sandbox() == "none", reason="offline verifier required"),
]
CFG = {"harness": {"repair_recovery": "guard"}}


async def test_cross_session_lifecycle(setup, tmp_path):
    root, service, agents = setup
    service.config = CFG
    case = dict(file="resume.py", call="advance", args=[2, 3], expect=3)
    agents["a"] = helpers.Editor({"resume.py": "def advance(a,b): return max(a,b)\n"})
    cold = service.start(
        str(root),
        "Merge acknowledgments",
        [dict(model="a", task="Use latest offset", examples=[case])],
        helpers.VERIFY,
        "auto",
    )
    await service.wait(cold["id"])
    assert cold["state"] == "review", cold.get("error")
    assert not examples.library(service.afs, cold["scope"])
    await service.apply(cold["id"], "auto")
    assert len(examples.library(service.afs, cold["scope"])) == 1

    async def run(project, body):
        agents = {
            "another": helpers.Editor({"resume.py": body}),
            "peer": helpers.Editor({"view.py": "import json\n"}),
        }
        factory = Factory(service.afs, agents.__getitem__, CFG)
        combined = factory.start(
            str(project),
            "Refactor components",
            [dict(model=k, task="Update component " + k) for k in agents],
            helpers.VERIFY,
            "auto",
        )
        await factory.wait(combined["id"])
        assert all('"expect":' not in a.prompts[0] for a in agents.values())
        return combined

    bad = "def advance(a,b): return a+b+0\n"
    failed = await run(root, bad)
    assert failed["state"] == "failed" and failed["example_sources"][0]["source"] == "saved", (
        failed.get("error")
    )
    valid = await run(root, "def advance(a,b): return b if b>=a else a\n")
    assert valid["state"] == "review", valid.get("error")
    other = tmp_path / "elsewhere"
    other.mkdir()
    for file in root.glob("*.py"):
        (other / file.name).write_bytes(file.read_bytes())
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    independent = await run(other, bad)
    assert independent["state"] == "review" and not independent.get("saved_examples")
    examples.status(service.afs, cold["scope"], cold["id"], "retired")
    retired = await run(root, bad)
    assert retired["state"] == "review" and not retired.get("saved_examples")


async def test_worker_preserves_review_only_draft(setup):
    root, service, _ = setup
    service.config = CFG
    command = "python -B -m unittest discover"
    (root / "test_import.py").write_text(
        "import unittest,resume\nclass Test(unittest.TestCase):\n    def test_result(self): self.assertEqual(resume.advance(1,2),3)\n"
    )
    responses = []
    for i in range(5):
        responses.append(
            reply(
                calls=[
                    (
                        "write_file",
                        dict(
                            path="resume.py",
                            content=f"def advance(a,b): return {3 if i == 0 else 1} # revision {i}\n",
                        ),
                    )
                ]
            )
        )
        responses.append(reply(calls=[("bash", dict(command=command))]))
    router = ScriptedRouter(responses + [reply("done")])
    service.backend = lambda _: NativeBackend(router, model="local")
    job = service.start(
        str(root),
        "Revise offsets",
        [dict(task="Change offset behavior", model="x")],
        command,
        "off",
    )
    await service.wait(job["id"])
    assert job["state"] == "failed" and "repeated" in job["error"], job.get("error")
    assert not job["workers"][0].get("checkpoint")
    for title, rev in (("unfinished", 4), ("last_passing", 0)):
        saved = service.afs.get_state_or(job["id"], "factory.draft.1." + title)
        assert saved["review_only"] and f"revision {rev}" in saved["patch"]
    assert "revision" not in (root / "resume.py").read_text()
