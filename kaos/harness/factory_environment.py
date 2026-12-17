"""Decide where to demonstrate a project before planning or writing code.

Only local file metadata, fixed tool checks and the user's request inform this
plan. A plan is never authority to install software or start a process.
"""

import json
import os
import platform
import re
import shutil
import subprocess
from pathlib import Path

from kaos.harness.workspace import detect_sandbox

TARGETS = {
    "static": (
        "Browser",
        "Open the generated page and try the primary interaction.",
        "Use a self-contained index.html with local assets for the browser preview.",
    ),
    "node": (
        "Node web server",
        "Start the server on a local port, request HTML and open the page.",
        "Serve HTML at / on process.env.PORT. Include index.html, package.json with start set to node server.js and server.js. No runtime packages except ws ^8.18.0 if needed.",
    ),
    "python-web": (
        "Python web server",
        "Start the server, request the home page and let the user try the workflow.",
        "Provide kaos_web.py using the Python standard library. Bind to 127.0.0.1 and int(os.environ['PORT']). Serve HTML at / with local sample data. Exercise a real request.",
    ),
    "python": (
        "Model playground",
        "Run inference on example data and show predictions, metrics and editable inputs.",
        "Include kaos_input.json with flat editable example values. kaos_preview.py must load them, run the actual model and print one JSON line with metrics and a predictions array of flat records. Use small synthetic inputs.",
    ),
    "ios": (
        "iPhone Simulator",
        "Compile SwiftUI, boot a disposable iPhone, launch the app and capture its screen.",
        "Provide self-contained SwiftUI sources with one @main entry point. Avoid external packages. Include a sample flow with local data.",
    ),
    "android": (
        "Android Emulator",
        "Compile, install and open the app on an empty emulator. Capture its screen.",
        "Provide a self-contained MainActivity.java with a package. Use Android SDK widgets and local sample data without XML resources or extra libraries.",
    ),
    "manual": (
        "Project instructions",
        "Run the project checks and include local setup and launch steps in README.md.",
        "Document the exact prerequisites, setup, launch command and a manual acceptance check in README.md. Preserve the requested stack.",
    ),
    "auto": ("Project checks", "Run the selected tests and look for supported preview files.", ""),
}


def android_paths():
    sdk = Path(
        os.environ.get("ANDROID_HOME")
        or os.environ.get("ANDROID_SDK_ROOT")
        or (
            Path.home()
            / ("Library/Android/sdk" if platform.system() == "Darwin" else "Android/Sdk")
        )
    )
    arch = "arm64-v8a" if platform.machine() in ("arm64", "aarch64") else "x86_64"
    images = sorted((sdk / "system-images").glob("android-*/google_apis/" + arch))
    jars = sorted((sdk / "platforms").glob("android-*/android.jar"))
    tools = sorted(
        path
        for path in (sdk / "build-tools").glob("[0-9]*")
        if all((path / name).is_file() for name in ("aapt2", "d8", "zipalign", "apksigner"))
    )
    java = next(
        (
            Path(path)
            for path in (
                os.environ.get("JAVA_HOME"),
                "/Applications/Android Studio.app/Contents/jbr/Contents/Home",
                "/opt/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home",
                "/usr/lib/jvm/default-java",
            )
            if path and (Path(path) / "bin/javac").exists()
        ),
        None,
    )
    return sdk, images, jars, tools, java


def _ios_runtime():
    if not (Path("/usr/bin/xcrun").is_file() and Path("/usr/bin/xcode-select").is_file()):
        return False
    try:
        dev = subprocess.check_output(
            ["/usr/bin/xcode-select", "-p"], text=True, timeout=4, stderr=subprocess.DEVNULL
        ).strip()
        if not (Path(dev) / "Platforms/iPhoneSimulator.platform").is_dir():
            return False
        items = json.loads(
            subprocess.check_output(
                ["/usr/bin/xcrun", "simctl", "list", "runtimes", "-j"],
                cwd="/",
                timeout=8,
                stderr=subprocess.DEVNULL,
            )
        )
        return any(
            r["name"].startswith("iOS ")
            and r["isAvailable"]
            and int(r["version"].split(".")[0]) >= 17
            and any(
                t.get("name", "").startswith("iPhone") for t in r.get("supportedDeviceTypes", [])
            )
            for r in items["runtimes"]
        )
    except (subprocess.SubprocessError, OSError, ValueError, KeyError):
        return False


def node_runtime():
    # Use exactly the same trusted binary for the version check and launch.
    # Never invoke a project-supplied executable while the user types.
    for directory in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"):
        path = Path(directory) / "node"
        if path.is_file() and os.access(path, os.X_OK):
            return path
    return None


