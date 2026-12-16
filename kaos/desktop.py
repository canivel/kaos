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
    # timeout_graceful_shutdown: never wait forever on a connection that will
    # not close (the page's event stream) before running the app's own shutdown.
    # daemon: a stuck server must not be able to keep the process alive.
    server = uvicorn.Server(uvicorn.Config(create_app(desk), host="127.0.0.1", port=port,
                                           log_level="warning", timeout_graceful_shutdown=3))
    thread = threading.Thread(target=server.run, name="kaos-desk", daemon=True)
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
    from kaos.ui import restart
    desk = Desk(afs, config)
    desk.updates.resume = restart.receive()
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
            # Share uses a download link to open the native Save Markdown dialog.
            webview.settings["ALLOW_DOWNLOADS"] = True
            desk.window = webview.create_window(
                "Kaos", url, text_select=True, width=1360, height=880, min_size=(980, 640),
                background_color="#06070a")
            _set_app_icon()
            webview.start()                      # returns when the window is closed
        else:
            import webbrowser
            webbrowser.open(url)
            echo(f"KAOS → {url}\nCtrl+C to stop")
            try:
                while thread.is_alive():
                    time.sleep(0.5)
            except KeyboardInterrupt:
                echo("")
    finally:
        stopped = stop(desk, server, thread, echo)
        afs.close()
    if stopped and desk.updates.restart:
        restart.launch(desk.updates.restart, db, config)


def stop(desk, server, thread, echo=print, wait: float = 300) -> bool:
    """Shut the app down. Open conversations get their end-of-conversation
    review first, which is a model turn each and can take a minute or more;
    Ctrl+C skips the wait. Returns True when everything finished."""
    open_now = [c for c in desk.conversations.values() if not c.closed and c.session.turns]
    if open_now and desk.prefs()["learning"] != "off":
        n = len(open_now)
        echo(f"Finishing up: KAOS is reviewing {n} open conversation{'s' if n != 1 else ''} "
             "for things worth remembering. Ctrl+C to quit now.")
    desk.stopping = True                         # ends the page's event streams
    server.should_exit = True                    # then lifespan shutdown wraps up conversations
    try:
        thread.join(timeout=wait)
    except KeyboardInterrupt:
        echo("\nQuit without finishing the review; those conversations were not learned from.")
        return False
    return not thread.is_alive()
