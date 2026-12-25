#!/usr/bin/env bash
# Compiles one share of the browser into the compiler cache, for scripts/finish.sh.
# Usage: scripts/compile_share.sh <work folder> <share, from 0> <number of shares> <minutes>
# What is not ready in time is left to finish.sh.
set -euo pipefail

usage="usage: scripts/compile_share.sh <work folder> <share, from 0> <number of shares> <minutes>"
scripts=$(cd "$(dirname "$0")" && pwd)
work=$(realpath "${1:?$usage}")
share=${2:?$usage}
shares=${3:?$usage}
minutes=${4:?$usage}
. "$scripts/environment.sh" "$work"

"$scripts/configure.sh" "$work"
cd "$work/src"

# Neighbours in the sorted list cost about the same, so dealing them out in turn gives
# every machine a fair share. Anyone can download the shares of a public repository, so
# they must not contain compiled H.264 or AAC code: scripts/finish.sh compiles that.
siso query inputs -C out/release chrome_public_apk > out/release/inputs.txt
mapfile -t files < <(grep '\.o$' out/release/inputs.txt |
  grep -vE '(^|/)obj/third_party/(ffmpeg|openh264)/' | sort |
  awk -v share="$share" -v shares="$shares" 'NR % shares == share')
echo "Share $share of $shares: ${#files[@]} files"
[ "${#files[@]}" -gt 0 ] || { echo "Nothing to compile, the file list must be wrong." >&2; exit 1; }

status=0
timeout --signal=INT --kill-after=5m "${minutes}m" \
  autoninja -C out/release "${files[@]}" || status=$?
ccache --show-stats
if find out/release -path '*/obj/third_party/ffmpeg/*.o' -o \
  -path '*/obj/third_party/openh264/*.o' | grep .; then
  echo "This share contains compiled H.264 or AAC code, so it must not be saved." >&2
  exit 1
fi
if [ "$status" = 124 ] || [ "$status" = 137 ]; then
  echo "Time is up, scripts/finish.sh compiles the rest."
  exit 0
fi
exit "$status"
