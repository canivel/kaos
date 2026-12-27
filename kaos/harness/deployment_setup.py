"""Read-only GitHub discovery and narrowly scoped, owner-approved provisioning."""

from __future__ import annotations

import base64
import hashlib
import re
import textwrap
from fnmatch import fnmatchcase
from urllib.parse import quote

import yaml

from .actions_delivery import DeliveryError, PrivateActions, github, require
from .release_target import STAGES, branch, check_workflow

HEADER = """# Managed by Kaos · Git delivery v1
name: Kaos private delivery
run-name: Kaos delivery ${{ inputs.ticket }}
on:
  workflow_dispatch:
    inputs:
      candidate: {type: string, required: true}
      base: {type: string, required: true}
      digest: {type: string, required: true}
      ticket: {type: string, required: true}
permissions:
  contents: read
concurrency:
  group: kaos-private-delivery
  cancel-in-progress: false
env:
  GH_TOKEN: ${{ github.token }}
  CANDIDATE: ${{ inputs.candidate }}
  BASE: ${{ inputs.base }}
  DIGEST: ${{ inputs.digest }}
  TICKET: ${{ inputs.ticket }}
jobs:
"""
# Standalone on GitHub. No checkout or execution of proposed repository code.
VERIFY = """import hashlib,json,os,re,subprocess,sys,time
def require(ok):
    if not ok: raise SystemExit("Release evidence changed")
def read(path, raw=False):
    data=subprocess.check_output(["gh","api","-H","Accept: application/vnd.github.raw+json",
        "repos/"+os.environ["GITHUB_REPOSITORY"]+"/"+path],timeout=12)
    return data if raw else json.loads(data)
def ref(name):
    return read("git/ref/heads/"+name)["object"]["sha"]
stage,mode=sys.argv[1:]
sha,base,digest,ticket=(os.environ[k] for k in ("CANDIDATE","BASE","DIGEST","TICKET"))
for value,size in zip((sha,base,digest,ticket),(40,40,64,32)):
    require(len(value)==size and re.fullmatch("[0-9a-f]+",value))
require(os.environ["GITHUB_REF"]=="refs/heads/main" and ref("main")==os.environ["GITHUB_SHA"])
require(ref("kaos/"+ticket)==sha)
candidate=read("git/commits/"+sha)
parents=[p["sha"] for p in candidate["parents"]]
require(parents and parents[0]==base and len(parents)<=3)
tree=candidate["tree"]["sha"]
old=read("git/commits/"+base)["tree"]["sha"]
require(tree!=old)
for parent in parents[1:]:require(read("git/commits/"+parent)["tree"]["sha"]==old)
if stage!="ci":
    for prior in ("dev","staging","prod")[:("dev","staging","prod").index(stage)]:require(ref(prior)==sha)
    if mode=="confirm":
        for _ in range(45):
            current=ref(stage)
            if current==sha:break
            require(current in parents)
            time.sleep(2)
        require(current==sha)
    else:require(ref(stage) in parents)
listing=read("git/trees/"+tree)
require(not listing["truncated"])
value=tree.encode()
if any(e["path"]=="index.html" for e in listing["tree"]):
    value=read("contents/index.html?ref="+sha,True)
require(hashlib.sha256(value).hexdigest()==digest)
print(stage,mode,"verified",sha,tree)
with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as f:
    print("Verified",stage,mode,"commit",sha,"tree",tree,file=f)
"""


def template():
    body = HEADER
    for name, prior in zip(("ci", *STAGES), (None, "ci", "dev", "staging")):
        body += f"  {name}:\n"
        if prior:
            body += f"    needs: {prior}\n    environment: {name}\n"
        body += "    runs-on: ubuntu-latest\n    timeout-minutes: 4\n    steps:\n"
        body += "      - name: Verify candidate\n        run: |\n"
        body += (
            "          cat > \"$RUNNER_TEMP/verify.py\" <<'PY'\n"
            + textwrap.indent(VERIFY, "          ")
            + "          PY\n"
        )
        body += f'          python "$RUNNER_TEMP/verify.py" {name} check\n'
        if prior:
            body += f'      - name: Confirm Kaos promotion\n        run: python "$RUNNER_TEMP/verify.py" {name} confirm\n'
    return body