def runner_available(name):
    path = shutil.which(name)
    if not path:
        return False
    # A fresh Mac can have launch stubs that open an installation prompt.
    if platform.system() == "Darwin" and path.startswith("/usr/bin/"):
        if name in ("javac", "keytool", "jar"):
            return any(
                Path("/Library/Java/JavaVirtualMachines").glob("*/Contents/Home/bin/" + name)
            )
        if name == "python3":
            return any(
                Path(p).is_file()
                for p in (
                    "/Library/Developer/CommandLineTools/usr/bin/python3",
                    "/Applications/Xcode.app/Contents/Developer/usr/bin/python3",
                )
            )
    return True


def tools(kind, probe):
    system = platform.system()
    if kind == "static" or kind == "auto":
        return []
    if kind == "ios":
        if system != "Darwin":
            return ["Use a Mac with Xcode and iOS Simulator."]
        if probe and not _ios_runtime():
            return [
                "Install and select Xcode, then add an iOS 17 or newer simulator runtime in Settings → Components."
            ]
        return []
    if kind == "android":
        if system not in ("Darwin", "Linux"):
            return ["Use macOS or Linux for the Android preview."]
        sdk, images, jars, bins, java = android_paths()
        missing = []
        if not java and not all(runner_available(tool) for tool in ("javac", "jar", "keytool")):
            missing.append("Install JDK 17 or set JAVA_HOME.")
        if not (
            bins
            and jars
            and all(
                (sdk / name).is_file()
                for name in (
                    "emulator/emulator",
                    "platform-tools/adb",
                    "cmdline-tools/latest/bin/avdmanager",
                )
            )
        ):
            missing.append(
                "Use Android Studio SDK Manager to install the SDK platform, build tools, platform tools, command-line tools and emulator."
            )
        if not images:
            missing.append("Install a matching Google APIs emulator image for this CPU.")
        return missing
    if kind == "manual":
        return ["Automatic launch is unavailable for this stack. Use the project's own runner."]
    missing = []
    if (
        kind in ("node", "python-web")
        and system == "Darwin"
        and not os.access("/usr/bin/sandbox-exec", os.X_OK)
    ):
        missing.append("Local server previews require the macOS sandbox. Run this server manually.")
    if kind in ("node", "python-web") and system != "Darwin":
        missing.append(
            "Kaos local server previews currently require macOS. Run this server manually on this platform."
        )
    if kind in ("python", "python-web"):
        if not runner_available("python3"):
            missing.append("Install Python 3 and make python3 available to Kaos.")
        if probe and kind == "python" and detect_sandbox() not in ("seatbelt", "bwrap"):
            missing.append("An offline sandbox is required. On Linux install bubblewrap.")
    if kind == "node":
        installed = node_runtime()
        if not installed:
            missing.append(
                "Install Node.js 26 or newer in /opt/homebrew/bin or /usr/local/bin for server previews."
            )
        elif probe:
            try:
                version = subprocess.check_output(
                    [installed, "--version"],
                    cwd="/",
                    env={"PATH": os.defpath},
                    timeout=4,
                    text=True,
                    stderr=subprocess.DEVNULL,
                )
                match = re.match(r"^v(\d+)\.", version)
                if not match or int(match[1]) < 26:
                    missing.append("Update Node.js to version 26 or newer.")
            except (subprocess.SubprocessError, OSError):
                missing.append("Check the local Node.js installation.")
    return missing


def _project(cwd):
    if not cwd:
        return set(), False
    root = Path(cwd).expanduser()
    if not root.is_dir():
        return set(), True
    try:
        names = {
            p.name for p in root.iterdir() if not p.name.startswith(".") and not p.is_symlink()
        }
    except OSError:
        return set(), True
    return names, False


