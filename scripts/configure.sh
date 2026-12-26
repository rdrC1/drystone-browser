#!/usr/bin/env bash
# Sets up the output folder. Several machines can then share compiled files through ccache.
# Usage: scripts/configure.sh <work folder>
# TARGET_CPU=x64 builds for an emulator instead of a phone.
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
work=$(realpath "${1:?usage: scripts/configure.sh <work folder>}")
. "$repo/scripts/environment.sh" "$work"
cd "$work/src"

# A fresh download has new file times. The shared compiler module contains them, so
# without this no machine could use what another one compiled.
find . -path ./out -prune -o -type f -print0 | xargs -0 touch --no-dereference --date=2020-01-01

mkdir -p out/release
{
  sed "s/^target_cpu = .*/target_cpu = \"${TARGET_CPU:-arm64}\"/" "$repo/args.gn"
  echo
  echo 'cc_wrapper = "ccache"'
} > out/release/args.new
if cmp -s out/release/args.new out/release/args.gn; then
  rm out/release/args.new
else
  mv out/release/args.new out/release/args.gn
fi
gn gen out/release --fail-on-unused-args
