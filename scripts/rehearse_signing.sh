#!/usr/bin/env bash
# Does to a built app what release.yml does before publishing, with a throwaway key.
# Usage: scripts/rehearse_signing.sh <APK> <Chromium version> <version code> <output folder>
#          [last release]
# The last release gets a signature of the throwaway key as before.apk, because Android would not
# update it to an app with another key.
# Replaces signing-certificate.pem in this checkout. Needs ANDROID_HOME, Java 21 and node.
set -euo pipefail

usage="usage: scripts/rehearse_signing.sh <APK> <Chromium version> <version code> <output folder> [last release]"
apk=$(realpath "${1:?$usage}")
version=${2:?$usage}
code=${3:?$usage}
output=${4:?$usage}
last=${5:+$(realpath "$5")}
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
if [ -n "$last" ]; then scripts/sign.sh "$last" "$output/before.apk"; fi
revision=$((code % 100))
tag=$version
if [ "$revision" != 0 ]; then tag=$version-$revision; fi
scripts/release.py describe "$tag" "$code" "$output"
ls -l "$output"
cat "$output/update.json"
