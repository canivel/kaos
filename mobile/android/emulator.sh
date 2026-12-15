#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
out="${1:?Pass an absolute output directory}"
sdk="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
tools="$sdk/build-tools/36.0.0"
jar="$sdk/platforms/android-36/android.jar"
export JAVA_HOME="${JAVA_HOME:-/opt/homebrew/opt/openjdk@17}"
export PATH="$JAVA_HOME/bin:$tools:$PATH"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
aapt2 compile --dir res -o "$tmp/resources.zip"
aapt2 link -o "$tmp/raw.apk" -I "$jar" --manifest AndroidManifest.xml --min-sdk-version 28 --target-sdk-version 36 "$tmp/resources.zip"
javac --release 17 -classpath "$jar" -d "$tmp/classes" Main.java
d8 --lib "$jar" --min-api 28 --output "$tmp" "$tmp"/classes/com/kaosharness/companion/dev/*.class
(cd "$tmp" && zip -q raw.apk classes.dex)
zipalign -f 4 "$tmp/raw.apk" "$tmp/aligned.apk"
keytool -genkeypair -alias dev -dname CN=KaosSimulator -keyalg RSA -keystore "$tmp/dev.p12" -storepass emulator -validity 2 >/dev/null
apksigner sign --ks "$tmp/dev.p12" --ks-pass pass:emulator --out "$out/Kaos.apk" "$tmp/aligned.apk"
apksigner verify "$out/Kaos.apk"
