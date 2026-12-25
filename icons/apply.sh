#!/usr/bin/env bash
# Copies the Drystone icons over Chromium's. Usage: apply.sh <chromium src>
# Fails if a file it replaces is gone, so a Chromium update cannot bring the old logo back unnoticed.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
src=$(cd "${1:?usage: apply.sh <chromium src>}" && pwd)
major=$(sed -n 's/^MAJOR=//p' "$src/chrome/VERSION")
[ -n "$major" ] || { echo "No version in $src/chrome/VERSION" >&2; exit 1; }
# Moved in Chromium 160. Before that, overlay-159/ has it at its old path.
moved=./chrome/browser/ui/android/theme/java/res/drawable/chrome_logo_24dp.xml

copy() {
  cd "$here/$1"
  find . -type f | while read -r file; do
    if [ "$major" -lt 160 ] && [ "$file" = "$moved" ]; then continue; fi
    [ -f "$src/$file" ] || { echo "Icon target is missing in Chromium: $file" >&2; exit 1; }
    cp "$file" "$src/$file"
  done
}
copy overlay
if [ "$major" -lt 160 ]; then copy overlay-159; fi
