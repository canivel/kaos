"""Exercise the real build, verifier, launch and stop paths with deterministic file edits."""

import argparse
import asyncio
import os
import subprocess
import tempfile
from pathlib import Path

from kaos import Kaos
from kaos.desktop import start_server, stop
from kaos.ui.desk import Desk
from tests.test_factory import Editor
from tests.test_science_specialists import CHANGES

WEB = '''import os
from http.server import HTTPServer,BaseHTTPRequestHandler
class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type","text/html")
        self.end_headers()
        if self.path=="/count":
            self.wfile.write(b"12 active accounts")
        else:
            self.wfile.write(b"""<h1>Workspace usage</h1><button onclick="fetch('/count').then(r=>r.text()).then(v=>document.querySelector('p').textContent=v)">Refresh accounts</button><p></p>""")
HTTPServer(("127.0.0.1",int(os.environ["PORT"])),Page).serve_forever()
'''
IOS = """import SwiftUI
@main struct Habits: App {
 var body: some Scene { WindowGroup { HabitView() } }
}
struct HabitView: View {
 @State private var count = 3
 var body: some View {
  VStack(spacing:24) {
   Text("Weekly habits").font(.largeTitle)
   Text("\\(count) of 5 complete").foregroundStyle(.purple)
   ProgressView(value: Double(count)/5).padding()
   Button("Complete a habit") { count = min(5, count+1) }
  }
 }
}
"""
ANDROID = """package org.demo.habits;
import android.app.Activity;
import android.os.Bundle;
import android.widget.Button;
public class MainActivity extends Activity {
 int count = 3;
 public void onCreate(Bundle b) {
  super.onCreate(b);
  Button t = new Button(this);
  t.setTextSize(24);
  t.setText("Weekly habits: 3 of 5");
  t.setOnClickListener(v -> t.setText("Weekly habits: " + Math.min(5,++count) + " of 5"));
  setContentView(t);
 }
}
"""
CASES = {
    "forecast": CHANGES,
    "python": {
        "kaos_preview.py": 'import json\nv=json.load(open("kaos_input.json"))["units"]\nprint(json.dumps({"predictions":[{"forecast":v*2}]}))\n',
        "kaos_input.json": '{"units":4}',
    },
    "python-web": {"kaos_web.py": WEB},
    "ios": {"Habits.swift": IOS},
    "android": {"MainActivity.java": ANDROID},
}


async def prepare(desk, base, names):
    ids = {}
    for name in names:
        root = base / name
        root.mkdir()
        files = CASES[name]
        desk.factory.backend = lambda _, files=files: Editor(files)
        run = desk.factory.start(
            str(root),
            name,
            [dict(model="example", task="Implement " + name)],
            "python3 -m compileall -q .",
            "off",
        )
        await desk.factory.wait(run["id"])
        assert run["state"] == "review", run["error"]
        assert run["result"]["runtime"] == name
        assert not list(root.iterdir())
        ids[name] = run["id"]
    return ids


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("targets", nargs="+", choices=list(CASES))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder).resolve()
        os.environ["KAOS_HOME"] = str(base / "home")
        db = Kaos(str(base / "test.db"))
        desk = Desk(db, {})
        desk.save_prefs(dict(onboarded=True, auto_update=False, mode="ask", learning="off"))
        ids = asyncio.run(prepare(desk, base, args.targets))
        server, thread, url = start_server(desk)
        try:
            for name, rid in ids.items():
                subprocess.run(
                    [
                        "node",
                        Path(__file__).with_suffix(".cjs"),
                        url + "#tab=factory&run=" + rid,
                        name,
                    ],
                    check=True,
                    timeout=480,
                )
                assert not list((base / name).iterdir())
        finally:
            if stop(desk, server, thread):
                db.close()


if __name__ == "__main__":
    main()
