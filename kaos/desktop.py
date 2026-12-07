"""KAOS Desk launcher — ``kaos app``.

Starts the desk server on a free loopback port and shows it in a native
window: WKWebView on macOS, WebView2 on Windows (via pywebview, the
``[desktop]`` extra). Without that extra, or with ``--browser``, the same
page opens in the default browser.

The window is a thin shell on purpose. Everything that acts on the machine —
agents, the sandboxed shell, and later desktop control — lives in this
Python process, which is a normal native program with normal OS permissions.
"""

from __future__ import annotations

import socket
import threading
import time


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _set_app_icon() -> None:
    """Show the KAOS icon in the macOS Dock while the app runs from Python.
    (A packaged .app or .exe carries kaos.icns / kaos.ico itself.)"""
    import sys
    if sys.platform != "darwin":
        return
    try:
        from pathlib import Path

        from AppKit import NSApplication, NSImage
        icon = Path(__file__).parent / "ui" / "static" / "icon.png"
        image = NSImage.alloc().initWithContentsOfFile_(str(icon))
        if image is not None:
            NSApplication.sharedApplication().setApplicationIconImage_(image)
    except Exception:  # noqa: BLE001 — an icon is never worth failing a launch
        pass


def start_server(desk, port: int = 0):
    """Run the desk app in a background thread. Returns (server, thread, url)."""
    import uvicorn

    from kaos.ui.desk import create_app
    port = port or _free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(desk), host="127.0.0.1", port=port,
                                           log_level="warning"))
    thread = threading.Thread(target=server.run, name="kaos-desk", daemon=False)
    thread.start()
    deadline = time.time() + 15
    while not server.started and thread.is_alive() and time.time() < deadline:
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("the KAOS desk server did not start")
    return server, thread, f"http://127.0.0.1:{port}/desk"


def run(db: str, config: dict | None = None, *, browser: bool = False, port: int = 0,
        echo=print) -> None:
    from kaos import Kaos
    from kaos.ui.desk import Desk
    afs = Kaos(db)
    desk = Desk(afs, config)
    server, thread, url = start_server(desk, port)
    try:
        webview = None
        if not browser:
            try:
                import webview  # type: ignore[no-redef]
            except ImportError:
                echo("Native window needs the desktop extra: pip install 'kaos-harness[desktop]'. "
                     "Opening in your browser instead.")
        if webview is not None:
            desk.window = webview.create_window(
                "KAOS", url, width=1360, height=880, min_size=(980, 640),
                background_color="#06070a")
            _set_app_icon()
            webview.start()                      # returns when the window is closed
            echo("Finishing up: KAOS is saving what it learned…")
        else:
            import webbrowser
            webbrowser.open(url)
            echo(f"KAOS → {url}\nCtrl+C to stop")
            try:
                while thread.is_alive():
                    time.sleep(0.5)
            except KeyboardInterrupt:
                echo("\nFinishing up: KAOS is saving what it learned…")
    finally:
        server.should_exit = True                # lifespan shutdown wraps up every conversation
        thread.join(timeout=300)
        afs.close()
