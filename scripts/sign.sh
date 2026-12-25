#!/usr/bin/env bash
# Signs an APK with the release key and checks the result.
# Usage: scripts/sign.sh <unsigned.apk> <signed.apk> <version code>
# Needs ANDROID_HOME, and the key in SIGNING_KEY and SIGNING_KEY_PASSWORD. They are secrets of
# the "release" environment on GitHub, see docs/releasing.md.
set -euo pipefail

usage="usage: scripts/sign.sh <unsigned.apk> <signed.apk> <version code>"
repo=$(cd "$(dirname "$0")/.." && pwd)
input=${1:?$usage}
output=${2:?$usage}
code=${3:?$usage}
: "${SIGNING_KEY:?The secret SIGNING_KEY is missing.}"
: "${SIGNING_KEY_PASSWORD:?The secret SIGNING_KEY_PASSWORD is missing.}"
tools=$ANDROID_HOME/build-tools/37.0.0
certificate=$repo/signing-certificate.pem

fail() {
  echo "$1" >&2
  exit 1
}

[ -f "$certificate" ] || fail "signing-certificate.pem is missing."
[ "$("$tools/aapt2" dump packagename "$input")" = io.github.rdrc1.drystone ] ||
  fail "This is not the final app id."
badging=$("$tools/aapt2" dump badging "$input")
grep -q "^package: .*versionCode='$code'" <<< "$badging" || fail "The version code is not $code."
! grep -qE '^(application-debuggable|testOnly)' <<< "$badging" || fail "This is a debug build."

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
umask 077
base64 --decode <<< "$SIGNING_KEY" > "$work/key.pk8" 2> /dev/null ||
  fail "SIGNING_KEY is damaged."

"$tools/apksigner" sign --key "$work/key.pk8" --key-pass env:SIGNING_KEY_PASSWORD \
  --cert "$certificate" --v1-signing-enabled false --v2-signing-enabled true \
  --v3-signing-enabled true --v4-signing-enabled false --alignment-preserved true \
  --out "$output" "$input"

expected=$(openssl x509 -in "$certificate" -outform DER | sha256sum | cut -d' ' -f1)
signers=$("$tools/apksigner" verify --verbose --print-certs "$output" |
  sed -n 's/^.*certificate SHA-256 digest: //p' | sort -u)
[ "$signers" = "$expected" ] || fail "The APK is signed with the wrong key."
"$tools/zipalign" -c -P 16 4 "$output" > /dev/null || fail "The APK is not aligned."
echo "Signed. Certificate SHA-256: $expected"