def pages(call, path, key=None):
    items = []
    for i in range(1, 21):
        result = call(f"{path}{'&' if '?' in path else '?'}per_page=100&page={i}")
        part = result[key] if key else result
        items.extend(part)
        if len(part) < 100:
            return items
    raise DeliveryError("Large inventory. No setup changes were made.")


def trigger(doc):
    on = doc.get("on", doc.get(True))
    if isinstance(on, dict):
        return on
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return dict.fromkeys(on)
    raise ValueError("Unknown workflow trigger")


def watches(events, name):
    if "push" not in events:
        return False
    push = events["push"] or {}
    if "tags" in push and "branches" not in push:
        return False
    if any(fnmatchcase(name, p) for p in push.get("branches-ignore", [])):
        return False
    active = False
    for pat in push.get("branches", ["**"]):
        if fnmatchcase(name, pat.lstrip("!")):
            active = not pat.startswith("!")
    return active


def analyze(raw, name, enabled, source):
    item = dict(file=name, kind="existing", checks=False, push=False)
    try:
        doc = yaml.safe_load(raw)
        events = trigger(doc)
        item.update(
            checks=enabled and watches(events, source),
            push=enabled and any(watches(events, s) for s in ("main", *STAGES, "kaos/candidate")),
        )
        if enabled:
            try:
                check_workflow(raw)
                item["kind"] = "compatible"
            except (DeliveryError, ValueError):
                pass
        else:
            item["kind"] = "inactive"
    except (KeyError, TypeError, AttributeError, ValueError, yaml.YAMLError):
        item.update(kind="unrecognized", push=True)
    return item


def inventory(call, pin, source):
    active = {w["path"]: w["state"] for w in pages(call, "actions/workflows", "workflows")}
    files = {}
    root = pin
    for folder in (".github", "workflows", None):
        result = call("git/trees/" + root)
        require(not result["truncated"], "GitHub returned an incomplete workflow inventory.")
        entries = {v["path"]: v for v in result["tree"]}
        if folder is None:
            files = entries
        elif folder not in entries:
            break
        else:
            require(entries[folder]["type"] == "tree", "Check the workflows folder.")
            root = entries[folder]["sha"]
    rows = []
    for name, item in sorted(files.items()):
        if not name.lower().endswith((".yaml", ".yml")):
            continue
        require(
            item["mode"] in ("100644", "100755") and item["size"] < 65536,
            "Inspect large or linked workflows before setup.",
        )
        raw = base64.b64decode(call("git/blobs/" + item["sha"])["content"])
        path = ".github/workflows/" + name
        row = analyze(raw, name, active.get(path) == "active", source)
        rows.append(row)
    return rows


def source_checks(call, sha, source, rows):
    expected = {r["file"] for r in rows if r["checks"]}
    if not expected:
        return []
    found = {}
    for run in pages(call, "actions/runs?head_sha=" + sha, "workflow_runs"):
        if (
            run["event"] not in ("push", "workflow_dispatch")
            or run["head_sha"] != sha
            or run["head_branch"] != source
        ):
            continue
        file = run["path"].removeprefix(".github/workflows/")
        if file in expected and (file not in found or run["id"] > found[file]["id"]):
            found[file] = run
    result = []
    for name in sorted(expected):
        entry = found.get(name, {})
        result.append(
            dict(
                file=name,
                run=entry.get("id"),
                state=entry.get("conclusion") or entry.get("status") or "missing",
            )
        )
    return result


def choose(rows, preferred=""):
    usable = [
        r["file"] for r in rows if r["kind"] == "compatible" and re.fullmatch(r"[\w.-]+", r["file"])
    ]
    if preferred:
        require(preferred in usable, "Choose a compatible active workflow.")
        return preferred, False
    if usable:
        return sorted(usable, key=lambda x: (x != "kaos.yml", x))[0], False
    taken = {r["file"].lower() for r in rows}
    for name in ["kaos.yml", "kaos-delivery.yml"] + [
        f"kaos-delivery-{i}.yml" for i in range(2, len(taken) + 3)
    ]:
        if name not in taken:
            return name, True


