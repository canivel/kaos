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
    checks = parser.parse_args().checks
    root = Path.home() / (".kaos-checks-preview" if checks else ".kaos-forecast-preview")
    root.mkdir(mode=0o700, exist_ok=True)
    project = root / "Cart"
    if not project.exists():
        shutil.copytree(Path(__file__).resolve().parents[1] / "examples/cart-checks", project)
    os.environ["KAOS_HOME"] = str(root)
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
        print(target, flush=True)
        desk.window = webview.create_window(
            "Kaos · Verification preview" if checks else "Kaos · Data Science preview",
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
