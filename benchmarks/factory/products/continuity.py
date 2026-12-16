"""Five successive local Factory changes per domain, scripted edits and real verification."""
import asyncio
import json
import os
from pathlib import Path
import tempfile

from kaos import Kaos
from kaos.harness import acceptance_examples as examples
from kaos.harness.factory import Factory
from kaos.harness.session import Backend

# All examples use deliberately small public interfaces. This is a regression test
# of the coordinator and saved evidence, not a score for model-generated products.
CASES = {
    "saas": ("charges.py", "count", ["a", "b", "a"], 2,
             "len(xs)", "len(set(xs))", "len(dict.fromkeys(xs))"),
    "science": ("forecast.py", "asof", [1, 2, 3], [1, 2],
                "xs", "[x for x in xs if x < 3]", "list(filter(lambda x:x < 3, xs))"),
    "game": ("players.mjs", "winner", [4, 9, 9], 1,
             "xs.lastIndexOf(Math.max(...xs))", "xs.indexOf(Math.max(...xs))",
             "xs.findIndex(x=>x===Math.max(...xs))"),
    "mobile": ("sync.mjs", "unsent", [0, 3, 0], 2,
               "xs.length", "xs.filter(x=>x===0).length", "xs.reduce((n,x)=>n+(x===0),0)"),
}


class Edit(Backend):
    def __init__(self, path, content):
        self.path, self.content = path, content

    async def start(self, session):
        self.session = session

    async def prompt(self, text):
        self.session.workspace.write_text(self.path, self.content)
        return "end_turn"


async def sequence(name, root, db):
    file, call, values, answer, broken, fixed, alternate = CASES[name]

    def source(expr):
        if file.endswith(".py"):
            return f"def {call}(xs): return {expr}\n"
        return f"export const {call} = xs => {expr};\n"

    root.mkdir()
    (root / file).write_text(source(broken))
    (root / "smoke.py").write_text(f"from pathlib import Path\nassert Path('{file}').stat().st_size\n")
    example = dict(file=file, call=call, args=[values], expect=answer)
    steps = [
        ("correct", file, source(fixed)),
        ("refactor", file, source(alternate)),
        ("change dependency", "version.txt", "v2\n"),
        ("restore an older version", file, source(broken)),
        ("change requirement", file, source(broken)),
    ]
    seed = None
    outcomes = []
    for index, (goal, target, code) in enumerate(steps):
        # Re-open Factory for every edit. Explicitly retire the superseded
        # expectation before intentionally changing the requirement.
        factory = Factory(db, lambda _: Edit(target, code))
        if index == 4:
            examples.status(db, seed["scope"], seed["id"], "retired")
        assignment = dict(task=goal, model="scripted")
        if index == 0:
            assignment["examples"] = [example]
        run = factory.start(str(root), goal, [assignment], "python3 -B smoke.py", "auto")
        await factory.wait(run["id"])
        if index == 0:
            seed = run
        if index == 3:
            if (run["state"] != "failed" or run["example_results"][0]["status"] != "failed"
                    or (root / file).read_text() != source(alternate)):
                raise ValueError((name, goal, run.get("error")))
        else:
            if run["state"] != "review":
                raise ValueError((name, goal, run.get("error")))
            if index in (1, 2) and not run["example_results"][0]["saved"]:
                raise ValueError("Expected a saved check")
            await factory.apply(run["id"], "auto")
            if run["state"] != "applied" or run["error"]:
                raise ValueError(run["error"])
        outcomes.append(run["state"])
    return outcomes


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        os.environ["KAOS_HOME"] = str(root / "state")
        with Kaos(str(root / "db")) as db:
            for name in CASES:
                print(json.dumps({name: await sequence(name, root / name, db)}), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
