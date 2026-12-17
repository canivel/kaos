"""One owned source file. Kaos gathers its inputs and checks a disposable proposal."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

from kaos.harness import factory_recovery, regression
from kaos.harness.focused import _stop

SOURCE = {
    ".py",
    ".js",
    ".mjs",
    ".jsx",
    ".ts",
    ".tsx",
    ".rs",
    ".go",
    ".java",
    ".kt",
    ".swift",
    ".rb",
}
BLOCK = re.compile(r"```[\w.+-]*[ \t]*\r?\n(.*?)^```", re.S | re.M)


_ADVICE = {
    "dependency": "Check imports and references to other files.",
    "syntax": "Check the file syntax.",
    "interface": "Check the public signature and input and output types.",
    "behavior": "Check the requested behavior on small and boundary inputs.",
    "rule": "Keep the active project check when revising the implementation.",
}


def handoff(backend):
    """Keep the first failed check in view when the model switches to tools."""
    reason = getattr(backend, "_component_failure", None)
    if not reason:
        return None
    from kaos.harness.factory_finish import FileHandoff

    s = backend._session
    run = s.run
    message = "The draft was not applied. " + _ADVICE[reason]
    finish = None
    if (
        not run.get("full_turns")
        and not run.get("issue")
        and run.get("acceptance")
        and run["acceptance"] != run["verify"]
        and getattr(s, "factory_target", None) == s.component["path"]
    ):
        finish = FileHandoff(s.component["path"], s.component["command"])
        message += " Submit the complete assigned file with write_file. Kaos verifies it."
    backend._task_message["content"] += "\n" + message
    s._check_event(note="Continuing with tools. " + message)
    return finish


def _branch_hint(source, case):
    """Point out a possible short circuit. Do not claim the branch actually ran."""
    if not case["file"].endswith(".py"):
        return ""
    import ast

    from kaos.harness.acceptance_examples import equal

    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return ""
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef) or fn.name != case["call"]:
            continue
        for node in fn.body:
            if not isinstance(node, ast.If) or len(node.body) != 1:
                continue
            stmt = node.body[0]
            if not isinstance(stmt, ast.Return) or not isinstance(stmt.value, ast.Constant):
                continue
            value = stmt.value.value
            if type(value) not in (int, bool, str, type(None)) or equal(value, case["expect"]):
                continue
            condition = node.test
            if not isinstance(condition, ast.Compare) or len(condition.ops) != 1:
                continue
            ref = condition.left
            while isinstance(ref, ast.Subscript):
                index = ref.slice
                if isinstance(index, ast.Constant) and index.value == 0:
                    return (
                        f" Inspect line {node.lineno}. This guard can return a conflicting value "
                        "based on the first element. Check the entire sequence. Ensure "
                        "intermediate collections can be empty, including slices and filtered results."
                    )
                ref = ref.value
    return ""


async def attempt(backend, text, path, inputs, command, original, brief, evolved=False, bounded=False, public_case=None):
    """No model-selected paths, commands or tools. Return calls spent even on defer."""
    s = backend._session
    backend._component_failure = None
    if (
        backend.plan
        or backend.depth
        or backend.max_iterations < 2
        or backend.proposal_context is None
        or len(backend.conversation) != 2
        or s.hooks
        or s.team_link
        or s.connectors
        or s.permissions.mode not in ("auto", "ask")
        or Path(path).suffix not in SOURCE
        or len(inputs) > 6
        or s.workspace.check_sandbox not in ("seatbelt", "bwrap", "appcontainer")
    ):
        return None, 0
    from kaos.harness.factory import _existing_file
    from kaos.harness.session import _edit_preview

    root = s.workspace.root
    files = {}
    if re.search(r"\bRead README\.md\b", s.factory_assignment, re.I):
        inputs = [*inputs, "README.md"]
    try:
        for name in dict.fromkeys([path, *inputs]):
            file = root / name
            if Path(name).is_absolute() or ".." in Path(name).parts or file.resolve() != file:
                return None, 0
            if name == path and not file.exists() and not file.is_symlink():
                continue
            if not _existing_file(root, name):
                return None, 0
            if not await s._decide(f"read_file {name}", "read", {"path": name}, tool="read_file"):
                return _stop(backend, "Component read denied.", "cancelled"), 0
            raw = regression._read(root, name)
            # _read also uses empty bytes for unavailable or oversized content.
            # A real empty output is a valid starting point, unlike a missing input.
            if not raw and (name != path or file.stat().st_size != 0):
                return None, 0
            if b"\x00" in raw or len(raw) > 6000:
                return None, 0
            files[name] = raw.decode()
    except (OSError, UnicodeError, RuntimeError):
        return None, 0
    if sum(len(x) for x in files.values()) > 10000:
        return None, 0
    if bounded:
        from kaos.harness.shared import find_secret

        if any(find_secret(name) or find_secret(body) for name, body in files.items()):
            return None, 0
    text = text.replace(original, brief, 1)
    context = "".join(f"\n\n{name}\n```\n{body}\n```" for name, body in files.items())
    # A project guide may tell the worker to inspect the tree or run tools.
    # End the attachment with the actual output contract and current file state.
    if evolved or "README.md" in files:
        state = "Existing file" if path in files else "New file"
        context += (
            f"\n{state}: {path}. Return only its complete source in one code fence. No tools."
        )
    if any(name != path and Path(name).suffix in SOURCE for name in files):
        context += "\nImport any dependencies you use."
    messages = [
        {
            "role": "system",
            "content": (
                f"Return the complete source for {path} in one fenced code block. "
                "Preserve the public API. Kaos runs verification. Reply DEFER if you need tools."
                + backend.proposal_context
            ),
        },
        {"role": "user", "content": text + context},
    ]
    s._check_event(note=f"Drafting {path} from {len(files)} supplied files.")
    for calls in range(1, min(3, backend.max_iterations)):
        if backend._cancelled:
            return "cancelled", calls - 1
        if s._budget_gate():
            return "budget", calls - 1
        config = backend._config()
        if bounded:
            config = {**config, "max_tokens": min(1200, config.get("max_tokens") or 1200)}
        response = await backend._guard(
            backend.router.route(agent_id=s.agent_id, messages=messages, tools=[], config=config)
        )
        s._add_usage(response)
        if backend._cancelled:
            return "cancelled", calls
        block = BLOCK.fullmatch((response.content or "").strip())
        if (
            response.tool_calls
            or response.stop_reason not in ("stop", "completed", "end_turn")
            or not block
            or "```" in block[1]
            or not block[1].strip()
            or "\0" in block[1]
            or len(block[1].encode()) > 12000
            or block[1] == files.get(path)
        ):
            return None, calls
        content = block[1]
        if bounded and path.endswith(".py"):
            from kaos.harness.factory_inputs import unbound_module

            siblings = [Path(name).stem for name in inputs if name.endswith(".py")
                        and Path(name).parent == Path(path).parent]
            if unbound_module(content, siblings):
                backend._component_failure = "dependency"
                return None, calls
        if evolved and getattr(s, "specialist_repair", None):
            from kaos.harness.evolution_repair import proposal

            content = proposal(s, path, content)
            if content == files.get(path) or len(content.encode()) > 12000:
                return None, calls
        detail = {"path": path, "content": content}
        if not await s._decide(
            f"Apply {path} if verification passes",
            "edit",
            detail,
            tool="write_file",
            preview=_edit_preview("write_file", detail, s.workspace),
        ):
            return _stop(backend, "Component write denied.", "cancelled"), calls
        if evolved:
            from kaos.harness.evolution import conflicts

            problems = conflicts(s, path, content)
            if problems:
                backend._component_failure = backend._component_failure or "rule"
                s._check_event(note="Draft violates a project check. Requesting a correction.")
                messages.extend(
                    [
                        {"role": "assistant", "content": f"```\n{content}\n```"},
                        {
                            "role": "user",
                            "content": "Project check failed. Repair this file.\n"
                            + "\n".join(problems),
                        },
                    ]
                )
                continue
        if not await regression._permit(s, command, "Verify proposed component"):
            return _stop(backend, "Component verification denied.", "cancelled"), calls
        change = (
            {"replacement": (path, files[path].encode(), content.encode())}
            if path in files
            else {"overlay": (path, content.encode())}
        )
        check = await backend._guard(
            asyncio.to_thread(regression._run, s.workspace, s.start_snapshot, command, **change)
        )
        if backend._cancelled:
            return "cancelled", calls
        regression.require_tests(check)
        if bounded and check.returncode:
            backend._component_failure = factory_recovery.failure_kind(check.output)
            return None, calls
        if (bounded and check.returncode == 0 and calls == 1 and public_case
                and public_case["file"] == path and "replacement" in change):
            # A retry can pass smoke while repeating the same public failure.
            # Use one existing draft slot. Never pass runtime output to the model.
            from kaos.harness import acceptance_examples

            evidence = await backend._guard(acceptance_examples.evaluate(
                s, s.start_snapshot, [dict(number=1, examples=[public_case])],
                lambda: None, replacement=change["replacement"],
            ))
            if backend._cancelled or s.permissions.last_refusal:
                return _stop(backend, "Public check cancelled.", "cancelled"), calls
            if len(evidence) == 1 and evidence[0]["status"] == "failed":
                backend._component_failure = "behavior"
                messages.extend([
                    {"role": "assistant", "content": f"```\n{content}\n```"},
                    {"role": "user", "content": "This draft still fails the supplied project assertion. "
                     "Trace it through every branch, including early returns."
                     + _branch_hint(content, public_case)
                     + " Correct the algorithm for all inputs and return the complete file."},
                ])
                continue
        if check.returncode == 0:
            s.workspace.write_text(path, content)
            s._check_event(note=f"Verified {path} in an isolated copy.")
            return _stop(backend, f"Verified {path}.", "end_turn"), calls
        reason = factory_recovery.failure_kind(check.output)
        backend._component_failure = backend._component_failure or reason
        s._check_event(note=f"Verification failed for {path}. " + _ADVICE[reason])
        messages.extend(
            [
                {"role": "assistant", "content": f"```\n{content}\n```"},
                {
                    "role": "user",
                    "content": "Verification failed. Repair this file or reply DEFER.\n"
                    + _ADVICE[reason],
                },
            ]
        )
    return None, calls
