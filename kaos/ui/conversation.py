"""Build a chat branch from visible messages, without replaying actions or changing files."""

from kaos.harness.attachments import read_files


def message(row):
    return {
        "role": row["role"],
        "text": row.get("text", ""),
        **({"files": row["files"]} if row.get("files") else {}),
    }


def history(rows):
    return [
        dict(
            seq=i,
            type="history",
            at=0,
            data=message(row),
        )
        for i, row in enumerate(rows)
    ]


def branch(desk, request):
    if not isinstance(request, dict) or type(request.get("seq")) is not int:
        raise ValueError("Choose a message to fork.")
    parent, seq = request.get("id"), request["seq"]
    if not isinstance(parent, str):
        raise ValueError("Choose a conversation.")
    live = desk.conversations.get(parent)
    if live:
        if live.busy or (live.finishing and not live.closed):
            raise ValueError("Wait for the current reply to finish before forking.")
        cwd, agent, events = live.cwd, live.agent, live.events
        mode = live.session.permissions.mode
    else:
        row = desk.afs.conn.execute(
            "SELECT backend FROM harness_sessions WHERE session_id=?", (parent,)
        ).fetchone()
        if not row:
            raise ValueError("The original conversation is no longer available.")
        cwd = desk.afs.status(parent)["config"]["cwd"]
        agent = row[0].removeprefix("acp:")
        mode = desk.afs.get_state_or(parent, "desk_mode", "ask")
        previous = desk.afs.get_state_or(parent, "desk_fork", {})
        events = history(
            previous.get("messages", []) + desk.afs.get_state_or(parent, "transcript", [])
        )
    if seq < 0 or seq >= len(events) or events[seq]["type"] not in ("history", "user", "text"):
        raise ValueError("Refresh the conversation and choose a message.")
    rows = []
    streaming = False
    for e in events[: seq + 1]:
        kind, d = e["type"], e["data"]
        if kind in ("user", "history"):
            streaming = False
            rows.append({"role": "user" if kind == "user" else d["role"], "text": d["text"]})
        elif kind in ("turn_start", "tool_call", "ask", "plan", "project_check", "consensus"):
            # The renderer starts a new reply after these cards.
            streaming = False
        elif kind == "text":
            if not streaming:
                rows.append({"role": "assistant", "text": ""})
            rows[-1]["text"] += d.get("text", "")
            streaming = True
        elif kind == "text_discard" and streaming:
            rows.pop()
            streaming = False
    if not rows or rows[-1]["text"] != request.get("original"):
        raise ValueError("The message changed. Reopen the conversation to fork it.")
    if request.get("edit"):
        if rows[-1]["role"] != "user":
            raise ValueError("You can only edit your own messages.")
        rows.pop()
    # Keep the branch preview exact. Never silently truncate the selected message.
    kept = []
    remaining = 24000
    for row in reversed(rows):
        if len(row["text"]) > remaining or len(kept) >= 20:
            if not kept:
                raise ValueError("This message is too large to fork. Quote a selection instead.")
            break
        kept.append(row)
        remaining -= len(row["text"])
    return (
        cwd,
        agent,
        dict(parent=parent, mode=mode, messages=kept[::-1], omitted=len(rows) - len(kept)),
    )


def context(body, text):
    ctx = read_files(body.get("files", []))
    if ctx.names or "fork" in body:
        if not text.strip() or text.lstrip().startswith("/"):
            raise ValueError(
                "Add a message for a single agent. Commands cannot carry attachments or start forks."
            )
        return ctx
    return None
