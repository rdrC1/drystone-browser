#!/usr/bin/env bash
# The last test of a release: update from the release before it, start, and look for updates.
# Usage: scripts/test_signed_app.sh <signed APK with the final app id> [release before it]
# Without the second one, it downloads the last release.
# Needs a running emulator, and the gh program with access to this repository.
set -euo pipefail

apk=${1:?usage: scripts/test_signed_app.sh <signed APK with the final app id> [release before it]}
before=${2:-}
scripts=$(cd "$(dirname "$0")" && pwd)
app=io.github.rdrc1.drystone
export ADB="$ANDROID_HOME/platform-tools/adb"

last=$(mktemp -d)
finish() {
  status=$?
  rm -rf "$last"
  if [ "$status" != 0 ]; then timeout 30 "$ADB" logcat -d -b crash | tail -80 || true; fi
  exit "$status"
}
trap finish EXIT
if [ -n "$before" ]; then
  "$scripts/start_test.sh" "$apk" "$before"
  "$scripts/check_updater.sh" "$app"
elif gh release download --repo "$GITHUB_REPOSITORY" --pattern Drystone.apk --dir "$last"; then
  "$scripts/start_test.sh" "$apk" "$last/Drystone.apk"
  "$scripts/check_updater.sh" "$app"
elif [ "$(gh api "repos/$GITHUB_REPOSITORY/releases" --jq length)" = 0 ]; then
  "$scripts/start_test.sh" "$apk"
  "$scripts/check_updater.sh" "$app" none
else
  echo "Cannot download the last release." >&2
  exit 1
fi
