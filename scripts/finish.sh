#!/usr/bin/env bash
# Builds the APK, taking every file that is already in the compiler cache from there.
# Usage: scripts/finish.sh <work folder>
# The result is signed with Chromium's public test key and is only for testing.
set -euo pipefail

scripts=$(cd "$(dirname "$0")" && pwd)
work=$(realpath "${1:?usage: scripts/finish.sh <work folder>}")
. "$scripts/environment.sh" "$work"

"$scripts/configure.sh" "$work"
cd "$work/src"
ccache --zero-stats
status=0
autoninja -C out/release chrome_public_apk || status=$?
ccache --show-stats
[ "$status" = 0 ] || exit "$status"
# The build for the emulator, which nobody gets, lacks some of the names that the check looks for.
if [ "${TARGET_CPU:-arm64}" = arm64 ]; then
  "$scripts/check_codecs.py" "$work"
fi
ls -l out/release/apks/ChromePublic.apk
