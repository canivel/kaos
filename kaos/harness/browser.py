"""Owner-supplied interaction tests for trusted static applications."""

from contextlib import nullcontext
import json
from kaos.harness import fixture_server
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from kaos.harness.workspace import _kaos_home

VERSION = "1.66.0"
KEY = "factory.browser.v1"


def validate(spec):
    if not isinstance(spec, dict) or set(spec) - {
        "name",
        "page",
        "steps",
        "dropFirstUpload",
        "services",
    }:
        raise ValueError("Supply a browser scenario with name, page and steps.")
    if "services" in spec:
        fixture_server.services(spec["services"])
    name, page, steps = (spec.get(k) for k in ("name", "page", "steps"))
    if not isinstance(name, str) or not name.isprintable() or not 1 <= len(name.strip()) <= 80:
        raise ValueError("Choose a scenario name up to 80 characters.")
    if (
        not isinstance(page, str)
        or not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_./-]{0,180}\.html", page)
        or any(p.startswith(".") or not p for p in page.split("/"))
    ):
        raise ValueError("Choose a relative HTML file in this project.")
    if type(spec.get("dropFirstUpload", False)) is not bool:
        raise ValueError("dropFirstUpload must be boolean.")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 12:
        raise ValueError("Provide 1 to 12 browser steps.")
    for step in steps:
        if not isinstance(step, dict):
            raise ValueError("Expected a browser action.")
        if set(step) == {"uploads"} and type(step["uploads"]) is int and 1 <= step["uploads"] <= 50:
            continue
        if (
            set(step) not in ({"fill", "value"}, {"click"}, {"expect", "text"})
            or not all(
                isinstance(v, str) and 1 <= len(v) <= 200 and v.isprintable() for v in step.values()
            )
            or not re.fullmatch(
                r"[#.][a-zA-Z][\w-]*", step.get("fill") or step.get("click") or step.get("expect")
            )
        ):
            raise ValueError(
                "Use fill/value, click, expect/text with #id or .class, or an upload count."
            )
    if not ({"expect", "uploads"} & steps[-1].keys()):
        raise ValueError("End the scenario with a visible text or upload assertion.")
    return json.loads(json.dumps(spec))


def _runtime(tool):
    # Resolve outside the repository, including when started from Finder.
    paths = [p for p in os.get_exec_path() if os.path.isabs(p)]
    paths += ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"]
    exe = shutil.which(tool, path=os.pathsep.join(paths))
    if not exe:
        raise ValueError("Install Node.js with npm and Google Chrome for browser checks.")
    return Path(exe).absolute()


def _package():
    return _kaos_home().resolve() / "browser" / VERSION / "node_modules" / "playwright-core"


def _env(node):
    env = {
        k: os.environ[k]
        for k in (
            "HOME",
            "USERPROFILE",
            "SYSTEMROOT",
            "TEMP",
            "TMP",
            "LOCALAPPDATA",
            "PROGRAMFILES",
            "PROGRAMFILES(X86)",
        )
        if k in os.environ
    }
    env["PATH"] = os.pathsep.join((str(node.parent), os.defpath))
    return env


def install():
    pkg = _package()
    base = pkg.parents[1]
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    node = _runtime("node")
    npm = (
        node.parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
        if os.name == "nt"
        else _runtime("npm").resolve()
    )
    with tempfile.TemporaryDirectory() as tmp:
        _install(node, npm, base, tmp)
    return {"installed": VERSION}


def _install(node, npm, base, tmp):
    try:
        subprocess.run(
            [
                str(node),
                str(npm),
                "install",
                "--ignore-scripts",
                "--no-audit",
                "--no-fund",
                "--prefix",
                str(base),
                "playwright-core@" + VERSION,
            ],
            cwd=tmp,
            env=_env(node),
            check=True,
            timeout=120,
            capture_output=True,
        )
    except subprocess.SubprocessError as exc:
        raise ValueError(
            "npm could not install the browser runner. Check your connection and Node installation."
        ) from exc


