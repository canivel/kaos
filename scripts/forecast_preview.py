"""Launch this checkout's Kaos Desk with an isolated local forecast workspace."""

import argparse
import os
import shutil
from pathlib import Path


def main():
    import webview

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--checks", action="store_true", help="Start on the cart verification example"
    )
    parser.add_argument("--team", action="store_true", help="Open the four-agent coding project")
    args = parser.parse_args()
    checks = args.checks or args.team
    root = Path.home() / (".kaos-checks-preview" if checks else ".kaos-forecast-preview")
    root.mkdir(mode=0o700, exist_ok=True)
    project = root / ("DemandTeam" if args.team else "Cart")
    if not project.exists():
        source = "demand-team" if args.team else "cart-checks"
        shutil.copytree(Path(__file__).resolve().parents[1] / "examples" / source, project)
    os.environ["KAOS_HOME"] = str(root / "state")
    from kaos import Kaos
    from kaos.desktop import start_server, stop, _set_app_icon
    from kaos.ui.desk import Desk

    db = Kaos(str(root / "preview.db"))
    desk = Desk(db, {})
    desk.save_prefs(dict(onboarded=True, auto_update=False, agent="native", simple=False))
    desk._remember_folder(str(project))
    server, thread, url = start_server(desk)
    try:
        target = url + ("#tab=factory" if checks else "#tab=factory&forecast=new")
        if args.team:
            target += "&specialists=1"
        print(target, flush=True)
        desk.window = webview.create_window(
            "Kaos · Specialist team"
            if args.team
            else "Kaos · Verification preview"
            if checks
            else "Kaos · Data Science preview",
            target,
            text_select=True,
            width=1360,
            height=900,
            min_size=(980, 640),
            background_color="#06070a",
        )
        _set_app_icon()
        webview.start()
    finally:
        if stop(desk, server, thread):
            db.close()


if __name__ == "__main__":
    main()
