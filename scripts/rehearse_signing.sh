#!/usr/bin/env bash
# Does to a built app what release.yml does before publishing, with a throwaway key.
# Usage: scripts/rehearse_signing.sh <APK> <Chromium version> <version code> <output folder>
# Replaces signing-certificate.pem in this checkout. Needs ANDROID_HOME, Java 21 and node.
set -euo pipefail

usage="usage: scripts/rehearse_signing.sh <APK> <Chromium version> <version code> <output folder>"
apk=$(realpath "${1:?$usage}")
version=${2:?$usage}
code=${3:?$usage}
output=${4:?$usage}
cd "$(dirname "$0")/.."

key=$(mktemp -d)
trap 'rm -rf "$key"' EXIT
node scripts/test_signing_key.mjs "$key"
cp "$key/signing-certificate.pem" .
SIGNING_KEY=$(cat "$key/SIGNING_KEY")
SIGNING_KEY_PASSWORD=$(cat "$key/SIGNING_KEY_PASSWORD")
export SIGNING_KEY SIGNING_KEY_PASSWORD

mkdir -p "$output"
scripts/check_apk.sh "$apk" "$code"
scripts/sign.sh "$apk" "$output/Drystone.apk"
scripts/check_apk.sh "$output/Drystone.apk" "$code" signed
revision=$((code % 100))
tag=$version
if [ "$revision" != 0 ]; then tag=$version-$revision; fi
scripts/release.py describe "$tag" "$code" "$output"
ls -l "$output"
cat "$output/update.json"
