"""Run only in an isolated development machine with disposable homes and no secrets."""
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
from urllib.request import urlopen

from gateway import serve
from tasks import fixture, install, TASKS

sys.path.insert(0, str(fixture))
import trial  # noqa: E402

install(trial)
HERE = Path(__file__).resolve().parent
RUN = Path(os.getenv("RUN", ".")).resolve()
LOCAL = "http://127.0.0.1:19519"
MODEL = os.environ.get("BENCH_MODEL", "qwen3-coder")
ARMS = ["kaos", "codex", "claude", "openhands", "opencode"]


def adapter(arm, root, home, prompt, verifier):
    env = dict(BENCH_MODEL=MODEL, PATH=os.environ["PATH"], HOME=str(home), PWD=str(root), LANG="en_US.UTF-8",
               TMPDIR=str(home / "tmp"), PYTHONDONTWRITEBYTECODE="1", LOCAL_URL=LOCAL,
               XDG_DATA_HOME=str(home / "data"), XDG_CONFIG_HOME=str(home / "config"),
               XDG_CACHE_HOME=str(home / "cache"), XDG_STATE_HOME=str(home / "state"))
    (home / "tmp").mkdir(parents=True)
    if arm == "codex":
        env.update(CODEX_HOME=str(home))
        args = ["codex", "exec", "-s", "workspace-write", "-m", MODEL, "--json",
                "-c", 'model_provider="local"', "-c", 'model_providers.local.name="local"',
                "-c", f'model_providers.local.base_url="{LOCAL}/v1"',
                "-c", 'model_providers.local.wire_api="responses"', prompt]
    elif arm == "claude":
        env.update(CLAUDE_CONFIG_DIR=str(home), ANTHROPIC_BASE_URL=LOCAL, ANTHROPIC_API_KEY="local",
                   CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", CLAUDE_CODE_DISABLE_AUTO_MEMORY="1",
                   ANTHROPIC_DEFAULT_HAIKU_MODEL=MODEL, ANTHROPIC_SMALL_FAST_MODEL=MODEL)
        args = ["claude", "-p", "--bare", "--model", MODEL, "--permission-mode", "acceptEdits",
                "--allowedTools", "Read,Edit,Write,Glob,Grep,Bash(node --test*),Bash(python3 -B -m unittest discover*)",
                "--output-format", "json", prompt]
    elif arm == "opencode":
        config = home / "opencode.json"
        provider = dict(npm="@ai-sdk/openai-compatible", name="Local",
                        options=dict(baseURL=LOCAL + "/v1", apiKey="local"),
                        models={MODEL: dict(name=MODEL, limit=dict(context=32768, output=4096))})
        config.write_text(json.dumps(dict(provider=dict(local=provider), model="local/" + MODEL,
                                          small_model="local/" + MODEL, enabled_providers=["local"],
                                          permission=dict(external_directory="deny", webfetch="deny", websearch="deny"))))
        env.update(OPENCODE_DISABLE_MODELS_FETCH="true", OPENCODE_CONFIG=str(config),
                   OPENCODE_DISABLE_AUTOUPDATE="true")
        args = ["opencode", "run", "--dir", str(root), "--pure", "--format", "json", "-m", "local/" + MODEL, prompt]
    else:
        if arm == "kaos":
            env.update(KAOS_HOME=str(home), PYTHONPATH=str(HERE.parents[1]), OPENAI_API_KEY="local")
        else:
            env.update(OPENHANDS_SUPPRESS_BANNER="1", LITELLM_LOCAL_MODEL_COST_MAP="True")
        python = sys.executable if arm == "kaos" else os.environ["OH_PYTHON"]
        args = [python, str(HERE / "agent.py"), arm, prompt, verifier]
    return args, env


