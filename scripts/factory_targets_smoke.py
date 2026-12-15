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
accounts = {"Tide", "Sunrise", "Foundry"}
class Page(BaseHTTPRequestHandler):
    def respond(self,body):
        self.send_response(200)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode())
    def do_GET(self):
        if self.path=="/count":
            self.respond(str(len(accounts))+" active accounts")
        else:
            self.respond("""<!doctype html><title>Folio</title>
<style>
*{box-sizing:border-box}body{background:#f6f5f0;color:#192e28;margin:0;padding:5%;font:16px system-ui}
header,article{display:flex;align-items:center;justify-content:space-between;gap:15px}
header{font-weight:640;letter-spacing:-.8px;font-size:24px;border-bottom:1px solid #ccd1c9;padding-bottom:24px}
small{color:#536761;font-size:14px;letter-spacing:0;font-weight:460}
h1{font-size:clamp(30px,6vw,58px);letter-spacing:-.06em;margin:30px 0 0}
section{border-radius:18px;background:#133d33;color:white;padding:28px;display:flex;justify-content:space-between;align-items:end;gap:10px;flex-wrap:wrap;margin:36px 0 20px}
strong{font-size:32px;letter-spacing:-1px;display:block;margin-bottom:10px}
button{border:0;border-radius:24px;color:#16372b;background:#cbf983;font-weight:600;font-size:15px;padding:14px 22px}
button:disabled{background:#cfe8db}article{padding:18px 0;border-bottom:1px solid #ccd1c9}
</style>
<header>Folio<small>Workspace / Billing</small></header><h1 id="count">Accounts</h1>
<section><div><strong>Meadow Studio</strong><span id="plan">Trial · 7 days remaining</span></div><button>Activate trial</button></section>
<article>Tide<small>Active · Studio</small></article><article>Sunrise<small>Active · Team</small></article><article>Foundry<small>Active · Studio</small></article>
<script>
async function refresh(){
const count=await (await fetch('/count')).text();
document.querySelector('#count').textContent=count;
if(count.startsWith('4 ')){document.querySelector('#plan').textContent='Active · Team';const button=document.querySelector('button');button.textContent='Activated';button.disabled=true;}
}
refresh();
document.querySelector('button').onclick=async()=>{await fetch('/activate',{method:'POST'});await refresh()};
</script>""")
    def do_POST(self):
        if self.path=="/activate":accounts.add("Meadow")
        self.respond("ok")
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
