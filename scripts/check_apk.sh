#!/usr/bin/env bash
# Checks an APK before and after signing. Needs no secrets, so that a manipulated APK cannot get
# at any.
# Usage: scripts/check_apk.sh <apk> <version code> [signed]
# With "signed", the signature must also belong to signing-certificate.pem.
set -euo pipefail

usage="usage: scripts/check_apk.sh <apk> <version code> [signed]"
repo=$(cd "$(dirname "$0")/.." && pwd)
apk=${1:?$usage}
code=${2:?$usage}
tools=$ANDROID_HOME/build-tools/37.0.0

fail() {
  echo "$1" >&2
  exit 1
}

[ "$("$tools/aapt2" dump packagename "$apk")" = io.github.rdrc1.drystone ] ||
  fail "This is not the final app id."
badging=$("$tools/aapt2" dump badging "$apk")
grep -q "^package: .*versionCode='$code'" <<< "$badging" || fail "The version code is not $code."
! grep -qE '^(application-debuggable|testOnly)' <<< "$badging" || fail "This is a debug build."
"$tools/zipalign" -c -P 16 4 "$apk" > /dev/null || fail "The APK is not aligned."

if [ "${3:-}" = signed ]; then
  expected=$(openssl x509 -in "$repo/signing-certificate.pem" -outform DER |
    sha256sum | cut -d' ' -f1)
  signers=$("$tools/apksigner" verify --verbose --print-certs "$apk" |
    sed -n 's/^.*certificate SHA-256 digest: //p' | sort -u)
  [ "$signers" = "$expected" ] || fail "The APK is not signed with the release key."
  echo "Signed with the release key, SHA-256 $expected"
fi
