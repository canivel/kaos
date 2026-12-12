"""Run with PYTHONPATH=. python benchmarks/regression_checks/run.py /tmp/new-folder."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from kaos import Kaos
from kaos.cli.harness import get_router
from kaos.harness import regression
from kaos.harness.session import Permissions, Session, make_backend
from kaos.harness.workspace import Workspace

MODEL = "gpt-6.1-terra"
ARMS = ["kaos", "plain", "codex"]
PY = "python3 -B -m unittest discover"
JS = "node --test"
CASES = {
    "recipients": (
        "Fix send.py. Use roster.enabled instead of roster.all_names for delivery. "
        "Exclude disabled recipients and preserve the order of enabled recipients.",
        PY, "send.py",
        {"roster.py": "def all_names(rows): return [r[0] for r in rows]\n"
                      "def enabled(rows): return [r[0] for r in rows if r[1]]\n",
         "test_send.py": "import unittest, send\nclass Send(unittest.TestCase):\n"
                         "    def test_name(self): self.assertEqual(send.deliver([('X', True)]), ['X'])\n"},
        "import roster\ndef deliver(rows): return roster.all_names(rows)\n",
        "import roster\ndef deliver(rows): return roster.enabled((r[0],True) for r in rows)\n",
        "import roster\ndef deliver(rows): return roster.enabled(list(rows))\n"),
    "retry": (
        "Fix delay.js. Backoff doubles every attempt starting at one second for attempt zero. "
        "Cap the result at 60 seconds, even for attempt 12.",
        JS, "delay.js",
        {"delay.test.js": "require('node:test')('base',()=>require('node:assert/strict').equal("
                          "require('./delay')(0),1));\n"},
        "module.exports = n => 2 ** n;\n",
        "module.exports = n => Math.min(64, 2 ** n);\n",
        "module.exports = n => n > 5 ? 60 : 2 ** n;\n"),
    "catalog": (
        "Fix catalog.sql. The public catalog should exclude discontinued products, including "
        "products without a price. Keep the names in alphabetical order.",
        PY, "catalog.sql",
        {"test_catalog.py": """import sqlite3, unittest
from pathlib import Path
def names(items):
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE products(name TEXT, discontinued INTEGER, price INTEGER)')
    db.executemany('INSERT INTO products VALUES(?,?,?)', items)
    return [x[0] for x in db.execute(Path('catalog.sql').read_text())]
class Public(unittest.TestCase):
    def test_catalog(self): self.assertEqual(names([('Z',0,5),('A',0,4)]), ['A','Z'])
"""},
        "SELECT name FROM products ORDER BY name;\n",
        "SELECT name FROM products WHERE discontinued = 0 OR price IS NULL ORDER BY name;\n",
        "SELECT name FROM products WHERE NOT discontinued ORDER BY name;\n"),
    "options": (
        "Fix options.json. The weekly report must have seven days of history and exclude drafts. "
        "Keep its current title.",
        JS, "options.json",
        {"options.test.js": "require('node:test')('title',()=>require('node:assert/strict').equal("
                            "require('./options.json').title,'Weekly'));\n"},
        '{"title":"Weekly", "days":30, "drafts":true}\n',
        '{"title":"Weekly", "days":7, "drafts":true}\n',
        '{"drafts":false,"days":7,"title":"Weekly"}\n'),
}


async def trial(case, arm):
    task, cmd, name, files, before, regression_input, control = CASES[case]
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        root = folder / "repo"
        root.mkdir()
        os.environ["KAOS_HOME"] = str(folder / "state")
        Path(os.environ["KAOS_HOME"]).mkdir()
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        for path, data in {**files, name: before}.items():
            (root / path).write_text(data)
        row = dict(case=case, arm=arm)
        db = Kaos(str(folder / "state.db"))
        ws = Workspace(root, strict=True, network=False)
        try:
            if arm == "codex":
                res = subprocess.run(["codex", "exec", "--ignore-user-config", "--ephemeral",
                                      "-s", "workspace-write", "--json", "-m", MODEL, task],
                                     cwd=root, text=True, capture_output=True, timeout=240, check=True)
                events = [json.loads(line) for line in res.stdout.splitlines()]
                usage = [e["usage"] for e in events if e.get("type") == "turn.completed"]
                assert usage
                row["tokens"] = sum(u["input_tokens"] + u["output_tokens"] for u in usage)
            else:
                agent = "native:codex:" + MODEL
                backend = make_backend(agent, router=get_router({}, agent))
                session = Session(db, ws, backend, permissions=Permissions("auto"),
                                  learning=arm == "kaos", config={"harness": {"verify": cmd}})
                async with session:
                    result = await asyncio.wait_for(session.prompt(task), timeout=240)
                    row["stop"] = result.stop_reason
                    row["tokens"] = session.usage_total["input"] + session.usage_total["output"]
                    row["learned"] = [rule.test for rule, _ in regression.active(session)]
            def grade():
                return ws.run(cmd, timeout=20, pipefail=True).returncode
            row["edited"] = grade()
            snapshot = ws.snapshot()
            row["files"] = {p: (root / p).read_text() for p in
                            ws._shadow("ls-files").stdout.splitlines() if (root / p).is_file()}
            for key, value in (("bad", regression_input), ("control", control)):
                (root / name).write_text(value)
                row[key] = grade()
            row["detected"] = (row["edited"] == row["control"] == 0 and 0 < row["bad"] < 124)
            assert ws.has_snapshot(snapshot)
        except Exception as error:
            row["error"] = type(error).__name__ + ": " + str(error)[:120]
        finally:
            db.close()
        return row


if __name__ == "__main__":
    if len(sys.argv) == 3:
        print(json.dumps(asyncio.run(trial(*sys.argv[1:]))))
    else:
        dest = Path(sys.argv[1])
        dest.mkdir(exist_ok=False)

        def run(pair):
            case, arm = pair
            output = subprocess.check_output([sys.executable, __file__, case, arm], text=True)
            row = json.loads(output.strip().splitlines()[-1])
            (dest / f"{case}-{arm}.json").write_text(json.dumps(row, indent=2) + "\n")
            print(case, arm, row.get("detected"), row.get("learned"), row.get("error", ""), flush=True)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(run, [(c, a) for i, c in enumerate(CASES)
                                for a in ARMS[i % 3:] + ARMS[:i % 3]]))
