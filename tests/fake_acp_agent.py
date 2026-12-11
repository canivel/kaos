"""A deterministic ACP agent for tests. Speaks just enough of the protocol.

Behaviour is driven by environment variables so each test (and each
consensus candidate) can script it:
  FAKE_ACTIONS     JSON list of {"write": [path, content]} | {"say": text} |
                   {"fail_tool": title}
  FAKE_REFLECTION  JSON object returned for the reflection prompt
  FAKE_REVIEW      JSON object returned for the review prompt
  FAKE_JUDGE       JSON object returned for the judge prompt
  FAKE_REVISE      JSON list of actions run when asked to revise / cross-revise
"""
import json
import os
import sys

_id = 0
_sessions = {}


def send(msg):
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def request(method, params):
    global _id
    _id += 1
    rid = f"a{_id}"
    send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
    while True:
        line = sys.stdin.readline()
        if not line:
            sys.exit(0)
        msg = json.loads(line)
        if msg.get("id") == rid:
            return msg.get("result")


def update(sid, upd):
    send({"jsonrpc": "2.0", "method": "session/update",
          "params": {"sessionId": sid, "update": upd}})


def say(sid, text):
    update(sid, {"sessionUpdate": "agent_message_chunk",
                 "content": {"type": "text", "text": text}})


def run_actions(sid, cwd, actions, n):
    for i, act in enumerate(actions):
        tcid = f"t{n}-{i}"
        if "sleep" in act:
            import time
            time.sleep(float(act["sleep"]))
        elif "say" in act:
            say(sid, act["say"])
        elif "write" in act:
            path, content = act["write"]
            update(sid, {"sessionUpdate": "tool_call", "toolCallId": tcid,
                         "title": f"Write {path}", "kind": "edit", "status": "pending",
                         "rawInput": {"path": path}})
            res = request("session/request_permission", {
                "sessionId": sid,
                "toolCall": {"toolCallId": tcid, "title": f"Write {path}", "kind": "edit"},
                "options": [{"optionId": "ok", "name": "Allow", "kind": "allow_once"},
                            {"optionId": "no", "name": "Reject", "kind": "reject_once"}]})
            outcome = (res or {}).get("outcome", {})
            if outcome.get("optionId") == "ok":
                full = os.path.join(cwd, path)
                os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
                with open(full, "w") as f:
                    f.write(content)
                update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": tcid,
                             "status": "completed",
                             "content": [{"type": "content",
                                          "content": {"type": "text", "text": "written"}}]})
            else:
                update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": tcid,
                             "status": "failed",
                             "content": [{"type": "content",
                                          "content": {"type": "text", "text": "denied"}}]})
                say(sid, "DENIED ")
        elif "fail_tool" in act:
            update(sid, {"sessionUpdate": "tool_call", "toolCallId": tcid,
                         "title": act["fail_tool"], "kind": "execute", "status": "pending"})
            update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": tcid,
                         "status": "failed",
                         "content": [{"type": "content",
                                      "content": {"type": "text", "text": "boom"}}]})


def env_json(name, default):
    raw = os.environ.get(name)
    return json.loads(raw) if raw else default


def main():
    n = 0
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        method, rid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": 1, "agentCapabilities": {"loadSession": False},
                "agentInfo": {"name": "fake", "version": "0"}, "authMethods": []}})
        elif method == "session/new":
            sid = f"s{len(_sessions) + 1}"
            _sessions[sid] = params.get("cwd")
            send({"jsonrpc": "2.0", "id": rid, "result": {"sessionId": sid}})
        elif method == "session/prompt":
            n += 1
            sid = params["sessionId"]
            cwd = _sessions[sid]
            text = "".join(b.get("text", "") for b in params.get("prompt", []))
            if "KAOS reflection" in text:
                say(sid, json.dumps(env_json("FAKE_REFLECTION", {
                    "lessons": [], "state": [], "history": []})))
            elif "You are judging" in text:
                say(sid, json.dumps(env_json("FAKE_JUDGE", {"ranking": [], "reason": "n/a"})))
            elif "You are reviewing" in text:
                say(sid, json.dumps(env_json("FAKE_REVIEW", {"verdict": "approve", "issues": []})))
            elif "A reviewer examined" in text or "did not settle the task" in text:
                run_actions(sid, cwd, env_json("FAKE_REVISE", []), n)
                say(sid, "revised")
            else:
                if "<kaos_memory>" in text:
                    say(sid, "MEMORY_SEEN ")
                if "<previous_conversation>" in text:
                    say(sid, "RESUMED ")
                run_actions(sid, cwd, env_json("FAKE_ACTIONS", []), n)
                say(sid, "done")
            send({"jsonrpc": "2.0", "id": rid, "result": {"stopReason": "end_turn"}})
        elif rid is not None and method:
            send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "nope"}})


if __name__ == "__main__":
    main()