def _assets(ws, snapshot, spec):
    assets = {}
    total = 0
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        ws._checkout_snapshot(snapshot, root)
        for path in root.rglob("*"):
            rel = path.relative_to(root)
            if (
                path.suffix.lower() not in {".html", ".js", ".mjs", ".css", ".svg"}
                or any(p.startswith(".") for p in rel.parts)
                or not path.is_file()
                or path.resolve() != path
            ):
                continue
            total += path.stat().st_size
            if total > 8_000_000 or len(assets) >= 400:
                raise ValueError("Browser fixtures support up to 400 static files and 8 MB.")
            assets[rel.as_posix()] = path.read_text(encoding="utf-8")
    if spec["page"] not in assets:
        raise ValueError("Browser entry page missing from snapshot.")
    return assets


def run(ws, snapshot, spec):
    spec = validate(spec)
    node, pkg = _runtime("node"), _package()
    if any(p.resolve().is_relative_to(ws.root) for p in (node, pkg)):
        raise ValueError("Keep Node and Kaos browser dependencies outside this project.")
    if (
        not (pkg / "package.json").is_file()
        or json.loads((pkg / "package.json").read_text())["version"] != VERSION
    ):
        raise ValueError("Install the browser runner with kaos factory browser-install --approve")
    data = dict(spec=spec, assets=_assets(ws, snapshot, spec))
    script = (Path(__file__).parents[1] / "ui" / "static" / "scenario.cjs").read_text(
        encoding="utf-8"
    )
    server = (
        fixture_server.serve(data.pop("assets"), spec)
        if "services" in spec
        else nullcontext((None, None))
    )
    with tempfile.TemporaryDirectory() as tmp, server as (live, metrics):
        data["live"] = live
        try:
            result = subprocess.run(
                [str(node), "-e", script, str(pkg)],
                input=json.dumps(data).encode(),
                capture_output=True,
                timeout=45,
                env=_env(node),
                cwd=tmp,
                check=True,
            )
            report = json.loads(result.stdout)
            if metrics is not None:
                report["service"] = metrics.copy()
                if report["steps"] and report["steps"][-1]["action"] == "uploads":
                    report["passed"] &= metrics["saved"] == report["steps"][-1]["target"]
            return report
        except (subprocess.SubprocessError, ValueError) as exc:
            raise ValueError(
                "Browser check could not run. Check Google Chrome, Node and the scenario."
            ) from exc


def library(afs, scope, active=True):
    rows = afs.conn.execute(
        "SELECT value FROM state WHERE key=? AND json_extract(value,'$.scope')=? ORDER BY updated_at DESC,agent_id DESC",
        (KEY, scope),
    )
    return [
        item
        for row in rows
        if (item := json.loads(row[0])) and (not active or item["status"] == "active")
    ]


def status(afs, scope, rid, state):
    record = afs.get_state_or(rid, KEY)
    if not record or record["scope"] != scope or state not in ("active", "retired"):
        raise ValueError("Unknown project scenario or state.")
    if state == "active" and any(
        r["id"] != rid and r["spec"]["name"] == record["spec"]["name"] for r in library(afs, scope)
    ):
        raise ValueError("Retire the other scenario with this name first.")
    record["status"] = state
    afs.set_state(rid, KEY, record)
    return record


def summary(result):
    # A click can return before its fetch reaches the server. Only compare
    # counters at an assertion, after the action has completed.
    return [
        (s["action"], s["passed"], s["requests"], s["saved"])
        if s["action"] in ("uploads", "expect")
        else (s["action"], s["passed"])
        for s in result["steps"]
    ]


def compare(ws, base, after, spec):
    """Only a stable assertion failure on the old tree earns a new scenario."""
    old = run(ws, base, spec)
    new = run(ws, after, spec)
    assertion = old["steps"][-1]["action"] in ("expect", "uploads")
    qualified = False
    if not old["passed"] and assertion and new["passed"]:
        repeat = run(ws, base, spec)
        control = run(ws, after, spec)
        if (
            not control["passed"]
            or summary(control) != summary(new)
            or summary(repeat) != summary(old)
        ):
            raise ValueError("Browser results varied between repeated runs. Check the scenario.")
        qualified = True
    return dict(name=spec["name"], before=old, after=new, qualified=qualified)
