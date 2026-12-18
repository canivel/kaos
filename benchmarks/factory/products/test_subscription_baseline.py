"""No network, inference, or real accounts required."""

import json
import pytest
import subscription_baseline as base


def test_stays_on_native_subscription(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "untrusted")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://localhost.invalid")
    env = base.environment(tmp_path)
    assert not any("ANTHROPIC" in k for k in env)
    case = next(iter(base.TASKS.values()))
    args = base.command(case)
    assert args[args.index("--model") + 1] == "claude-opus-5-5"
    assert args[args.index("--max-turns") + 1] == "24"
    assert "--bare" not in args
    assert "--restricted" in args and "--strict-mcp-config" in args
    assert "--no-session-persistence" in args
    assert case.hidden not in args[-1]
    assert args[-1].startswith(case.goal)


@pytest.mark.parametrize(
    "method,usage,ok",
    [
        ("claude.ai", "currently using your subscription", True),
        ("api", "currently using your subscription", False),
        ("claude.ai", "currently using your subscription. 97% used", False),
        ("claude.ai", "using extra credits", False),
    ],
)
def test_native_gate(monkeypatch, tmp_path, method, usage, ok):
    def read(cmd, **kwargs):
        if "auth" in cmd:
            return json.dumps(dict(loggedIn=True, subscriptionType="max", authMethod=method))
        assert cmd[-1] == "/usage"
        return json.dumps(dict(num_turns=0, result=usage))

    monkeypatch.setattr(base.subprocess, "check_output", read)
    if ok:
        base.subscription(tmp_path)
    else:
        with pytest.raises(RuntimeError):
            base.subscription(tmp_path)


def test_empty_only_replay(tmp_path):
    from transfer_regrade import regrade
    from transfer_dec17 import CONTROLS

    key, case = next(iter(base.TASKS.items()))
    root = tmp_path.resolve() / "project"
    case.seed(root)
    for path, text in CONTROLS[key][0].items():
        (root / path).write_text(text)
    directory = root / "scratch" / "empty"
    directory.mkdir(parents=True)
    assert regrade(root.parent, case) == (True, ["scratch"])
    extra = directory / "empty"
    extra.touch()
    assert not regrade(root.parent, case)[0]
    extra.unlink()
    (root / "acceptance.py").write_text("assert True")
    assert not regrade(root.parent, case)[0]


def test_new_contracts_have_no_overlap_and_are_separate():
    from transfer_regrade import task_set

    assert task_set("transfer") is base.TASKS
    cases = task_set("decisions")
    assert len(cases) == 9 and set(cases).isdisjoint(base.TASKS)
    for case in cases.values():
        prompt = base.command(case)[-1]
        assert case.hidden not in prompt and prompt.startswith(case.goal)
    with pytest.raises(ValueError):
        task_set("unknown")
