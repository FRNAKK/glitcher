#!/bin/bash
# Sign Glitcher.app with a Developer ID certificate, notarize it with Apple and
# staple the ticket, so it opens with a double-click on any Mac (no "Open Anyway").
#
# Usage: packaging/macos/sign_and_notarize.sh Glitcher.app
# Needs these environment variables (GitHub secrets in .github/workflows/macos.yml):
#   MACOS_CERT_P12       Developer ID Application certificate + key, .p12, base64
#   MACOS_CERT_PASSWORD  password of that .p12
#   APPLE_ID             Apple ID of the developer account
#   APPLE_TEAM_ID        10-character team ID
#   APPLE_APP_PASSWORD   app-specific password of that Apple ID (appleid.apple.com)
set -euo pipefail
APP="$1"
HERE="$(cd "$(dirname "$0")" && pwd)"

# Throwaway keychain holding the certificate.
KEYCHAIN="$RUNNER_TEMP/signing.keychain-db"
KC_PASS="$(uuidgen)"
echo "$MACOS_CERT_P12" | base64 --decode > "$RUNNER_TEMP/cert.p12"
security create-keychain -p "$KC_PASS" "$KEYCHAIN"
security set-keychain-settings -lut 21600 "$KEYCHAIN"
security unlock-keychain -p "$KC_PASS" "$KEYCHAIN"
security import "$RUNNER_TEMP/cert.p12" -k "$KEYCHAIN" -P "$MACOS_CERT_PASSWORD" -T /usr/bin/codesign
security set-key-partition-list -S apple-tool:,apple: -s -k "$KC_PASS" "$KEYCHAIN" >/dev/null
security list-keychains -d user -s "$KEYCHAIN" $(security list-keychains -d user | tr -d '"')
rm -f "$RUNNER_TEMP/cert.p12"
IDENTITY="$(security find-identity -v -p codesigning "$KEYCHAIN" | awk -F'"' '/Developer ID Application/ {print $2; exit}')"
[ -n "$IDENTITY" ] || { echo "no Developer ID Application certificate in MACOS_CERT_P12"; exit 1; }
echo "signing as: $IDENTITY"

sign() {
  codesign --force --timestamp --options runtime --entitlements "$HERE/entitlements.plist" \
    --keychain "$KEYCHAIN" --sign "$IDENTITY" "$1"
}
# Inside out: every Mach-O file first, then the frameworks, then the app.
while IFS= read -r -d '' f; do
  if file -b "$f" | grep -q "Mach-O"; then sign "$f"; fi
done < <(find "$APP/Contents" -type f -print0)
while IFS= read -r -d '' fw; do sign "$fw"; done < <(find "$APP/Contents" -type d -name "*.framework" -print0)
sign "$APP"
codesign --verify --deep --strict --verbose=2 "$APP"

# Notarize (Apple scans it, a few minutes) and staple the ticket to the app.
ditto -c -k --keepParent "$APP" "$RUNNER_TEMP/notarize.zip"
xcrun notarytool submit "$RUNNER_TEMP/notarize.zip" --apple-id "$APPLE_ID" \
  --team-id "$APPLE_TEAM_ID" --password "$APPLE_APP_PASSWORD" --wait --timeout 30m
xcrun stapler staple "$APP"
spctl --assess --type execute --verbose=2 "$APP"
security delete-keychain "$KEYCHAIN"
