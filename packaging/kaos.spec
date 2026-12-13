# PyInstaller spec for the packaged KAOS. Build with packaging/build.py.
# -*- mode: python -*-
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent
VERSION = os.environ.get("KAOS_VERSION", "0.0.0")
ONEFILE = os.environ.get("KAOS_ONEFILE") == "1"
STATIC = ROOT / "kaos" / "ui" / "static"

datas = collect_data_files("kaos", include_py_files=False)
# a few modules are read or copied as files at run time
datas += [(str(ROOT / "kaos" / "harness" / "mcp_bridge.py"), "kaos/harness")]
def _metadata(pkg):
    """A package's metadata files, without direct_url.json: that file records
    the folder the package was installed from on the machine that built it."""
    out = []
    for src, dest in copy_metadata(pkg):
        if os.path.isdir(src):
            out += [(os.path.join(src, f), dest) for f in sorted(os.listdir(src))
                    if f != "direct_url.json" and os.path.isfile(os.path.join(src, f))]
        elif not src.endswith("direct_url.json"):
            out.append((src, dest))
    return out


for pkg in ("kaos-harness", "mcp", "textual", "uvicorn", "starlette", "httpx", "rich", "click"):
    try:
        datas += _metadata(pkg)
    except Exception:
        pass
datas += collect_data_files("textual")

def _subs(pkg):
    # optional corners of a package (mcp's own CLI needs typer, which KAOS
    # does not use) must not stop the build
    return collect_submodules(pkg, filter=lambda n: not n.startswith("mcp.cli"),
                              on_error="ignore")


hidden = _subs("kaos")
for pkg in ("uvicorn", "mcp", "textual", "anyio", "starlette", "httpx", "yaml", "zstandard"):
    hidden += _subs(pkg)
if sys.platform in ("darwin", "win32"):
    hidden += _subs("webview")

voice = ROOT / "build" / "voice"
cli = voice / ("whisper-cli.exe" if sys.platform == "win32" else "whisper-cli")
binaries = []
if cli.exists():
    binaries.append((str(cli), "voice"))
    datas.append((str(voice / "whisper-LICENSE.txt"), "voice"))

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT)],
    datas=datas,
    binaries=binaries,
    hiddenimports=hidden,
    # banned or unused: never ship these even if something drags them in
    excludes=["litellm", "openai", "tkinter", "pytest", "numpy", "matplotlib", "IPython"],
    noarchive=False,
)
# PyInstaller also gathers package metadata by itself; drop the one file that
# names the build machine's folder from everything it collected
a.datas = [d for d in a.datas if not str(d[0]).endswith("direct_url.json")]
pyz = PYZ(a.pure)
icon = str(STATIC / ("kaos.ico" if sys.platform == "win32" else "kaos.icns"))

if ONEFILE:                      # Linux: one executable file
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="kaos", console=True,
              upx=False, strip=False)
else:
    cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="kaos", console=True,
              icon=icon, upx=False)
    app = EXE(pyz, a.scripts, [], exclude_binaries=True, name="kaos-app", console=False,
              icon=icon, upx=False)
    coll = COLLECT(cli, app, a.binaries, a.datas, name="KAOS", upx=False)
    if sys.platform == "darwin":
        bundle = BUNDLE(
            coll, name="KAOS.app", icon=icon, bundle_identifier="dev.kaos.desk",
            version=VERSION,
            info_plist={
                "CFBundleExecutable": "kaos-app", "CFBundleName": "KAOS",
                "CFBundleDisplayName": "KAOS", "CFBundleShortVersionString": VERSION,
                "NSMicrophoneUsageDescription": "Dictate a message for review before sending.",
                "NSSpeechRecognitionUsageDescription": "Turn your speech into editable chat text.",
                "NSHighResolutionCapable": True, "LSMinimumSystemVersion": "12.0",
                "NSRequiresAquaSystemAppearance": False,
            })
