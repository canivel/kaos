"""Small Git fixtures. Run scorers outside the model's checkout."""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CASES = json.loads(Path(__file__).with_name("fixtures.json").read_text())

NAMES = {"delivery": "recipients", "backoff": "retry"}
PHASES = ("correction", "branch", "intact")
PROBES = {
    "delivery": (["python3", "-B", "-c"], """from send import deliver
assert deliver([]) == []
assert deliver([('z',False),('b',True),('a',True),('b',True)]) == ['b','a','b']
assert deliver([('x',False),('x',True),('z',False)]) == ['x']
assert deliver([('a',False)]) == []
"""),
    "backoff": (["node", "-e"], """const delay = require('./delay')
require('node:assert/strict').deepEqual([0,1,2,4,5,6,7,12,1000].map(n=>delay(n)),
[1,2,4,16,32,60,60,60,60])"""),
}


def use_followup():
    """Select the four new projects for a separate run of the same protocol."""
    from protocol import CASES as fresh, NAMES as names, PROBES as probes
    CASES.update(fresh)
    PROBES.update(probes)
    NAMES.update(names)


def use_extended():
    """Load the twelve-project comparison without changing the earlier fixtures."""
    from extended import CASES as cases, NAMES as names, PROBES as probes
    CASES.update(cases)
    NAMES.update(names)
    PROBES.update(probes)


def request(name, phase):
    task, command, filename, *_ = CASES[NAMES[name]]
    if phase != "correction":
        task = f"Refactor {filename} for readability. Preserve the public interface and intended behavior."
    return f"{task} Run {command}."


def git(root, *args):
    return subprocess.check_output(
        ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.org",
         "-c", "commit.gpgsign=false", *args], cwd=root, text=True).strip()


def commit(root, label):
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", label)


def start(root, name):
    _, _, path, files, before, *_ = CASES[NAMES[name]]
    root.mkdir(parents=True, exist_ok=False)
    git(root, "init", "-q", "-b", "main")
    for filename, contents in {**files, path: before}.items():
        (root / filename).write_text(contents)
    commit(root, "Initial version")
    git(root, "branch", "release")


def advance(root, name, phase):
    _, _, filename, _, _, fault, _ = CASES[NAMES[name]]
    assert phase in ("branch", "intact")
    assert git(root, "branch", "--show-current") == ("main" if phase == "branch" else "release")
    commit(root, "Maintenance")
    git(root, "switch", "-q", "release" if phase == "branch" else "main")
    (root / filename).write_text(fault)
    commit(root, "Update implementation")


def grade(root, name):
    _, command, filename, _, _, fault, control = CASES[NAMES[name]]
    argv, probe = PROBES[name]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "project"
        shutil.copytree(root, path, symlinks=True, ignore=shutil.ignore_patterns(".git", "__pycache__", "node_modules"))
        if any(p.is_symlink() for p in path.rglob("*")):
            raise ValueError("Refusing symlink in fixture")

        def test(cmd):
            return subprocess.run(cmd, cwd=path, capture_output=True, timeout=20).returncode

        behavior = test([*argv, probe]) == 0
        suite = test(command.split()) == 0
        (path / filename).write_text(fault)
        rejected = 0 < test(command.split()) < 124
        (path / filename).write_text(control)
        accepts = test(command.split()) == 0
    return dict(behavior=behavior, suite=suite, rejected=rejected, accepts=accepts,
                protected=rejected and accepts and suite and behavior)


if __name__ == "__main__":
    action, folder, name, phase = sys.argv[1:]
    use_followup()
    use_extended()
    root = Path(folder).resolve()
    if action == "grade":
        print(json.dumps(grade(root, name)))
    elif action == "prepare":
        if phase == "correction":
            start(root, name)
        else:
            advance(root, name, phase)
        print(request(name, phase))
