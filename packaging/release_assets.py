"""Verify release inputs, then attach only the four final installers and their aliases."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import tomllib

REPO = "canivel/kaos"
VERSION = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True).strip()


def api(path):
    return json.loads(gh("api", f"repos/{REPO}/{path}"))


def authorize(run, main, version, tag_sha):
    """Do not accept a matching branch name, a fork or an unrelated workflow."""
    if not (
        run["head_repository"]["full_name"] == REPO
        and run["path"] == ".github/workflows/package.yml"
        and run["conclusion"] == "success"
        and main["protected"]
        and run["head_sha"] == main["commit"]["sha"]
        and re.fullmatch("[0-9a-f]{40}", run["head_sha"])
        and VERSION.fullmatch(version)
    ):
        raise ValueError("Untrusted build or invalid version")
    name = run["head_branch"]
    if name == "main" and run["event"] == "workflow_dispatch":
        return ""
    if (
        name not in ("v" + version, "desktop-v" + version)
        or run["event"] not in ("push", "workflow_dispatch", "release")
        or tag_sha != run["head_sha"]
    ):
        raise ValueError("Tag, package version and tested commit must match")
    return name


def wait_for_ci(sha):
    for _ in range(60):
        checks = api(
            f"actions/workflows/ci.yml/runs?branch=main&event=push&head_sha={sha}&per_page=1"
        )
        if not checks["workflow_runs"]:
            raise ValueError("No main CI run for this commit")
        latest = checks["workflow_runs"][0]
        if latest["head_sha"] != sha or latest["head_branch"] != "main":
            raise ValueError("Incorrect CI run")
        if latest["status"] == "completed":
            if latest["conclusion"] != "success":
                raise ValueError("Main CI failed")
            return
        time.sleep(30)
    raise TimeoutError("Main CI is not complete")


def validate(run_id):
    run = api(f"actions/runs/{int(run_id)}")
    main = api("branches/main")
    sha = run["head_sha"]
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Invalid commit")
    # Require a build from protected main. Nothing from the triggering run
    # executes in the signing job. The signer comes from the default branch.
    version = tomllib.loads(
        gh(
            "api",
            f"repos/{REPO}/contents/pyproject.toml?ref={sha}",
            "-H",
            "Accept: application/vnd.github.raw+json",
        )
    )["project"]["version"]
    tag = run["head_branch"]
    target = None
    if tag in ("v" + version, "desktop-v" + version):
        target = api("commits/refs/tags/" + tag)["sha"]
    name = authorize(run, main, version, target)
    wait_for_ci(sha)
    return {"version": version, "tag": name, "sha": sha}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(source, dest, version):
    if not VERSION.fullmatch(version):
        raise ValueError("Unexpected version")
    dest.mkdir(exist_ok=False, parents=True)
    for folder, filename in [
        ("signed-arm64", f"KAOS-{version}-macos-arm64.dmg"),
        ("signed-x86_64", f"KAOS-{version}-macos-x86_64.dmg"),
        ("kaos-windows-latest", f"KAOS-Setup-{version}.exe"),
        ("kaos-ubuntu-22.04", f"kaos-{version}-linux-x86_64"),
    ]:
        file = source / folder / filename
        if file.is_symlink() or not file.is_file() or file.stat().st_size == 0:
            raise ValueError(f"Missing installer {filename}")
        shutil.copyfile(file, dest / filename)
        shutil.copyfile(file, dest / filename.replace("-" + version, ""))


def attach(folder, tag, version, sha):
    if (
        tag not in ("v" + version, "desktop-v" + version)
        or api("commits/refs/tags/" + tag)["sha"] != sha
    ):
        raise ValueError("Release tag changed")

    def release():
        return json.loads(
            gh("release", "view", tag, "--repo", REPO, "--json", "assets,isDraft,tagName")
        )

    try:
        record = release()
    except subprocess.CalledProcessError:
        gh("release", "create", tag, "--repo", REPO, "--draft", "--verify-tag", "--generate-notes")
        record = release()
    current = {a["name"]: a["digest"] for a in record["assets"]}
    assets = {p.name: "sha256:" + digest(p) for p in folder.iterdir()}
    if set(assets).issubset(current) and "SHA256SUMS" in current:
        print("Release already has all installers. No files replaced.")
        return
    for name in current.keys() & assets.keys():
        if current[name] != assets[name]:
            raise ValueError(f"Conflicting release file {name}. No files overwritten.")
    # Include existing updater assets in the new manifest.
    expected = {**current, **assets}
    expected.pop("SHA256SUMS", None)
    if not all(
        re.fullmatch(r"[A-Za-z0-9_.-]+", k) and re.fullmatch("sha256:[0-9a-f]{64}", v or "")
        for k, v in expected.items()
    ):
        raise ValueError("Missing or invalid GitHub asset digest")
    manifest = folder / "SHA256SUMS"
    manifest.write_text("".join(f"{v[7:]}  {k}\n" for k, v in sorted(expected.items())))
    # Upload new assets together. Never overwrite any installer, even on a retry.
    missing = [str(folder / name) for name in sorted(assets.keys() - current.keys())]
    if missing:
        gh("release", "upload", tag, *missing, "--repo", REPO)
    gh("release", "upload", tag, str(manifest), "--repo", REPO, "--clobber")
    expected["SHA256SUMS"] = "sha256:" + digest(manifest)
    if {a["name"]: a["digest"] for a in release()["assets"]} != expected:
        raise ValueError("Release assets did not match the manifest")
    if tag.startswith("v") and record["isDraft"]:
        gh("release", "edit", tag, "--repo", REPO, "--draft=false")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("validate", "attach"))
    args = parser.parse_args()
    info = validate(os.environ["PACKAGE_RUN"])
    if args.step == "validate":
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            for key, value in info.items():
                print(f"{key}={value}", file=out)
    elif info["tag"]:
        prepare(Path("inputs"), Path("ready"), info["version"])
        attach(Path("ready"), **info)
