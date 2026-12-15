"""Owner-defined browser services in a disposable loopback HTTP server."""

import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import secrets
import sqlite3
import threading
from urllib.parse import urlsplit


def services(value):
    import re

    if not isinstance(value, list) or len(value) > 16 or len(json.dumps(value)) > 64000:
        raise ValueError("Use up to 16 small JSON service fixtures.")
    seen = set()
    for item in value:
        if not isinstance(item, dict) or set(item) != {"method", "path", "status", "body"}:
            raise ValueError("Each fixture needs method, path, status and body.")
        route = (item["method"], item["path"])
        if (
            route[0] not in ("GET", "POST")
            or not isinstance(route[1], str)
            or not re.fullmatch(r"/api/[A-Za-z0-9_/-]{1,120}", route[1])
            or route in seen
            or type(item["status"]) is not int
            or not 200 <= item["status"] <= 599
        ):
            raise ValueError("Use a distinct GET or POST /api/path with a valid response.")
        seen.add(route)
    return value


@contextmanager
def serve(assets, spec):
    key = secrets.token_hex(32)
    lock = threading.Lock()
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.execute("CREATE TABLE uploads (request TEXT PRIMARY KEY)")
    metrics = {"requests": 0, "saved": 0}
    routes = {(f["method"], f["path"]): f for f in services(spec.get("services", []))}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.headers.get("X-Kaos-Fixture") != key:
                return self.send_error(403)
            path = urlsplit(self.path).path
            if path == "/__kaos_counts" and self.headers.get("X-Kaos-Controller")==key:
                with lock:
                    return self.answer(200,json.dumps(metrics))
            if path == "/uploads" and self.command == "POST":
                with lock:
                    metrics["requests"] += 1
                    token = self.headers.get("Idempotency-Key")
                    db.execute(
                        "INSERT OR IGNORE INTO uploads VALUES (?)",
                        ("key:" + token if token else secrets.token_hex(12),),
                    )
                    metrics["saved"] = db.execute("SELECT count(*) FROM uploads").fetchone()[0]
                    if spec.get("dropFirstUpload") and metrics["requests"] == 1:
                        self.close_connection = True
                        return
                    return self.answer(200, json.dumps({"saved": metrics["saved"]}))
            item = routes.get((self.command, path))
            if item:
                return self.answer(item["status"], json.dumps(item["body"]))
            if self.command == "GET" and path[1:] in assets:
                mime = {
                    "html": "text/html",
                    "css": "text/css",
                    "svg": "image/svg+xml",
                    "js": "text/javascript",
                    "mjs": "text/javascript",
                }
                return self.answer(200, assets[path[1:]], mime[path.split(".")[-1].lower()])
            self.send_error(404)

        do_POST = do_GET

        def answer(self, status, text, mime="application/json"):
            data = text.encode()
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; form-action 'none'; base-uri 'none'; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(data)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield {"origin": f"http://127.0.0.1:{server.server_port}", "token": key}, metrics
        finally:
            server.shutdown()
            thread.join()
            with lock:
                db.close()
