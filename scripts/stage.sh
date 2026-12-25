#!/usr/bin/env bash
# Builds for a limited time, so that a long build can continue in another job.
# Usage: scripts/stage.sh <work folder> <minutes>
# Exit code: 0 = APK finished, 75 = time is up and the next stage can continue.
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
cd "${1:?usage: scripts/stage.sh <work folder> <minutes>}"
minutes=${2:?usage: scripts/stage.sh <work folder> <minutes>}
export DEPOT_TOOLS_UPDATE=0
export PATH="$PWD/depot_tools:$PATH"
cd src

# A fresh download has new file times, which would make finished work look outdated.
find . -path ./out -prune -o -type f -print0 | xargs -0 touch --no-dereference --date=2020-01-01

mkdir -p out/release
cmp -s "$repo/args.gn" out/release/args.gn || cp "$repo/args.gn" out/release/args.gn
gn gen out/release --fail-on-unused-args

status=0
timeout --signal=INT --kill-after=5m "${minutes}m" \
  autoninja -C out/release chrome_public_apk || status=$?
if [ "$status" = 0 ]; then
  ls -l out/release/apks/ChromePublic.apk
elif [ "$status" = 124 ] || [ "$status" = 137 ]; then
  # 124: stopped when asked. 137: had to be killed; the build redoes what was cut off.
  echo "Time is up, the next stage continues."
  exit 75
fi
exit "$status"
