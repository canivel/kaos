#!/usr/bin/env python3
"""A small MCP relay that runs *inside* a task environment.

The KAOS agent runs outside the container a benchmark task lives in, but a
task's MCP servers are usually reachable only from inside it (a sidecar on
the task's private network, or a command in the image). KAOS can only run
one-shot commands there, and an MCP session is a long-lived connection whose
state (an open browser page, say) must survive between calls.

So this file is copied into the environment and started once per server:

    python3 mcp_bridge.py serve --transport sse --url http://host:3080/sse \
        --port-file /tmp/kaos-mcp-NAME.port

It holds the MCP session open and listens on a loopback port. Each tool call
is then a one-shot:

    echo '{"method": "tools/call", "params": {...}}' | \
        python3 mcp_bridge.py call --port-file /tmp/kaos-mcp-NAME.port

Standard library only, and written for old Pythons (3.6+): the environment
is whatever the task ships. Never imported by KAOS itself.
"""

import argparse
import json
import os
import subprocess
import sys
import threading
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urljoin
from urllib.request import Request, urlopen

PROTOCOL = "2025-06-18"
WAIT = 300


class Upstream(object):
    """One MCP session. ``request`` returns the JSON-RPC response object."""

    def __init__(self):
        self._next = 0
        self._lock = threading.Lock()
        self._waiting = {}

    def _id(self):
        with self._lock:
            self._next += 1
            return self._next

    def _deliver(self, message):
        waiter = self._waiting.get(message.get("id"))
        if waiter is not None and ("result" in message or "error" in message):
            waiter["message"] = message
            waiter["event"].set()

    def _expect(self, rid):
        self._waiting[rid] = {"event": threading.Event(), "message": None}

    def _collect(self, rid, timeout):
        waiter = self._waiting[rid]
        ok = waiter["event"].wait(timeout)
        del self._waiting[rid]
        if not ok:
            return {"error": {"code": -1, "message": "no answer within %ss" % timeout}}
        return waiter["message"]

    def start(self):
        answer = self.request("initialize", {
            "protocolVersion": PROTOCOL, "capabilities": {},
            "clientInfo": {"name": "kaos-bridge", "version": "1"}}, 60)
        if "error" in answer:
            raise RuntimeError("initialize failed: %s" % answer["error"])
        self.notify("notifications/initialized")


def _sse_events(response):
    """Yield (event, data) from a text/event-stream response."""
    event, data = "message", []
    for raw in response:
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        if not line:
            if data:
                yield event, "\n".join(data)
            event, data = "message", []
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip(" "))
    if data:
        yield event, "\n".join(data)


