"""Bounded, read-only summary of a combined Factory build. No extra model call."""

import json
import re


def _text(root, name, files):
    if name not in files:
        return ""
    if isinstance(root, dict):
        return root.get(name, "")
    path = root / name
    try:
        if path.resolve() == path and path.is_file() and path.stat().st_size <= 256_000:
            return path.read_text(encoding="utf-8", errors="replace")
    except (OSError, RuntimeError):
        pass
    return ""


def _plain(text, size):
    return " ".join(re.sub(r"[*`#]", "", text).split())[:size] if isinstance(text, str) else ""


def _supports_ws(spec):
    # Preview only if the pinned dependency satisfies the requested version.
    match = re.fullmatch(r"([~^]?)8\.(\d{1,3})\.(\d{1,3})", str(spec))
    if not match:
        return False
    minor, patch = int(match[2]), int(match[3])
    if match[1] == "^":
        return (minor, patch) <= (23, 2)
    if match[1] == "~":
        return minor == 23 and patch <= 2
    return (minor, patch) == (23, 2)


def describe(root, run, output):
    files = run["files"]
    doc = _text(root, "README.md", files)
    try:
        pkg = json.loads(_text(root, "package.json", files) or "{}")
    except (ValueError, RecursionError):
        pkg = {}
    pkg = pkg if isinstance(pkg, dict) else {}
    scripts = pkg.get("scripts")
    start = scripts.get("start") if isinstance(scripts, dict) else None
    entry = next(
        (
            p
            for p in ["index.html", "public/index.html", "dist/index.html", "web/index.html"]
            if _text(root, p, files)
        ),
        None,
    )
    html = _text(root, entry, files) if entry else ""
    name = re.search(r"^#\s+([^\n]+)", doc, re.M) or re.search(
        r"<title[^>]*>([^<]+)</title>", html, re.I
    )
    title = _plain(name.group(1) if name else "", 84)
    if not title or title.casefold().strip(".… ") in ("loading", "untitled"):
        title = _plain(pkg.get("name"), 84)
    intro = ""
    if doc.startswith("# "):
        block = doc.partition("\n")[2].strip().split("\n\n")[0]
        if not block.startswith(("#", "```", "!", "[", "|")):
            intro = _plain(block, 360)
    intro = intro or _plain(pkg.get("description"), 260)
    controls = []
    table = re.search(r"^##+ (?:Controls|How to play)\s*\n((?:\|[^\n]+\n?)+)", doc, re.M | re.I)
    if table:
        for line in table.group(1).splitlines()[2:10]:
            cells = [_plain(c, 80) for c in line.strip("|").split("|")]
            if len(cells) >= 2:
                controls.append(cells[:3])
    skipped = [
        line.strip()[:165]
        for line in output.splitlines()
        if re.search(
            r"^\s*(?:SKIP(?:PED)?\b|ℹ skipped [1-9])|\b[1-9]\d* skipped\b|skipped=[1-9]", line, re.I
        )
    ][:4]
    server = re.fullmatch(
        r"node (?:\./)?((?:server/)?(?:index|server|app)\.(?:js|mjs|cjs))",
        start if isinstance(start, str) else "",
    )
    js = server[1] if server and server[1] in files else None
    dependencies = pkg.get("dependencies", {})
    runtime = "none"
    if js and entry and isinstance(dependencies, dict) and set(dependencies) <= {"ws"}:
        if not dependencies:
            runtime = "node"
        elif _supports_ws(dependencies["ws"]):
            runtime = "node-ws"
    elif entry and not start and not pkg.get("dependencies") and not pkg.get("devDependencies"):
        runtime = "static"
    from kaos.harness.factory_targets import example, target

    runtime = target(files, lambda path: _text(root, path, files)) or runtime
    if runtime in ("app.py", "server.py", "python-web"):
        js = "kaos_web.py" if runtime == "python-web" else runtime
        runtime = "python-web"
    game = bool(re.search(r"\b(game|multiplayer|co-op)\b", run.get("goal", "") + " " + intro, re.I))
    runtimes = [runtime]
    if runtime == "ios" and any(name.split("/")[-1] == "MainActivity.java" for name in files):
        runtimes.append("android")
    steps = re.search(
        r"^##+ (?:install and run|getting started|quick ?start|how to run|run|launch|setup|preview)\s*\n(.*?)(?=^##|\Z)",
        doc,
        re.I | re.M | re.S,
    )
    from kaos.harness.factory_modules import receipt

    return dict(
        handoffs=receipt(run.get("workers", [])),
        instructions=steps[1].strip()[:900] if steps else "",
        runtimes=runtimes,
        example=example(runtime, _text(root, "kaos_input.json", files)),
        title=title,
        description=intro,
        controls=controls,
        skipped=skipped,
        entry=entry,
        runtime=runtime,
        server=js,
        game=game,
        has_start=bool(start),
        readme=bool(doc),
    )


def status(run):
    """Safe metadata for the scoped read-only MCP surface."""
    info = run.get("result", {})
    return dict(
        **({"review_steps": len(info["handoffs"])} if info.get("handoffs") else {}),
        files_changed=len(run.get("files", [])),
        preview=info.get("runtime", "none"),
        skipped_checks=len(info.get("skipped", [])),
        applied=run["state"] == "applied",
        generated_test=bool((run.get("simple") or {}).get("generated_test")),
    )


def legacy(run):
    """Read only new file contents from an older verified patch, never from the user's current files."""
    docs = {}
    for block in run.get("patch", "").split("diff --git ")[1:]:
        match = re.search(
            r"^--- /dev/null\n\+\+\+ b/(README\.md|package\.json|(?:public/|web/|dist/)?index\.html)\n",
            block,
            re.M,
        )
        if match and len(block) < 256000:
            docs[match[1]] = "\n".join(
                line[1:] for line in block[match.end() :].splitlines() if line.startswith("+")
            )
    return describe(docs, run, run.get("output", ""))
