"""Pin an existing private release branch and its read-only Kaos workflow.

The trusted desktop approves a specific tree already on GitHub. No model data,
working tree, shell command or repository checkout enters this path.
"""

import base64
import hashlib
import re
from urllib.parse import quote

import yaml

from .live_health import providers
from .actions_delivery import PrivateActions, github, require

STAGES = PrivateActions.stages


def branch(value):
    require(
        isinstance(value, str)
        and len(value) <= 180
        and all(
            re.fullmatch(r"[\w-][\w.-]*", part) and not part.endswith((".", ".lock"))
            for part in value.split("/")
        )
        and ".." not in value
        and value not in STAGES
        and not value.startswith("kaos/"),
        "Choose a separate source branch.",
    )
    return value


def check_workflow(raw):
    require(len(raw) < 65536, "The workflow is too large to inspect.")
    try:
        doc = yaml.safe_load(raw)
        trigger = doc.get("on", doc.get(True))
        inputs = trigger["workflow_dispatch"]["inputs"]
        require(
            set(inputs) == {"candidate", "digest", "base", "ticket"}
            and set(trigger) == {"workflow_dispatch"}
            and doc["run-name"] == "Kaos delivery ${{ inputs.ticket }}",
            "Use the Kaos dispatch inputs and run name.",
        )
        jobs = doc["jobs"]
        require(
            set(jobs) == {"ci", *STAGES} and doc["permissions"] == {"contents": "read"},
            "Choose the read-only Kaos delivery workflow.",
        )
        for name, previous in zip(["ci", *STAGES], [None, "ci", "dev", "staging"]):
            job = jobs[name]
            names = [step.get("name") for step in job["steps"]]
            require(
                job.get("needs") == previous
                and "permissions" not in job
                and "if" not in job
                and "continue-on-error" not in job
                and "strategy" not in job
                and "Verify candidate" in names
                and all(
                    "continue-on-error" not in step and "if" not in step for step in job["steps"]
                )
                and (
                    not previous
                    or (job.get("environment") == name and names[-1] == "Confirm Kaos promotion")
                ),
                "Each environment needs ordered verification and promotion checks.",
            )
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, yaml.YAMLError) as e:
        raise ValueError("Choose a compatible Kaos deployment workflow.") from e


def inspect(repo, source, workflow="kaos.yml", *, api=github):
    source = branch(source)
    require(
        isinstance(repo, str) and isinstance(workflow, str), "Choose a repository and workflow."
    )
    client = PrivateActions(
        repo, 1, "0" * 40, "0" * 40, lambda *_: False, workflow=workflow, api=api
    )
    call = client.call
    info = call()
    require(
        info["full_name"] == repo
        and info["private"] is True
        and not info["archived"]
        and info["default_branch"] == "main"
        and info["permissions"]["push"] is True,
        "Choose a writable private repository with main as its default branch.",
    )

    def head(name):
        return call("git/ref/heads/" + quote(name, safe="/"))["object"]["sha"]

    pin = head("main")
    active = call(client.workflow)
    require(
        active["path"] == client.path and active["state"] == "active",
        "Enable your Kaos workflow on main.",
    )
    raw = call("contents/" + client.path + "?ref=" + pin)
    require(raw["type"] == "file" and raw["encoding"] == "base64", "Check your workflow file.")
    workflow_bytes = base64.b64decode(raw["content"])
    check_workflow(workflow_bytes)
    environments = call("environments?per_page=100")["environments"]
    require(
        set(STAGES) <= {item["name"] for item in environments},
        "Create the dev, staging and prod environments in GitHub first.",
    )
    bases = {stage: head(stage) for stage in STAGES}
    origin = call("git/commits/" + bases["prod"])["tree"]["sha"]
    for previous in set(bases.values()) - {bases["prod"]}:
        require(
            call("git/commits/" + previous)["tree"]["sha"] == origin,
            "Environment contents differ. Reconcile the branches before releasing.",
        )
    revision = pin if source == "main" else head(source)
    checks = []
    if workflow_bytes.startswith(b"# Managed by Kaos"):
        from . import deployment_setup

        require(
            workflow_bytes == deployment_setup.template().encode(),
            "Managed workflow changed. Review it first.",
        )
        checks = deployment_setup.source_checks(
            call, revision, source, deployment_setup.inventory(call, pin, source)
        )
        require(
            all(c["state"] == "success" for c in checks), "Wait for GitHub checks on this revision."
        )
    tree = call("git/commits/" + revision)["tree"]["sha"]
    require(tree != origin, "This version is already deployed.")

    def entries(sha):
        result = call("git/trees/" + sha)
        require(not result["truncated"], "Cannot verify the entire release tree.")
        return {row["path"]: row for row in result["tree"]}

    old, new = entries(origin), entries(tree)
    if old.get(".github") != new.get(".github"):
        # The managed workflow may have been added to main after the baseline
        # was cut. Accept only that exact addition, never a second configuration edit.
        require(
            workflow_bytes.startswith(b"# Managed by Kaos") and ".github" in new,
            "Release GitHub configuration separately.",
        )

        def subtree(root, name):
            if name not in root:
                return {}
            require(root[name]["type"] == "tree", "Invalid GitHub directory.")
            return entries(root[name]["sha"])

        before, after = subtree(old, ".github"), subtree(new, ".github")
        old_files, new_files = subtree(before, "workflows"), subtree(after, "workflows")

        def without(items, key):
            return {k: v for k, v in items.items() if k != key}

        item = new_files.get(workflow, {})
        require(
            without(before, "workflows") == without(after, "workflows")
            and workflow not in old_files
            and without(new_files, workflow) == old_files
            and item.get("mode") == "100644"
            and item.get("sha") == raw["sha"],
            "Release GitHub configuration separately.",
        )
        require(
            without(old, ".github") != without(new, ".github"),
            "Only setup changed. Choose a branch with application changes.",
        )
    # Existing static-site workflows validate the HTML bytes. Other projects
    # get a deterministic fingerprint of the immutable Git tree.
    if "index.html" in new:
        page = new["index.html"]
        require(
            page["mode"] == "100644" and page["size"] <= 512000,
            "Choose an ordinary HTML entry page under 500 KB.",
        )
        blob = call("git/blobs/" + page["sha"])
        digest = hashlib.sha256(base64.b64decode(blob["content"])).hexdigest()
    else:
        digest = hashlib.sha256(tree.encode()).hexdigest()
    changed = sorted(name for name in set(old) | set(new) if old.get(name) != new.get(name))
    return dict(
        repo=repo,
        repo_id=info["id"],
        source=source,
        revision=revision,
        workflow=workflow,
        main=pin,
        bases=bases,
        tree=tree,
        origin=origin,
        digest=digest,
        checks=checks,
        changed=changed[:20],
        count=len(changed),
        providers=providers(new),
    )


def client(plan, api=github, checkpoint=None):
    return PrivateActions(
        plan["repo"],
        plan["repo_id"],
        plan["main"],
        plan["bases"]["prod"],
        lambda tree, digest: (tree, digest) == (plan["tree"], plan["digest"]),
        workflow=plan["workflow"],
        bases=plan["bases"],
        api=api,
        checkpoint=checkpoint,
    )
