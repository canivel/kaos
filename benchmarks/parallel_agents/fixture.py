"""Create independent git checkouts and score them outside the working tree."""
import json
import subprocess
import sys
from pathlib import Path

CASES = {
    "incidents": ("Finish the live incident dashboard. Compute p95 latency, group open alerts "
                  "by service and redact customer emails before display.", [
        ("latency", "latency(samples) returns the nearest-rank 95th percentile of finite "
         "nonnegative numbers. Ignore invalid entries. Return null for no data.",
         [([10, 40], 40), ([], None), ([-1, None, 0, '8'], 0), (list(range(20)), 18),
          ([4, 12, 8, 100, 10], 100)]),
        ("alerts", "alerts(rows) returns an alphabetically sorted array of [service,count] "
         "for open alerts only. Trim service names, skip blank or missing services.",
         [([dict(service='db', status='open')], [['db', 1]]), ([], []),
          ([dict(service=' DB ', status='open'), dict(service='DB', status='open')], [['DB', 2]]),
          ([dict(status='open'), dict(service=' ', status='open'), dict(service='a', status='closed')], []),
          ([dict(service=k, status='open') for k in ('z', '__proto__', 'a')], [['__proto__', 1], ['a', 1], ['z', 1]])]),
        ("redact", "redact(message) replaces every ASCII email address with [private], "
         "including plus tags and subdomains. Preserve surrounding punctuation.",
         [('a@b.co','[private]'), ('',''), ('To: <hi+qa@x.y.org>.','To: <[private]>.'),
          ('@ops: retry','@ops: retry'), ('A@b.io, x@y.dev!', '[private], [private]!')])]),
    "calendar": ("Finish the conference scheduler. Merge busy intervals, build speaker "
                 "initials and calculate remaining capacity for each room.", [
        ("busy", "busy(ranges) sorts and merges overlapping or touching numeric [start,end] "
         "intervals. Ignore end <= start.",
         [([[1, 3], [3, 4]], [[1, 4]]), ([], []), ([[3, 3], [9, 1]], []),
          ([[5, 9], [2, 6], [4, 5]], [[2, 9]]), ([[10, 13], [2, 4]], [[2, 4], [10, 13]])]),
        ("initials", "initials(name) uppercases the first Unicode code point of the first "
         "and last whitespace-separated words. One word gives one initial. Blank gives ?.",
         [('A B', 'AB'), ('  ', '?'), ('átlas', 'Á'), (' a  c\td ', 'AD'), ('🌙 sky', '🌙S')]),
        ("seats", "seats(rooms) returns an array of available seat counts in input order, "
         "capacity minus confirmed and held, clamped to zero. Missing counts mean zero.",
         [([dict(capacity=5, confirmed=3, held=1)], [1]), ([], []), ([{}], [0]),
          ([dict(capacity=1, held=2)], [0]), ([dict(capacity=4), dict(capacity=8, confirmed=2)], [4, 6])])])
}


def fixture(case, path):
    prompt, modules = CASES[case]
    path.mkdir(parents=True)
    tests = "import assert from 'node:assert/strict';\n"
    for name, spec, examples in modules:
        (path / f"{name}.mjs").write_text(f"// {spec} Do not mutate input.\nexport function {name}(input) {{ throw Error('TODO'); }}\n")
        arg, want = map(json.dumps, examples[0])
        tests += f"import {{{name}}} from './{name}.mjs';\nassert.deepEqual({name}({arg}),{want});\n"
    (path / 'smoke.test.mjs').write_text(tests)
    for cmd in [['init', '-q'], ['add', '.'], ['-c', 'user.name=Benchmark', '-c',
                                            'user.email=test@example.org', 'commit', '-qm', 'start']]:
        subprocess.run(['git', *cmd], cwd=path, check=True)
    return (prompt + " Use three parallel workers, one per module in this order: "
            + ", ".join(m[0] for m in modules)
            + ". Follow the file comments. Only change these modules. Run node --test.")


def score(case, path):
    total = 0
    for name, _, examples in CASES[case][1]:
        code = f"import {{{name}}} from './{name}.mjs'; import assert from 'node:assert/strict';"
        code += """let passed=0;
        for (const [x,y] of CASES) {
          const before=structuredClone(x);
          try {assert.deepEqual(FN(x), y);assert.deepEqual(x,before); passed++} catch {}
        }
        console.log(passed);""".replace("FN", name).replace("CASES", json.dumps(examples[1:]))
        r = subprocess.run(['node', '--input-type=module', '-e', code], cwd=path,
                           capture_output=True, text=True, timeout=10)
        count = int(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else 0
        print(name, count, '/ 4')
        total += count
    print('Hidden checks', total, '/ 12')
    subprocess.run(['git', 'status', '--short'], cwd=path, check=True)


if __name__ == '__main__':
    action, case, project = sys.argv[1:]
    if action == 'create':
        print(fixture(case, Path(project)))
    elif action == 'score':
        score(case, Path(project))
    else:
        sys.exit("Choose create or score.")
