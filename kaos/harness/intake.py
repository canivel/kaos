"""Read issue metadata. The only network write is an explicitly approved draft."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import quote

from kaos.harness.workspace import Workspace


def _gh(path, data=None):
    cli = shutil.which(
        "gh",
        path=os.pathsep.join(
            [p for p in os.get_exec_path() if os.path.isabs(p)]
            + ["/opt/homebrew/bin", "/usr/local/bin"]
        ),
    )
    if not cli:
        raise ValueError("Install GitHub CLI and sign in with gh auth login.")
    args = [cli, "api", "--hostname", "github.com", path]
    with tempfile.TemporaryDirectory() as tmp:
        if data is not None:
            args += ["--input", "-"]
        result = subprocess.run(
            args,
            cwd=tmp,
            timeout=30,
            capture_output=True,
            input=json.dumps(data).encode() if data is not None else None,
        )
        if result.returncode:
            raise ValueError(
                "GitHub request failed. Verify access, issue state and branch permissions."
            )
        item = json.loads(result.stdout)
        if isinstance(item, dict) and item.get("errors"):
            raise ValueError("GitHub declined the commit. Check the branch before retrying.")
        return item


def _git(root, *args):
    result = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "-C", str(root), *args],
        timeout=25,
        capture_output=True,
        env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
    )
    if result.returncode:
        raise ValueError("Open the root of a GitHub checkout with an origin remote.")
    return result.stdout.decode().strip()


def repository(root):
    if not root or not Path(root).is_dir() or _git(root, "rev-parse", "--show-prefix"):
        raise ValueError("Select the repository root.")
    url = _git(root, "config", "--get", "remote.origin.url").removesuffix(".git")
    match = re.fullmatch(
        r"(?:git@github\.com:|https://github\.com/|ssh://git@github\.com/)([A-Za-z0-9-]+/[A-Za-z0-9_][A-Za-z0-9._-]*)",
        url,
    )
    if not match:
        raise ValueError("Choose a GitHub.com origin without embedded credentials.")
    return match[1]


def _ticket(repo, item):
    if item.get("state") != "open" or "pull_request" in item:
        raise ValueError("Select an open issue.")
    number = int(item["number"])
    fields = {
        k: item.get(k)
        for k in ("id", "title", "body", "updated_at", "assignees", "labels", "locked")
    }
    return dict(
        repo=repo,
        number=number,
        revision=hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest(),
    )


def issues(root, linear_key=None):
    repo = repository(root)
    if linear_key is not None:
        from kaos.harness import linear

        return [linear.ticket(repo, linear_key, preview=True)]
    items = _gh(f"repos/{repo}/issues?state=open&sort=updated&per_page=50")
    return [
        dict(_ticket(repo, i), title=i["title"][:180]) for i in items if "pull_request" not in i
    ]


def verify(root, issue):
    repo = repository(root)
    if isinstance(issue, dict) and issue.get("provider") == "linear":
        from kaos.harness import linear

        if issue.get("repo") != repo:
            raise ValueError("Choose an issue from this project.")
        ticket = linear.ticket(repo, issue.get("number"))
        if ticket["revision"] != issue.get("revision"):
            raise ValueError("Linear issue changed. Review it again.")
        head = _git(root, "rev-parse", "HEAD")
        if issue.get("head", head) != head or _git(
            root, "status", "--porcelain", "--untracked-files=all"
        ):
            raise ValueError("Linear requires a clean checkout at the reviewed revision.")
        return dict(ticket, head=head)
    if (
        not isinstance(issue, dict)
        or issue.get("repo") != repo
        or type(issue.get("number")) is not int
        or issue["number"] <= 0
    ):
        raise ValueError("Choose an issue from this project.")
    path = "repos/" + repo
    ticket = _ticket(repo, _gh(path + "/issues/" + str(issue["number"])))
    if ticket["revision"] != issue.get("revision"):
        raise ValueError("Issue changed. Refresh issues and review the request again.")
    branch = _gh(path)["default_branch"]
    head = _gh(path + "/branches/" + quote(branch, safe=""))["commit"]["sha"]
    if (
        _git(root, "rev-parse", "HEAD") != head
        or _git(root, "status", "--porcelain", "--untracked-files=all")
        or issue.get("head", head) != head
        or issue.get("branch", branch) != branch
    ):
        raise ValueError(
            "Use a clean checkout of the current default branch. Rebuild after changes."
        )
    return dict(ticket, branch=branch, head=head)


def _files(run):
    # Do not send arbitrary local files. Use the combined snapshot checked in review.
    with Workspace(run["cwd"]) as ws, tempfile.TemporaryDirectory() as tmp:
        if ws.scope != run["scope"] or ws.diff(run["base"], ws.snapshot("review issue"), stat=True):
            raise ValueError("Workspace changed. Rebuild before publishing.")
        from kaos.harness.factory import _copy, _paths, _check_paths, _permissions

        with _copy(ws, run["base"], []) as (copy, _):
            before = copy.snapshot("base")
            copy.apply_patch(run["patch"])
            after = copy.snapshot("review")
            paths = _paths(copy, before, after)
            if copy._shadow("rev-parse", after + "^{tree}").stdout.strip() != run["tree"] or sorted(
                paths
            ) != sorted(run["files"]):
                raise ValueError("Patch changed since review.")
            _check_paths(copy, before, after, paths, _permissions(ws))
            copy._checkout_snapshot(after, Path(tmp))
            additions = []
            if any(
                entry.startswith("100755 ")
                for rev in (before, after)
                for entry in copy._shadow(
                    "ls-tree", "-z", rev, "--", *(":(literal)" + p for p in paths)
                ).stdout.split("\0")
            ):
                raise ValueError("Publish executable file changes manually.")
            for path in paths:
                file = Path(tmp).resolve() / path
                if (
                    not file.is_file()
                    or file.resolve() != file
                    or file.stat().st_size > 250000
                    or any(p.startswith(".") for p in Path(path).parts)
                ):
                    raise ValueError(
                        "Drafts support non-executable regular text additions and edits only."
                    )
                if os.name == "nt" and any(part.endswith((" ", ".")) for part in Path(path).parts):
                    raise ValueError("Ambiguous filename. Publish manually.")
                data = file.read_bytes()
                data.decode("utf-8")
                if b"\0" in data:
                    raise ValueError("Only text drafts are supported.")
                additions.append(dict(path=path, contents=base64.b64encode(data).decode()))
            return additions


def draft(service, rid):
    run = service.get(rid)
    if (
        run["state"] != "review"
        or not run.get("issue")
        or run["issue"].get("provider")
        or not run.get("reproduced")
        or run.get("exit") != 0
    ):
        raise ValueError("Review a verified, reproduced issue build first.")
    if run.get("draft"):
        return run["draft"]
    # Serialize publication and apply even across desktop and CLI processes.
    service._claim(run, "publishing")
    try:
        return _publish(service, run)
    finally:
        service._save(run, state="review")


def _publish(service, run):
    from kaos.harness import checks

    rid = run["id"]
    service._check_scenarios(run)
    if run["mode"] != "off" and {
        item["entry_id"] for _, item in checks.entries(service.bank, run["scope"])
    } != {item["entry_id"] for item in run["checks"]}:
        raise ValueError("Project checks changed. Run the plan again.")
    files = _files(run)
    ticket = verify(run["cwd"], run["issue"])
    repo, base, head = ticket["repo"], ticket["branch"], ticket["head"]
    branch = "kaos/issue-" + str(ticket["number"]) + "-" + rid.lower()
    path = "repos/" + repo
    title = "Fix #" + str(ticket["number"])
    body = (
        f"Refs #{ticket['number']}\n\nKaos reproduced the failing acceptance check twice on {head}. "
        "The project suite and independent acceptance check passed on the combined patch.\n\n"
        f"{len(run['files'])} changed files. {len(run.get('browser', []))} browser scenarios passed. "
        "Screenshots, prompts and logs stay on the reviewer's computer."
    )
    pulls = _gh(path + "/pulls?state=all&head=" + quote(repo.split("/")[0] + ":" + branch, safe=""))
    if pulls:
        if (
            pulls[0]["head"]["repo"]["full_name"].lower() != repo.lower()
            or pulls[0]["base"]["ref"] != base
            or not run.get("draftHead")
            or pulls[0]["head"]["sha"] != run["draftHead"]
        ):
            raise ValueError("Unexpected pull request. Inspect GitHub.")
        service._save(run, draft=pulls[0]["html_url"])
        return run["draft"]
    if not run.get("draftHead"):
        if not run.get("draftBranch"):
            _gh(path + "/git/refs", dict(ref="refs/heads/" + branch, sha=head))
            service._save(run, draftBranch=branch)
        query = "mutation($input:CreateCommitOnBranchInput!){createCommitOnBranch(input:$input){commit{oid}}}"
        payload = dict(
            branch=dict(repositoryNameWithOwner=repo, branchName=branch),
            message=dict(headline=title),
            expectedHeadOid=head,
            fileChanges=dict(additions=files),
        )
        result = _gh("graphql", dict(query=query, variables=dict(input=payload)))
        service._save(run, draftHead=result["data"]["createCommitOnBranch"]["commit"]["oid"])
    if _gh(path + "/branches/" + quote(branch, safe=""))["commit"]["sha"] != run["draftHead"]:
        raise ValueError("Draft branch changed. Inspect GitHub.")
    verify(run["cwd"], ticket)
    pr = _gh(path + "/pulls", dict(base=base, head=branch, title=title, body=body, draft=True))
    service._save(run, draft=pr["html_url"])
    return run["draft"]
