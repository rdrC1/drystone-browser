#!/usr/bin/env bash
# Packs the output folder of a finished build, and unpacks it for the next one: scripts/reuse.py.
# Usage: scripts/out_folder.sh pack <work folder> <file>
#        scripts/out_folder.sh unpack <work folder> <file>
set -euo pipefail

usage=$(sed -n 's/^# Usage: //p; s/^#        scripts/scripts/p' "$0")
command=${1:?$usage}
work=$(realpath "${2:?$usage}")
file=$(realpath -m "${3:?$usage}")

case $command in
  pack)
    # The dates of the files must stay exact, because the build compares them. Its own reports of
    # hundreds of megabytes are not needed.
    tar --format=posix --exclude='siso_*' -C "$work/src/out" -cf - release |
      zstd -q -T0 -3 -o "$file"
    ls -l "$file"
    ;;
  unpack)
    rm -rf "$work/src/out"
    mkdir -p "$work/src/out"
    zstd -q -dc "$file" | tar -C "$work/src/out" -xf -
    ;;
  *)
    echo "$usage" >&2
    exit 2
    ;;
esac
