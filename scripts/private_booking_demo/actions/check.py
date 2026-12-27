"""Read-only deployment checks on GitHub-hosted runners for the private Tidehouse fixture."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def require(value, message):
    if not value:
        raise ValueError(message)


def read(path):
    return subprocess.check_output(
        [
            "gh",
            "api",
            "-H",
            "Accept: application/vnd.github.raw+json",
            f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}",
        ],
        timeout=15,
    )


def head(stage):
    return json.loads(read("git/ref/heads/" + stage))["object"]["sha"]


def verify(body, template, digest):
    require(hashlib.sha256(body).hexdigest() == digest, "Artifact digest mismatch")
    state = b'{env:location.pathname.split("/")[1],version:location.pathname.split("/")[2],free:[false, true, true]}'
    expected = template.replace(b"__STATE__", state)
    require(
        body.startswith(expected)
        and re.fullmatch(rb"\n<!-- source digest [0-9a-f]{64} -->\n", body[len(expected) :]),
        "Unexpected booking page or incorrect availability",
    )


def smoke(body):
    # Run only the byte-checked template. Never give browser processes the runner token.
    probe = b"""<script>
    for(const [i,ok] of [[0,false],[1,true],[2,true]]) {
      options.children[i].click();
      if(action.disabled===ok || document.querySelector('#status').textContent!==(ok?'Available':'Unavailable')) throw Error('availability');
      if(ok){action.click();if(document.querySelector('#status').textContent!=='Dates selected') throw Error('reservation');}
    }
    document.documentElement.setAttribute('data-result','passed');
    </script>"""
    with tempfile.TemporaryDirectory() as folder:
        src = Path(folder, "index.html")
        src.write_bytes(body.replace(b"</html>", probe + b"</html>"))
        dom = subprocess.check_output(
            [
                "google-chrome",
                "--headless=new",
                "--disable-gpu",
                "--disable-background-networking",
                "--no-first-run",
                "--user-data-dir=" + folder + "/chrome",
                "--dump-dom",
                src.as_uri(),
            ],
            env={"HOME": folder, "PATH": os.environ["PATH"]},
            timeout=25,
        )
        require(b'data-result="passed"' in dom, "Browser check failed")


def main(stage, mode):
    sha, base, digest, ticket = (os.environ[k] for k in ("CANDIDATE", "BASE", "DIGEST", "TICKET"))
    for token, size in zip((sha, base, digest, ticket), (40, 40, 64, 32)):
        require(len(token) == size and re.fullmatch("[0-9a-f]+", token), "Invalid input")
    require(
        os.environ["GITHUB_REF"] == "refs/heads/main" and head("main") == os.environ["GITHUB_SHA"],
        "Unpinned workflow",
    )
    require(head("kaos/" + ticket) == sha, "Candidate moved")
    if mode == "confirm":
        for _ in range(45):
            current = head(stage)
            if current == sha:
                break
            require(current == base, "Environment changed")
            time.sleep(2)
        require(current == sha, "Kaos did not authorize promotion")
        sha = current
    else:
        require(mode == "check", "Unexpected mode")
        if stage != "ci":
            require(head(stage) == base, "Environment changed")
        if stage in ("staging", "prod"):
            require(
                head("dev" if stage == "staging" else "staging") == sha, "Previous stage missing"
            )
        change = json.loads(read("git/commits/" + sha))
        require([p["sha"] for p in change["parents"]] == [base], "Wrong parent")
    body = read("contents/index.html?ref=" + sha)
    verify(body, read("contents/stay.html?ref=" + os.environ["GITHUB_SHA"]), digest)
    if mode == "check" and stage != "ci":
        smoke(body)
    print(f"{stage} {mode} passed. Commit {sha} · SHA-256 {digest}")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as report:
        print(f"**{stage} · {mode} passed**  \nCommit `{sha}`  \nSHA-256 `{digest}`", file=report)


if __name__ == "__main__":
    main(*sys.argv[1:])