def discover(repo, source="", preferred="", *, api=github):
    require(isinstance(repo, str) and isinstance(source, str), "Choose a private repository.")
    client = PrivateActions(repo, 1, "0" * 40, "0" * 40, lambda *_: False, api=api)
    call = client.call
    info = call()
    require(
        info["private"] is True
        and info["full_name"] == repo
        and info["default_branch"] == "main"
        and not info["archived"]
        and info["permissions"]["push"],
        "Choose a writable private repository with main as its default branch.",
    )
    branches = {b["name"]: b for b in pages(call, "branches")}
    require("main" in branches, "Add the initial project to main before setup.")
    pin = branches["main"]["commit"]["sha"]
    source = branch(source or ("release" if "release" in branches else "main"))
    require(source in branches, "Choose an existing release branch.")
    revision = branches[source]["commit"]["sha"]
    rows = inventory(call, pin, source)
    name, create = choose(rows, preferred)
    envs = {e["name"].lower() for e in pages(call, "environments", "environments")}
    missing = [s for s in STAGES if s not in branches]
    environments = [s for s in STAGES if s not in envs]
    require(
        not environments or info["permissions"].get("admin"),
        "A repository administrator must approve environment setup.",
    )
    heads = {s: branches[s]["commit"]["sha"] for s in STAGES if s in branches}
    require(
        len({call("git/commits/" + v)["tree"]["sha"] for v in set(heads.values())}) <= 1,
        "Existing environments differ. Review those releases before setup.",
    )
    seed = next((heads[k] for k in reversed(STAGES) if k in heads), pin)
    return dict(
        repo=repo,
        repo_id=info["id"],
        main=pin,
        source=source,
        revision=revision,
        workflow=name,
        create=create,
        rows=rows,
        branches=missing,
        environments=environments,
        heads=heads,
        seed=seed,
        protected=branches["main"]["protected"],
        checks=source_checks(call, revision, source, rows),
        template=hashlib.sha256(template().encode()).hexdigest() if create else None,
    )


def install(plan, permitted, *, api=github):
    repo = plan["repo"]
    require(permitted(), "Setup permission changed.")
    current = discover(repo, plan["source"], "" if plan["create"] else plan["workflow"], api=api)
    require(current == plan, "GitHub changed. Scan again before setup.")
    client = PrivateActions(
        repo, plan["repo_id"], plan["main"], plan["seed"], lambda *_: False, api=api
    )
    call = client.call
    pin = plan["main"]

    def ready():
        require(permitted(), "Setup permission changed.")
        client.identity()
        require(call("git/ref/heads/main")["object"]["sha"] == pin, "Main changed. Scan again.")

    if plan["create"]:
        ready()
        workflow = template()
        check_workflow(workflow.encode())
        path = ".github/workflows/" + plan["workflow"]
        base = call("git/commits/" + pin)["tree"]["sha"]
        tree = call(
            "git/trees",
            "POST",
            dict(
                base_tree=base, tree=[dict(path=path, type="blob", mode="100644", content=workflow)]
            ),
        )
        commit = call(
            "git/commits",
            "POST",
            dict(tree=tree["sha"], parents=[pin], message="Add read-only Kaos delivery checks"),
        )["sha"]
        ready()
        if plan["protected"]:
            head = "kaos/setup-" + pin[:12]
            existing = call("pulls?state=open&head=" + quote(repo.split("/")[0] + ":" + head))
            if existing:
                return dict(pr=existing[0]["number"])
            call("git/refs", "POST", dict(ref="refs/heads/" + head, sha=commit))
            pr = call(
                "pulls",
                "POST",
                dict(
                    head=head,
                    base="main",
                    title="Add private Kaos delivery workflow",
                    body="Review the read-only delivery workflow. After merge, rescan in Kaos to finish environment setup.",
                ),
            )
            return dict(pr=pr["number"])
        pin = call("git/refs/heads/main", "PATCH", dict(sha=commit, force=False))["object"]["sha"]
        require(pin == commit, "Workflow setup needs review.")
    for name in plan["environments"]:
        ready()
        require(
            name not in {e["name"].lower() for e in pages(call, "environments", "environments")},
            "An environment appeared. Scan again.",
        )
        path = "environments/" + name
        call(
            path,
            "PUT",
            dict(
                deployment_branch_policy=dict(protected_branches=False, custom_branch_policies=True)
            ),
        )
        call(path + "/deployment-branch-policies", "POST", dict(name="main", type="branch"))
        policies = call(path + "/deployment-branch-policies")["branch_policies"]
        require(
            any(p["name"] == "main" and p["type"] == "branch" for p in policies),
            "Verify the branch policy.",
        )
    for name in plan["branches"]:
        ready()
        call("git/refs", "POST", dict(ref="refs/heads/" + name, sha=plan["seed"]))
    return dict(configured=True)
