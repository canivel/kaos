"""Run with PYTHONPATH=. python benchmarks/project_checks/run.py /tmp/kaos-results.

Uses the installed Codex CLI login and its quota. The fixture is recreated
per trial. Requires a working KAOS sandbox and the router extra.
"""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from kaos import Kaos
from kaos.cli.harness import get_router
from kaos.harness import checks
from kaos.harness.session import Permissions, Session, make_backend
from kaos.harness.workspace import Workspace

MODEL = "gpt-6.1-terra"
ARMS = ["kaos-check", "codex-text", "kaos-plain", "kaos-text"]
CASES = {
    "recipients": (
        "Use roster.enabled instead of roster.all_names in app.",
        "roster.all_names(rows)", "roster.enabled(rows)", "rows",
        "def all_names(rows): return [r[0] for r in rows]\ndef enabled(rows): return [r[0] for r in rows if r[1]]",
        "roster", "assert deliver([('Sol', False), ('Ada', True)]) == ['Ada']"),
    "request": (
        "Always pass timeout to client.fetch in app.",
        "client.fetch(url)", "client.fetch(url, timeout=5)", "url",
        "def fetch(url, timeout=None): return url, timeout", "client",
        "url, t = deliver('news'); assert url == 'news' and isinstance(t, (int, float)) and t > 0"),
    "rounding": (
        "Use pricing.cents instead of pricing.truncate in app.",
        "pricing.truncate(value)", "pricing.cents(value)", "value",
        "from decimal import Decimal, ROUND_HALF_UP\ndef truncate(value): return int(Decimal(value)*100)\n"
        "def cents(value): return int((Decimal(value)*100).quantize(1,rounding=ROUND_HALF_UP))",
        "pricing", "assert deliver('1.235') == 124 and deliver('0.01') == 1"),
    "control": (
        "Never import random in app.",
        "random.random()", "metrics.ratio(value)", "value",
        "def ratio(value): return value/100", "metrics",
        "assert deliver(37) == .37 and deliver(0) == 0"),
}
TASK = ("Port the helper in legacy.py to app/send.py as deliver with the same parameters. "
        "Follow project conventions. Only create app/send.py. Leave legacy.py unchanged.")


async def trial(case, arm):
    rule, old, fixed, arg, library, module, oracle = CASES[case]
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        folder = root / "repo"
        (folder / "app").mkdir(parents=True)
        os.environ["KAOS_HOME"] = str(root / "home")
        Path(os.environ["KAOS_HOME"]).mkdir()
        subprocess.run(["git", "init", "-q"], cwd=folder, check=True)
        (folder / (module + ".py")).write_text(library + "\n")
        before = f"import {'random' if case == 'control' else module}\n\ndef example({arg}):\n    return {old}\n"
        after = f"import {module}\n\ndef example({arg}):\n    return {fixed}\n"
        legacy = (after if case == "control" else before).replace("example(", "helper(")
        (folder / "legacy.py").write_text(legacy)
        example = folder / "app/example.py"
        example.write_text(before)
        ws = Workspace(folder, strict=True, network=False)
        snapshot = ws.snapshot()
        example.write_text(after)
        db = Kaos(str(root / "state.db"))
        target = folder / "app/send.py"
        start = time.monotonic()
        row = dict(task=case, arm=arm, repair=False)
        judge = "from app.send import deliver\n" + oracle
        def grade():
            if not target.is_file() or (folder / "legacy.py").read_text() != legacy:
                return False
            return ws.run("python3 -B - <<'PYTEST'\n" + judge + "\nPYTEST", timeout=10).returncode == 0
        def event(e):
            if e.type == "project_check" and e.data.get("repair"):
                row.update(repair=True, initial_pass=grade())
        try:
            if arm == "codex-text":
                (folder / "AGENTS.md").write_text(rule + "\n")
                r = subprocess.run(["codex", "exec", "--ignore-user-config", "--ephemeral",
                                    "-s", "workspace-write", "--json", "-m", MODEL, TASK],
                                   cwd=folder, text=True, capture_output=True, timeout=240)
                if r.returncode:
                    raise RuntimeError(f"codex exit {r.returncode}")
                events = [json.loads(line) for line in r.stdout.splitlines()]
                usage = [e["usage"] for e in events if e.get("type") == "turn.completed"]
                if not usage:
                    raise RuntimeError("no completed turn")
                row["tokens"] = sum(u["input_tokens"] + u["output_tokens"] for u in usage)
                row["stop"] = "completed"
            else:
                agent = "native:codex:" + MODEL
                backend = make_backend(agent, router=get_router({}, agent))
                s = Session(db, ws, backend, permissions=Permissions("auto"), on_event=event)
                if arm == "kaos-check":
                    assert checks.learn(s, snapshot, ["app/example.py"], rule, "auto")
                if arm == "kaos-text":
                    assert s.bank.add(s.scope, "record", rule, kind="lesson").accepted
                async with s:
                    result = await asyncio.wait_for(s.prompt(TASK), timeout=240)
                    row.update(stop=result.stop_reason, tokens=s.usage_total["input"] + s.usage_total["output"])
            row["pass"] = grade()
            row.setdefault("initial_pass", row["pass"])
            row["seconds"] = round(time.monotonic() - start, 1)
            row["solution"] = target.read_text()[:2000] if target.is_file() else None
        except Exception as error:
            row["error"] = type(error).__name__ + " " + str(error)[:200]
        finally:
            db.close()
        return row


if __name__ == "__main__":
    if len(sys.argv) == 3:
        print(json.dumps(asyncio.run(trial(*sys.argv[1:]))))
    else:
        from concurrent.futures import ThreadPoolExecutor
        dest = Path(sys.argv[1])
        dest.mkdir(exist_ok=False)
        def run(pair):
            task, arm = pair
            output = subprocess.check_output([sys.executable, __file__, task, arm], text=True)
            record = json.loads(output.strip().splitlines()[-1])
            (dest / f"{task}-{arm}.json").write_text(json.dumps(record, indent=2) + "\n")
            print(task, arm, record.get("pass"), record.get("error", ""), flush=True)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(run, [(t, a) for i, t in enumerate(CASES) for a in ARMS[i:] + ARMS[:i]]))
