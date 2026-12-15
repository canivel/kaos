"""Native previews use a fresh simulator and never select an attached phone."""

import base64
import json
import os
import platform
import plistlib
import re
import socket
import subprocess
import time
from pathlib import Path
from uuid import uuid4


class Mobile:
    def __init__(self, folder, runtime):
        self.root = Path(folder).resolve()
        self.runtime = runtime
        self.device = self.emulator = None
        self.env = {
            k: os.environ[k]
            for k in ("PATH", "LANG", "HOME", "TMPDIR", "DEVELOPER_DIR")
            if k in os.environ
        }
        self.env["PATH"] = (
            self.env.get("PATH", os.defpath) + ":/usr/bin:/opt/homebrew/bin:/usr/local/bin"
        )
        self.step = "Preparing a disposable device"

    def run(self, *args, timeout=120, check=True):
        r = subprocess.run(
            args, cwd=self.root, env=self.env, input=b"no\n", capture_output=True, timeout=timeout
        )
        if check and r.returncode:
            reason = (r.stderr or r.stdout).decode("utf8", "replace").strip()[-450:]
            raise ValueError(f"{self.step} failed. {reason}")
        return r.stdout.decode("utf8", "replace").strip()

    def start(self, assets):
        src = self.root / "source"
        src.mkdir()
        for name, data in assets.items():
            dest = src / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        if self.runtime == "ios":
            self.ios(src)
        else:
            self.android(src)

    def ios(self, src):
        if platform.system() != "Darwin" or not Path("/usr/bin/xcrun").exists():
            raise ValueError("Install Xcode and an iOS Simulator runtime on macOS first.")
        self.step = "Checking Xcode and iOS runtimes"
        devices = json.loads(self.run("xcrun", "simctl", "list", "runtimes", "-j"))["runtimes"]
        runtimes = [
            r
            for r in devices
            if r["isAvailable"]
            and r["name"].startswith("iOS ")
            and int(r["version"].split(".")[0]) >= 17
            and any(t["name"].startswith("iPhone") for t in r.get("supportedDeviceTypes", []))
        ]
        if not runtimes:
            raise ValueError("Install an iOS Simulator runtime in Xcode Settings.")
        runtime = runtimes[-1]
        types = [d for d in runtime["supportedDeviceTypes"] if d["name"].startswith("iPhone")]
        if not types:
            raise ValueError("Install an iPhone Simulator runtime in Xcode.")
        appid = "local.kaos.preview"
        app = self.root / "Preview.app"
        app.mkdir()
        self.step = "Compiling Swift for iPhone Simulator"
        sdk = self.run("xcrun", "--sdk", "iphonesimulator", "--show-sdk-path")
        self.run(
            "xcrun",
            "--sdk",
            "iphonesimulator",
            "swiftc",
            "-parse-as-library",
            "-sdk",
            sdk,
            "-target",
            platform.machine() + "-apple-ios17.0-simulator",
            *sorted(src.rglob("*.swift")),
            "-o",
            app / "Preview",
        )
        (app / "Info.plist").write_bytes(
            plistlib.dumps(
                dict(
                    CFBundleIdentifier=appid,
                    CFBundleExecutable="Preview",
                    CFBundleDisplayName="Kaos Preview",
                    CFBundleName="Preview",
                    CFBundlePackageType="APPL",
                    CFBundleVersion="1",
                    CFBundleShortVersionString="1.0",
                    MinimumOSVersion="17.0",
                    UIDeviceFamily=[1],
                    UILaunchScreen={},
                )
            )
        )
        self.run("/usr/bin/codesign", "--force", "--sign", "-", app)
        self.step = "Starting an empty iPhone simulator"
        device = self.run(
            "xcrun",
            "simctl",
            "create",
            "Kaos preview " + uuid4().hex[:6],
            next(
                (item["identifier"] for item in types if item["name"] == "iPhone 17"),
                types[-1]["identifier"],
            ),
            runtime["identifier"],
        )
        if not re.fullmatch("[a-fA-F0-9-]{36}", device):
            raise ValueError("Could not identify the new simulator.")
        self.device = device
        self.run("xcrun", "simctl", "bootstatus", device, "-b", timeout=180)
        self.step = "Installing the app on the temporary simulator"
        self.run("xcrun", "simctl", "install", device, app)
        self.step = "Launching the iOS app"
        self.run("xcrun", "simctl", "launch", device, appid)
        self.run(
            "open",
            "-b",
            "com.apple.iphonesimulator",
            "--args",
            "-CurrentDeviceUDID",
            device,
            check=False,
        )
        time.sleep(2)
        if appid not in self.run("xcrun", "simctl", "spawn", device, "launchctl", "list"):
            raise ValueError("The iOS app exited. Check its launch code.")

    def android(self, src):
        if os.name == "nt":
            raise ValueError("Android preview currently needs macOS or Linux with the Android SDK.")
        from kaos.harness.factory_environment import android_paths

        sdk, images, jars, tools, java = android_paths()
        self.adb = sdk / "platform-tools/adb"
        avd = sdk / "cmdline-tools/latest/bin/avdmanager"
        emulator = sdk / "emulator/emulator"
        if not all(path.is_file() for path in (emulator, self.adb, avd)) or not (
            images and tools and jars
        ):
            raise ValueError(
                "Install the Android SDK, platform tools, emulator, command-line tools and a matching Google APIs image."
            )
        if java:
            self.env.update(JAVA_HOME=str(java), PATH=str(java / "bin") + ":" + self.env["PATH"])
        self.env.update(
            ANDROID_HOME=str(sdk),
            ANDROID_AVD_HOME=str(self.root / "avds"),
            ANDROID_USER_HOME=str(self.root / "android"),
        )
        (self.root / "avds").mkdir()
        (self.root / "android").mkdir()
        pkg = re.search(
            r"(?m)^\s*package\s+([A-Za-z]\w*(?:\.[A-Za-z]\w*)+)\s*;",
            next(src.rglob("MainActivity.java")).read_text(),
        )
        if not pkg:
            raise ValueError("MainActivity.java must declare a package.")
        appid = pkg[1]
        self.step = "Building the Android preview with the local SDK"
        jar, bin = jars[-1], tools[-1]
        manifest = self.root / "AndroidManifest.xml"
        manifest.write_text(
            f'<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="{appid}"><uses-sdk android:minSdkVersion="26" android:targetSdkVersion="35"/><application android:label="Kaos Preview" android:theme="@android:style/Theme.Material.Light.NoActionBar"><activity android:name=".MainActivity" android:exported="true"><intent-filter><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent-filter></activity></application></manifest>'
        )
        self.run(bin / "aapt2", "link", "-I", jar, "--manifest", manifest, "-o", "base.apk")
        classes = self.root / "classes"
        classes.mkdir()
        self.run(
            "javac",
            "-proc:none",
            "-source",
            "8",
            "-target",
            "8",
            "-classpath",
            jar,
            "-d",
            classes,
            *sorted(src.rglob("*.java")),
        )
        self.run(
            bin / "d8",
            "--min-api",
            "26",
            "--lib",
            jar,
            "--output",
            self.root,
            *sorted(classes.rglob("*.class")),
        )
        self.run("jar", "uf", "base.apk", "classes.dex")
        self.run(bin / "zipalign", "-f", "4", "base.apk", "ready.apk")
        self.run(
            "keytool",
            "-genkeypair",
            "-keystore",
            "preview.jks",
            "-storepass",
            "preview",
            "-keypass",
            "preview",
            "-alias",
            "preview",
            "-keyalg",
            "RSA",
            "-dname",
            "CN=Local Preview",
            "-validity",
            "2",
        )
        self.run(
            bin / "apksigner",
            "sign",
            "--ks",
            "preview.jks",
            "--ks-pass",
            "pass:preview",
            "ready.apk",
        )
        self.step = "Creating a disposable Android emulator"
        name = "KaosPreview" + uuid4().hex[:8]
        self.run(
            avd,
            "create",
            "avd",
            "-n",
            name,
            "-k",
            ";".join(images[-1].relative_to(sdk).parts),
            "-d",
            "pixel_6",
        )
        with socket.socket() as s, socket.socket() as b:
            for port in range(5570, 5650, 2):
                try:
                    s.bind(("127.0.0.1", port))
                    b.bind(("127.0.0.1", port + 1))
                    break
                except OSError:
                    if s.getsockname()[1]:
                        raise ValueError("The selected emulator port is busy. Try again.") from None
            else:
                raise ValueError("No emulator ports available.")
        self.emulator = subprocess.Popen(
            [
                emulator,
                "-avd",
                name,
                "-port",
                str(port),
                "-no-snapshot",
                "-no-boot-anim",
                "-no-audio",
                "-no-metrics",
            ],
            cwd=self.root,
            env=self.env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        endpoint = "emulator-" + str(port)
        self.step = "Waiting for Android to boot"
        for _ in range(80):
            if self.emulator.poll() is not None:
                raise ValueError(
                    "Emulator stopped during boot. Check the SDK image and hardware acceleration."
                )
            if (
                self.run(
                    self.adb,
                    "-s",
                    endpoint,
                    "shell",
                    "getprop",
                    "sys.boot_completed",
                    check=False,
                    timeout=12,
                )
                == "1"
            ):
                if self.run(self.adb, "-s", endpoint, "emu", "avd", "name").splitlines()[0] != name:
                    raise ValueError("Emulator identity changed. Stopping preview.")
                self.avd_name = name
                self.device = endpoint
                break
            time.sleep(2)
        else:
            raise ValueError("Timed out waiting for Android to boot.")
        self.step = "Installing and starting the Android app"
        self.run(self.adb, "-s", endpoint, "install", "ready.apk")
        self.run(
            self.adb, "-s", endpoint, "shell", "am", "start", "-W", "-n", appid + "/.MainActivity"
        )
        time.sleep(2)
        if not self.run(self.adb, "-s", endpoint, "shell", "pidof", appid):
            raise ValueError("The Android app stopped during launch.")

    def screenshot(self):
        path = self.root / "screen.png"
        if self.runtime == "ios":
            self.run("xcrun", "simctl", "io", self.device, "screenshot", "--display=1", path)
        else:
            if self.emulator.poll() is not None or self.run(
                self.adb, "-s", self.device, "emu", "avd", "name"
            ).splitlines()[:1] != [self.avd_name]:
                raise ValueError("This preview device has stopped.")
            subprocess.run(
                [self.adb, "-s", self.device, "exec-out", "screencap", "-p"],
                env=self.env,
                stdout=path.open("wb"),
                check=True,
                timeout=12,
            )
        data = path.read_bytes()
        if len(data) > 6000000 or not data.startswith(b"\x89PNG"):
            raise ValueError("No preview image available.")
        return base64.b64encode(data).decode("ascii")

    def close(self):
        if self.runtime == "ios" and self.device:
            self.run("xcrun", "simctl", "shutdown", self.device, check=False)
            self.run("xcrun", "simctl", "delete", self.device)
            self.device = None
        if self.emulator and self.emulator.poll() is None:
            self.emulator.terminate()
            try:
                self.emulator.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.emulator.kill()
                self.emulator.wait()
