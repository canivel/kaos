#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
out="${1:?Pass an output directory}/Kaos.app"
mkdir -p "$out"
sdk="$(xcrun --sdk iphonesimulator --show-sdk-path)"
xcrun --sdk iphonesimulator swiftc -sdk "$sdk" -target "$(uname -m)-apple-ios17.0-simulator" -parse-as-library Kaos.swift -o "$out/Kaos"
cat >"$out/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>com.kaosharness.companion.dev</string>
<key>CFBundleName</key><string>Kaos</string>
<key>CFBundleExecutable</key><string>Kaos</string>
<key>CFBundleVersion</key><string>1</string>
<key>CFBundleShortVersionString</key><string>0.1</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>UILaunchScreen</key><dict/>
<key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
PLIST
codesign --sign - --force "$out"
