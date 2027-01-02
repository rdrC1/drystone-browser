#!/usr/bin/env bash
# Compiles one share of the browser into the compiler cache, for scripts/finish.sh.
# What is not ready in time is left to finish.sh.
# Usage: scripts/compile_share.sh <work folder> prepare <number of shares> <minutes>
#        scripts/compile_share.sh <work folder> part <share, from 0> <part, from 0 to 3>
#        scripts/compile_share.sh <work folder> help <share>
# "help" compiles parts of slower machines until the time is up: scripts/next_part.py.
set -euo pipefail

scripts=$(cd "$(dirname "$0")" && pwd)
usage=$(sed -n 's/^# Usage: //p; s/^#        scripts/scripts/p' "$0")
work=$(realpath "${1:?$usage}")
command=${2:?$usage}
share=${3:?$usage}
. "$scripts/environment.sh" "$work"

prepare() {
  local shares=$1 minutes=$2
  echo $(($(date +%s) + minutes * 60)) > "$work/deadline"
  echo "$shares" > "$work/shares-count"

  mkdir -p "$work/ccache"
  "$scripts/configure.sh" "$work"
  cd "$work/src"
  siso query inputs -C out/release chrome_public_apk > out/release/inputs.txt
  siso query graph -C out/release |
    "$scripts/list_objects.py" out/release/inputs.txt > out/release/objects.txt
  echo "$(wc -l < out/release/objects.txt) files in $shares shares"
  # Anyone can download the shares of a public repository, so they must not contain the
  # codecs that scripts/check_codecs.py looks for in the finished app.
  if grep -E \
    '/third_party/openh264/|/ffmpeg_internal/(autorename_libavcodec_\w*)?(h264[^5]|aacdec|aacps|aacsbr)' \
    out/release/objects.txt; then
    echo "These settings compile H.264 or AAC codecs into the app." >&2
    exit 1
  fi
}

# Compiles one part. Returns 1 once the time is up.
# Every share has four parts. Neighbours in the sorted list cost about the same, so dealing
# them out in turn makes all parts equally big. scripts/list_objects.py leaves out the exceptions.
compile() {
  local share=$1 part=$2 shares left files status=0
  shares=$(cat "$work/shares-count")
  left=$(($(cat "$work/deadline") - $(date +%s)))
  [ "$left" -gt 60 ] || { echo "The time is up."; return 1; }
  cd "$work/src"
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

help_others() {
  local own=$1 next helped=()
  while next=$("$scripts/next_part.py" "$own" "$(cat "$work/shares-count")" "${helped[@]}") &&
    [ -n "$next" ]; do
    # shellcheck disable=SC2086 # a share and a part
    compile $next || return 0
    helped+=("${next/ /.}")
  done
}

case $command in
  prepare) prepare "$share" "${4:?$usage}" ;;
  part) compile "$share" "${4:?$usage}" || true ;;
  help)
    help_others "$share"
    ccache --show-stats
    ;;
  *)
    echo "$usage" >&2
    exit 2
    ;;
esac
