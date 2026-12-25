#!/usr/bin/env bash
# Proves that the updater of an installed app works: a version whose updater is broken could
# never be replaced by a better one.
# Usage: scripts/check_updater.sh <app id> [version code it must find, or none]
# "none" is for the very first release: GitHub must answer that there is nothing yet.
# Needs a running emulator, with the app installed over an older version or started once.
set -euo pipefail

usage="usage: scripts/check_updater.sh <app id> [version code it must find, or none]"
app=${1:?$usage}
code=${2:-}
adb=$ANDROID_HOME/platform-tools/adb
check=1900000001
answer="Newest release: ${code:-[0-9]}"
if [ "$code" = none ]; then answer="Answer 404"; fi

# Lines from before must not count. Android sometimes refuses to clear the log for a moment.
for attempt in {1..10}; do
  if "$adb" logcat -c; then break; fi
  if [ "$attempt" = 10 ]; then
    echo "Cannot clear the log." >&2
    exit 1
  fi
  sleep 1
done
for _ in {1..12}; do
  # Also proves that the app plans its regular checks by itself.
  "$adb" shell cmd jobscheduler run -f "$app" $check || true
  sleep 5
  if "$adb" logcat -d -s DrystoneUpdater | grep "$answer"; then
    exit 0
  fi
done
"$adb" logcat -d -s DrystoneUpdater AndroidRuntime | tail -50
echo "The updater of the installed app does not work." >&2
exit 1
