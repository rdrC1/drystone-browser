#!/usr/bin/env bash
# Signs an APK with the release key. Run scripts/check_apk.sh before and after it.
# Usage: scripts/sign.sh <unsigned.apk> <signed.apk>
# Needs ANDROID_HOME, Java 21, and the key in SIGNING_KEY and SIGNING_KEY_PASSWORD. They are
# secrets of the "release" environment on GitHub, see docs/releasing.md.
set -euo pipefail

usage="usage: scripts/sign.sh <unsigned.apk> <signed.apk>"
repo=$(cd "$(dirname "$0")/.." && pwd)
input=${1:?$usage}
output=${2:?$usage}
: "${SIGNING_KEY:?The secret SIGNING_KEY is missing.}"
: "${SIGNING_KEY_PASSWORD:?The secret SIGNING_KEY_PASSWORD is missing.}"

fail() {
  echo "$1" >&2
  exit 1
}

# Older versions cannot open the encrypted key. apksigner takes Java from PATH.
java=$(java -XshowSettings:properties -version 2>&1 |
  sed -n 's/^ *java\.specification\.version = //p')
[ "${java%%.*}" -ge 21 ] || fail "Signing needs Java 21 or newer, this is $java."

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
umask 077
. "$repo/scripts/signing_key.sh"
write_signing_key "$work/key.pk8" || fail "SIGNING_KEY is damaged."
clean_password

"$ANDROID_HOME/build-tools/37.0.0/apksigner" sign \
  --key "$work/key.pk8" --key-pass env:SIGNING_KEY_PASSWORD \
  --cert "$repo/signing-certificate.pem" --v1-signing-enabled false --v2-signing-enabled true \
  --v3-signing-enabled true --v4-signing-enabled false --alignment-preserved true \
  --out "$output" "$input"
