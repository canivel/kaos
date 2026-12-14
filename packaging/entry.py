"""Entry point of the packaged KAOS (the .app, the Windows programs, the
Linux executable). One program does three things:

- ``kaos-app`` with no arguments (a double click): open the desktop app;
- ``kaos ...``: the command line, exactly as from pip;
- ``kaos -m some.module ...``: what ``python -m`` would do. KAOS starts some
  of its own modules as child processes that way, and in a packaged app the
  "python" it finds is this program.
"""

import os
import sys


def _quiet_streams() -> None:
    """A windowed program has no console: give output somewhere to go."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    home = os.environ.get("KAOS_HOME") or os.path.join(os.path.expanduser("~"), ".kaos")
    os.makedirs(home, exist_ok=True)
    log = open(os.path.join(home, "app.log"), "a", buffering=1, encoding="utf-8")  # noqa: SIM115
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log


def main() -> None:
    _quiet_streams()
    argv = sys.argv[1:]
    if getattr(sys, "frozen", False):
        args = [arg for arg in argv if not arg.startswith("-psn_")]
        gui = os.path.basename(sys.executable).lower().startswith("kaos-app")
        sys._kaos_desk_launch = (not args and gui) or args[:1] == ["app"]
    if len(argv) >= 2 and argv[0] == "-m":
        import runpy
        sys.argv = [argv[1], *argv[2:]]
        runpy.run_module(argv[1], run_name="__main__", alter_sys=True)
        return
    gui = os.path.basename(sys.executable).lower().startswith("kaos-app")
    # macOS may pass -psn_… to a double-clicked app
    argv = [a for a in argv if not a.startswith("-psn_")]
    if gui:
        from kaos.setup_check import fix_gui_path
        fix_gui_path()
        if not argv:
            argv = ["app"]
    sys.argv = [sys.argv[0], *argv]
    from kaos.cli.main import main as cli
    cli()


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
