#!/usr/bin/env bash
# TEMPORARY: puts the app's files of one of the two versions in place.
set -euo pipefail
folders=(patches dark safe_browsing updater icons args.gn)
if [ "$1" = old ]; then
  git checkout "$OLD" -- "${folders[@]}"
  scripts/release.py apply "$VERSION" 815411200
else
  git checkout "$DARK" -- "${folders[@]}"
  git checkout "$UPDATER" -- updater patches/0020-update-itself.patch patches/0023-come-to-the-front-only-for-the-user.patch
  scripts/release.py apply "$VERSION" "${2:-815411201}"
fi
# The compiled files are from before this setting.
sed -i '/^exclude_unwind_tables/d' args.gn
git status --short | head -30
