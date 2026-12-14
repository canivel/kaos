#!/bin/bash
# A fresh hosted runner signs one architecture. Never run code from the DMG.
set -euo pipefail
umask 077
: "${KAOS_P12_BASE64:?Missing Developer ID identity}"
: "${KAOS_P12_PASSWORD:?Missing identity password}"
: "${KAOS_NOTARY_KEY_BASE64:?Missing notarization key}"
: "${KAOS_NOTARY_KEY_ID:?Missing notarization key ID}"
: "${KAOS_NOTARY_ISSUER:?Missing notarization issuer}"
: "${RUNNER_TEMP:?Missing temporary folder}"
case "$ARCH" in arm64|x86_64) ;; *) exit 1;; esac
work=$(mktemp -d "$RUNNER_TEMP/kaos-sign.XXXXXX")
keychain="$work/temporary.keychain-db"
cleanup() {
  security delete-keychain "$keychain" >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
printf %s "$KAOS_P12_BASE64" | /usr/bin/base64 -D > "$work/identity.p12"
printf %s "$KAOS_NOTARY_KEY_BASE64" | /usr/bin/base64 -D > "$work/AuthKey_$KAOS_NOTARY_KEY_ID.p8"
unset KAOS_P12_BASE64 KAOS_NOTARY_KEY_BASE64
password=$(openssl rand -hex 32)
security create-keychain -p "$password" "$keychain"
security set-keychain-settings -lut 7200 "$keychain"
security unlock-keychain -p "$password" "$keychain"
security import "$work/identity.p12" -P "$KAOS_P12_PASSWORD" -f pkcs12 -T /usr/bin/codesign -k "$keychain"
unset KAOS_P12_PASSWORD
rm "$work/identity.p12"
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$password" "$keychain" >/dev/null
security list-keychains -d user -s "$keychain"
identity=$(security find-identity -v -p codesigning "$keychain" | awk '/"Developer ID Application: / {print $2}')
[[ "$identity" =~ ^[A-F0-9]{40}$ ]] || { echo 'Expected one valid Developer ID Application identity'; exit 1; }
export KAOS_SIGN_IDENTITY="$identity"
export KAOS_NOTARY_PROFILE="kaos-ci"
export KAOS_NOTARY_KEYCHAIN="$keychain"
xcrun notarytool store-credentials "$KAOS_NOTARY_PROFILE" --keychain "$keychain" \
  --key "$work/AuthKey_$KAOS_NOTARY_KEY_ID.p8" --key-id "$KAOS_NOTARY_KEY_ID" --issuer "$KAOS_NOTARY_ISSUER"
unset KAOS_NOTARY_ISSUER KAOS_NOTARY_KEY_ID
python3 packaging/macos_release.py "staging/KAOS-$VERSION-macos-$ARCH.dmg" \
  --arch "$ARCH" --version "$VERSION" --sign-to verified