def plan(cwd, goal, choice="auto", *, probe=True):
    if not isinstance(choice, str) or choice not in TARGETS:
        raise ValueError("Unknown preview choice.")
    if not isinstance(goal, str) or len(goal) > 4000:
        raise ValueError("Enter a project request of up to 4000 characters.")
    files, invalid = _project(cwd)

    def wants(pattern):
        return bool(re.search(r"\b(?:" + pattern + r")\b", goal, re.I))

    ios = wants("ios|swiftui|iphone|ipad")
    android = wants("android")
    native = wants("mobile app|native app|mobile application")
    framework = wants(
        r"next\.?js|vue|react|flutter|expo|kotlin|gradle|django|flask|express(?:\.js)?|fastapi|rails|vite|angular|svelte|laravel|spring boot"
    )
    project_native = any(
        name.endswith((".xcodeproj", ".xcworkspace", ".gradle", ".gradle.kts")) for name in files
    )
    # Preview discovery must not add deliverables to a file-limited edit.
    # This only selects a preview strategy. It never grants write access.
    scoped = wants(
        r"(?:(?:edit|change|modify|update|touch) only|only (?:edit|change|modify|update|touch))"
        r"\s+(?:the\s+)?(?:files?\s*:?\s+)?[`'\" ]*[\w./-]+\.\w+"
    )
    reason = "Based on your request"
    if choice != "auto":
        targets = [choice]
        reason = "Selected preview target"
    elif scoped:
        targets = ["auto"]
        reason = "Use existing checks and preview files within the requested edit scope"
    elif framework or project_native or {"pubspec.yaml", "Podfile", "next.config.js"} & files:
        targets = ["manual"]
        reason = "Keep the existing or requested framework"
    elif ios or android:
        targets = (["ios"] if ios else []) + (["android"] if android else [])
    elif native:
        candidates = ["ios", "android"] if platform.system() == "Darwin" else ["android"]
        targets = [next((k for k in candidates if not tools(k, probe)), candidates[0])]
        reason = "Mobile platform inferred from this computer"
    elif wants(
        r"data science|classifier|machine learning|(?:train|fit|regression|prediction) (?:a )?model|forecast(?:ing)?|predict(?:ions?|ive|or)?"
    ):
        targets = ["python"]
    elif wants(r"multiplayer|websocket|node(?:\.js)?|express server"):
        targets = ["node"]
    elif wants(r"saas|web service|backend|full[ -]?stack"):
        targets = ["python-web"]
    elif wants(r"static site|landing page|website|web app|browser|game|dashboard|html"):
        targets = ["static"]
    else:
        targets = ["auto"]
        reason = "Use the existing project checks"
    if choice == "auto" and not scoped and targets[0] in ("static", "auto", "python-web"):
        if "kaos_web.py" in files:
            targets = ["python-web"]
        elif "kaos_preview.py" in files or {"model.py", "serve.py"} <= files:
            targets = ["python"]
        elif "package.json" in files:
            targets = ["node"] if {"server.js", "server", "app.js"} & files else ["manual"]
        elif "index.html" in files and targets == ["auto"]:
            targets = ["static"]
        if (
            targets != ["auto"]
            and {"package.json", "kaos_web.py", "kaos_preview.py", "index.html"} & files
        ):
            reason = "Uses the existing project structure"
    # A recognized goal is weak evidence about the stack. Keep project-native
    # launch instructions when there is no matching local preview entry point.
    if choice=="auto":
        entries = {
            "static":{"index.html"}, "node":{"server.js","app.js","server"},
            "python-web":{"kaos_web.py"}, "python":{"kaos_preview.py"},
            "ios":{name for name in files if name.endswith(".swift")},
            "android":{"MainActivity.java"},
        }
        # A document, dataset or Kaos database is not an application.
        data_suffixes = {".db", ".db-shm", ".db-wal", ".sqlite", ".sqlite3", ".pdf",
                         ".txt", ".md", ".rst", ".csv", ".parquet", ".xlsx", ".png", ".jpg"}
        sources = {
            name for name in files
            if Path(name).suffix.lower() not in data_suffixes
            and Path(name).suffix and not name.startswith(("test_", "test."))
            and name not in ("smoke.py", "acceptance.py")
            # Saved plans can sit beside the inputs. Keep this metadata-only.
            and not re.search(r"(?:^|[-_. ])plan(?:[-_. ]v?[0-9]+)?\.json$", name, re.I)
        }
        if sources and any(k in entries and not (files & entries[k]) for k in targets) and not (
            targets == ["python"] and {"model.py", "serve.py"} <= files
        ):
            targets = ["manual"]
            reason = "Keep the project’s own setup and launch steps"
    items = []
    for kind in targets:
        label, check, hint = TARGETS[kind]
        missing = tools(kind, probe)
        items.append(dict(kind=kind, label=label, check=check, missing=missing))
    if invalid:
        items[0]["missing"].append("Select an accessible project folder.")
    return dict(
        targets=items,
        reason=reason,
        ready=not any(i["missing"] for i in items),
        choice=choice,
        probed=probe,
    )


def instructions(delivery):
    return " ".join(TARGETS[i["kind"]][2] for i in delivery["targets"]).strip()


def planning_goal(goal, delivery):
    hint = instructions(delivery)
    if hint and delivery.get("choice")=="auto" and delivery["targets"][0]["kind"]!="manual":
        hint = ("Optional preview if compatible with the requested stack and project. "
                "Otherwise keep their conventions and document how to run and check the result. " + hint)
    if not delivery["ready"]:
        hint += " The requested preview cannot run here yet. Keep the requested platform. Document setup and what remains untested."
    if not hint:
        return goal
    return goal + "\n\n" + hint
