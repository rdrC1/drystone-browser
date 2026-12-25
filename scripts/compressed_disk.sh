#!/usr/bin/env bash
# Mounts a compressed file system, so that the build fits on a small disk.
# Usage: scripts/compressed_disk.sh <image file> <mount folder> <size in GB>
set -euo pipefail

usage="usage: scripts/compressed_disk.sh <image file> <mount folder> <size in GB>"
image=${1:?$usage}
folder=${2:?$usage}
size=${3:?$usage}

free=$(($(df --output=avail -B1M "$(dirname "$image")" | tail -1) / 1024))
if [ "$free" -lt "$size" ]; then
  echo "The build needs $size GB of free disk, but only $free GB are free." >&2
  exit 1
fi

# Reserving the space now means it cannot run out halfway through the build.
fallocate -l "${size}G" "$image"
mkfs.btrfs -q --metadata single "$image"
sudo mkdir -p "$folder"
sudo mount -o loop,compress=zstd:1,noatime,nodiscard "$image" "$folder"
sudo chown "$(id -u):$(id -g)" "$folder"
df -h "$folder"