class LegacySSE(Upstream):
    """The older transport: one long GET carries every answer."""

    def __init__(self, url, headers):
        Upstream.__init__(self)
        self.url, self.headers = url, headers
        self.endpoint = None
        self._ready = threading.Event()
        self.error = None
        thread = threading.Thread(target=self._listen)
        thread.daemon = True
        thread.start()
        if not self._ready.wait(60) or self.endpoint is None:
            raise RuntimeError("no endpoint from %s: %s" % (url, self.error or "timed out"))

    def _listen(self):
        try:
            request = Request(self.url, headers=dict(self.headers, Accept="text/event-stream"))
            for event, data in _sse_events(urlopen(request, timeout=None)):
                if event == "endpoint":
                    self.endpoint = urljoin(self.url, data.strip())
                    self._ready.set()
                else:
                    try:
                        self._deliver(json.loads(data))
                    except ValueError:
                        pass
            self.error = "the server closed the stream"
        except Exception as e:  # noqa: BLE001
            self.error = "%s: %s" % (type(e).__name__, e)
        self._ready.set()
        for waiter in list(self._waiting.values()):      # nobody will answer now
            waiter["message"] = {"error": {"code": -1, "message": self.error}}
            waiter["event"].set()

    def _post(self, body):
        request = Request(self.endpoint, data=json.dumps(body).encode(),
                          headers=dict(self.headers, **{"Content-Type": "application/json"}))
        urlopen(request, timeout=60).read()

    def request(self, method, params=None, timeout=WAIT):
        rid = self._id()
        self._expect(rid)
        self._post({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        return self._collect(rid, timeout)

    def notify(self, method):
        self._post({"jsonrpc": "2.0", "method": method})


class StreamableHTTP(Upstream):
    """The current transport: each request is a POST that carries its answer."""

    def __init__(self, url, headers):
        Upstream.__init__(self)
        self.url, self.headers, self.session = url, headers, None

    def _post(self, body, timeout):
        headers = dict(self.headers, **{"Content-Type": "application/json",
                                        "Accept": "application/json, text/event-stream",
                                        "MCP-Protocol-Version": PROTOCOL})
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        response = urlopen(Request(self.url, data=json.dumps(body).encode(), headers=headers),
                           timeout=timeout)
        self.session = response.headers.get("Mcp-Session-Id") or self.session
        return response

    def request(self, method, params=None, timeout=WAIT):
        rid = self._id()
        response = self._post({"jsonrpc": "2.0", "id": rid, "method": method,
                               "params": params or {}}, timeout)
        if "text/event-stream" in (response.headers.get("Content-Type") or ""):
            for _, data in _sse_events(response):
                try:
                    message = json.loads(data)
                except ValueError:
                    continue
                if message.get("id") == rid and ("result" in message or "error" in message):
                    return message
            return {"error": {"code": -1, "message": "the stream ended without an answer"}}
        return json.loads(response.read().decode() or "{}")

    def notify(self, method):
        self._post({"jsonrpc": "2.0", "method": method}, 60).read()


class Stdio(Upstream):
    """A server that is a command in the environment."""

    def __init__(self, command, args):
        Upstream.__init__(self)
        self.proc = subprocess.Popen([command] + list(args), stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE)
        thread = threading.Thread(target=self._listen)
        thread.daemon = True
        thread.start()

    def _listen(self):
        for raw in self.proc.stdout:
            try:
                self._deliver(json.loads(raw.decode("utf-8", "replace")))
            except ValueError:
                pass

    def _send(self, body):
        self.proc.stdin.write((json.dumps(body) + "\n").encode())
        self.proc.stdin.flush()

    def request(self, method, params=None, timeout=WAIT):
        rid = self._id()
        self._expect(rid)
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        return self._collect(rid, timeout)

    def notify(self, method):
        self._send({"jsonrpc": "2.0", "method": method})


def serve(args):
    headers = json.loads(os.environ.get(args.headers_env, "") or "{}") if args.headers_env else {}
    if args.transport == "stdio":
        upstream = Stdio(args.command, json.loads(args.args or "[]"))
    elif args.transport == "sse":
        upstream = LegacySSE(args.url, headers)
    else:
        upstream = StreamableHTTP(args.url, headers)
    upstream.start()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 — http.server's name
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                answer = upstream.request(body["method"], body.get("params"),
                                          float(body.get("timeout") or WAIT))
            except Exception as e:  # noqa: BLE001
                answer = {"error": {"code": -1, "message": "%s: %s" % (type(e).__name__, e)}}
            data = json.dumps(answer).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    tmp = args.port_file + ".tmp"
    with open(tmp, "w") as f:
        f.write(str(server.server_address[1]))
    os.rename(tmp, args.port_file)
    server.serve_forever()


def call(args):
    with open(args.port_file) as f:
        port = int(f.read().strip())
    body = sys.stdin.read()
    timeout = float(json.loads(body).get("timeout") or WAIT) + 10
    conn = HTTPConnection("127.0.0.1", port, timeout=timeout)
    conn.request("POST", "/", body=body.encode(), headers={"Content-Type": "application/json"})
    sys.stdout.write(conn.getresponse().read().decode())


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="mode")
    s = sub.add_parser("serve")
    s.add_argument("--transport", default="sse")
    s.add_argument("--url", default="")
    s.add_argument("--command", default="")
    s.add_argument("--args", default="")
    s.add_argument("--headers-env", default="",
                   help="name of the environment variable holding the HTTP headers as JSON")
    s.add_argument("--port-file", required=True)
    c = sub.add_parser("call")
    c.add_argument("--port-file", required=True)
    args = parser.parse_args()
    if args.mode == "serve":
        serve(args)
    elif args.mode == "call":
        call(args)
    else:
        parser.print_help()
        sys.exit(2)


if __name__ == "__main__":
    main()
