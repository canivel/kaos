"""Local inference only. Normalize sampling across the three API formats."""
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import threading
import time


class Gateway(BaseHTTPRequestHandler):
    def do_GET(self):
        self.forward()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        path = self.path.split("?")[0]
        if path in ("/v1/messages", "/v1/chat/completions", "/v1/responses"):
            body.update(model=os.environ.get("BENCH_MODEL", "qwen3-coder"), temperature=0, top_p=1, seed=42)
            for field in ("top_k", "thinking", "reasoning", "max_completion_tokens"):
                body.pop(field, None)
            body["max_output_tokens" if path == "/v1/responses" else "max_tokens"] = 4096
            if not self.server.calls:
                self.server.first_request = time.monotonic()
                print("Available tools", [t.get("name") or t.get("function", {}).get("name") or t.get("type")
                                          for t in body.get("tools", [])], flush=True)
            self.server.calls.append(path)
        self.forward(json.dumps(body).encode())

    def forward(self, body=None):
        conn = HTTPConnection("127.0.0.1", 19518, timeout=240)
        try:
            conn.request(self.command, self.path, body=body, headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            self.send_response(response.status)
            content_type = response.getheader("Content-Type", "application/json")
            self.send_header("Content-Type", content_type)
            self.end_headers()
            if "event-stream" in content_type:
                for line in response:
                    self.wfile.write(line)
            else:
                data = response.read()
                if response.status >= 400:
                    self.log_error("%s", data[:400])
                self.wfile.write(data)
        finally:
            conn.close()


def serve():
    server = ThreadingHTTPServer(("127.0.0.1", 19519), Gateway)
    server.calls = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
