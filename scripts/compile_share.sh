#!/usr/bin/env bash
# Compiles one share of the browser into the compiler cache, for scripts/finish.sh.
# In the time that is left it helps with other shares, because some of GitHub's machines
# take almost three times as long as others.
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

# Every share has four parts. Neighbours in the sorted list cost about the same, so dealing
# them out in turn makes all parts equally big. Anyone can download the shares of a public
# repository, so they must not contain compiled H.264 or AAC code: scripts/finish.sh
# compiles that.
siso query inputs -C out/release chrome_public_apk > out/release/inputs.txt
grep '\.o$' out/release/inputs.txt |
  grep -vE '(^|/)obj/third_party/(ffmpeg|openh264)/' | sort > out/release/objects.txt
echo "$(wc -l < out/release/objects.txt) files in $shares shares"

# Compiles one part. Returns 1 once the time is up.
compile() {
  local share=$1 part=$2 left files status=0
  left=$((minutes * 60 - SECONDS))
  [ "$left" -gt 60 ] || return 1
  mapfile -t files < <(awk -v n=$((part * shares + share)) -v all=$((4 * shares)) \
    'NR % all == n' out/release/objects.txt)
  [ "${#files[@]}" -gt 0 ] || { echo "Share $share is empty." >&2; exit 1; }
  echo "Share $share, part $part: ${#files[@]} files, $((left / 60)) minutes left"
  timeout --signal=INT --kill-after=5m "$left" \
    autoninja -C out/release "${files[@]}" || status=$?
  case $status in
    0) return 0 ;;
    124 | 137) return 1 ;;
    *) exit "$status" ;;
  esac
}

compile_all() {
  local part step
  for part in 0 1 2 3; do
    compile "$share" "$part" || return 0
  done
  # Other machines start with part 0, so help from the other end. Steps of 5 spread the
  # helpers over the shares.
  for part in 3 2; do
    for step in 5 10 15; do
      compile $(((share + step) % shares)) "$part" || return 0
    done
  done
}

compile_all
ccache --show-stats
if find out/release -path '*/obj/third_party/ffmpeg/*.o' -o \
  -path '*/obj/third_party/openh264/*.o' | grep .; then
  echo "This share contains compiled H.264 or AAC code, so it must not be saved." >&2
  exit 1
fi
