#!/usr/bin/env bash
# Tests "install.sh --remove" in a home folder that is thrown away.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export HOME=$work/home
unset XDG_DATA_HOME XDG_CONFIG_HOME XDG_CACHE_HOME
real="$work/c++ x[1 p(q) a.b"
mkdir "$real"
ln -s "$real" "$HOME"  # /home is a link on Fedora's image based systems.
home=$HOME/.local/share/drystone
failed=0

check() {
  if "${@:2}"; then echo "ok   $1"; else echo "FAIL $1"; failed=1; fi
}

put() {
  mkdir -p "$home/versions/1.2.3.4" "$home/updater" "$HOME/.config/drystone/Default" \
    "$HOME/.cache/drystone/Default/Cache" "$HOME/.cache/drystone-work/Default/Cache"
  touch "$HOME/.config/drystone/Local State" "$HOME/.cache/drystone/Default/Cache/index"
  cp "$(command -v sleep)" "$home/versions/1.2.3.4/drystone"
  printf '#!/bin/sh\n' > "$home/updater/drystone-updater"
  chmod +x "$home/updater/drystone-updater"
}

remove() { "$here/install.sh" --remove > "$work/output" 2>&1; }

put
"$real/.local/share/drystone/versions/1.2.3.4/drystone" 60 &
browser=$!
sleep 0.2
check "refuses while the browser runs" eval '! remove && [ -d "$home" ] && [ -d "$HOME/.cache/drystone" ]'
kill $browser
wait $browser 2> /dev/null || true

# An updater at work. Only its name and its first argument count here.
mkfifo "$work/pipe"
echo 'read -r _ < pipe' > "$work/run"
(cd "$work" && exec -a "$real/.local/share/drystone/updater/drystone-updater" bash run) &
updater=$!
sleep 0.2
check "the updater's stand-in runs" kill -0 $updater
check "removes the program" eval 'remove && [ ! -e "$home" ]'
sleep 0.2
check "ends the updater" eval '! kill -0 $updater 2> /dev/null'
check "removes the cache" [ ! -e "$HOME/.cache/drystone" ]
check "keeps the settings" [ -f "$HOME/.config/drystone/Local State" ]
check "keeps the cache of another data folder" [ -d "$HOME/.cache/drystone-work/Default/Cache" ]
check "works a second time" remove

put
mkdir "$HOME/.cache/drystone/own"
touch "$HOME/.cache/drystone/own/Local State"
check "keeps a data folder within the cache" eval 'remove && [ -f "$HOME/.cache/drystone/own/Local State" ]'

put
rm -rf "$HOME/.cache/drystone"
mkdir "$work/elsewhere"
touch "$work/elsewhere/file"
ln -s "$work/elsewhere" "$HOME/.cache/drystone"
check "does not follow a link" eval 'remove && [ ! -L "$HOME/.cache/drystone" ] && [ -f "$work/elsewhere/file" ]'

kill $updater 2> /dev/null || true
exit $failed
