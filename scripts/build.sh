#!/usr/bin/env bash
# Builds the APK from a folder made by scripts/prepare.sh.
# Usage: scripts/build.sh <work folder>
# The result is signed with Chromium's public test key and is only for testing.
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
cd "${1:?usage: scripts/build.sh <work folder>}"
export DEPOT_TOOLS_UPDATE=0
export PATH="$PWD/depot_tools:$PATH"
cd src

mkdir -p out/release
cp "$repo/args.gn" out/release/args.gn
gn gen out/release --fail-on-unused-args
autoninja -C out/release chrome_public_apk
ls -l out/release/apks/ChromePublic.apk