def measure(args, env, root, logfile, timeout):
    with logfile.open("w") as log:
        start = time.monotonic()
        proc = subprocess.Popen(args, cwd=root, env=env, start_new_session=True,
                                stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            code = 124
        return code, round(time.monotonic() - start, 3), start


def server(path, data=None):
    with urlopen("http://127.0.0.1:19518/" + path, data=data, timeout=20) as response:
        return response.read().decode()


def meter(lines, calls):
    """Count full prompt lengths, even when llama.cpp reuses earlier KV entries."""
    inputs = re.findall(r"new prompt, [^\n]*task\.n_tokens = (\d+)", lines)
    outputs = re.findall(r"print_timing: [^\n]*\|\s+eval time =[^\n]*/\s+(\d+) tokens", lines)
    # A timeout can disconnect a stream before the server emits final timings.
    # Count only generated tokens already confirmed in the released KV slot.
    interrupted = []
    if len(outputs) + 1 == calls and len(inputs) == calls:
        cancelled = re.findall(r"cancel task, id_task = (\d+)", lines)
        if cancelled:
            key = cancelled[-1]
            prompt = re.findall(rf"task {key} \| new prompt, [^\n]*task\.n_tokens = (\d+)", lines)
            released = re.findall(rf"task {key} \| stop processing: n_tokens = (\d+)", lines)
            if prompt == inputs[-1:] and len(released) == 1 and int(released[0]) >= int(prompt[0]):
                outputs.append(str(int(released[0]) - int(prompt[0])))
                interrupted.append(calls)
    if not calls or len(inputs) != calls or len(outputs) != calls or "truncated = 1" in lines:
        raise ValueError(f"Incomplete token record: {calls} calls, {len(inputs)} prompts, {len(outputs)} generations")
    usage = [[int(a), int(b)] for a, b in zip(inputs, outputs, strict=True)]
    return dict(interrupted=interrupted, input=sum(a for a, _ in usage), output=sum(b for _, b in usage), usage=usage)


def run(gateway, arm, name, order):
    folder = RUN / name / arm
    if (folder / "record.json").exists():
        return
    root = folder / "project"
    trial.start(root, name)
    prompt = trial.request(name, "correction")
    args, env = adapter(arm, root, folder / "home", prompt, trial.CASES[name][1])
    gateway.calls.clear()
    print("start", time.ctime(), name, arm, flush=True)
    server("slots/0?action=erase", b"")
    log = RUN / "server.log"
    offset = log.stat().st_size
    code, elapsed, start = measure(args, env, root, folder / "agent.log", 240)
    for _ in range(100):
        if not any(slot["is_processing"] for slot in json.loads(server("slots"))):
            break
        time.sleep(.2)
    else:
        raise RuntimeError("server busy")
    with log.open("rb") as f:
        f.seek(offset)
        lines = f.read().decode(errors="replace")
    (folder / "meter.log").write_text(lines)
    grade = trial.grade(root, name)
    passed = code == 0 and grade["behavior"] and grade["suite"]
    files = {str(p.relative_to(root)): p.read_text() for p in sorted(root.rglob("*"))
             if p.is_file() and not p.is_symlink() and ".git" not in p.parts and p.suffix in (".py", ".js")}
    row = dict(task=name, harness=arm, order=order, seconds=elapsed, exit=code, calls=len(gateway.calls),
               grade=grade, passed=passed)
    print(row, flush=True)
    row.update(meter(lines, len(gateway.calls)))
    row["startup"] = round(gateway.first_request - start, 3)
    print(row["input"], row["output"], flush=True)
    row.update(files=files, prompt=prompt)
    (folder / "record.json").write_text(json.dumps(row, indent=2) + "\n")


if __name__ == "__main__":
    if "RUN" not in os.environ:
        raise ValueError("Set RUN to an empty directory")
    gateway = serve()
    if sys.argv[1:]:
        for arm in sys.argv[1:]:
            run(gateway, arm, "smoke", 0)
    else:
        for i, name in enumerate(TASKS):
            pos = i % len(ARMS)
            for n, arm in enumerate(ARMS[pos:] + ARMS[:pos]):
                run(gateway, arm, name, n + 1)
