#!/usr/bin/env bash
# Installs Drystone for the person who runs it, without administrator rights where possible.
# Run it from the unpacked archive. "install.sh --remove" takes the program and its cache off
# again and keeps bookmarks and passwords (~/.config/drystone).
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
data=${XDG_DATA_HOME:-$HOME/.local/share}
home=$data/drystone
menu=$data/applications/drystone.desktop
profile=/etc/apparmor.d/drystone-$(id -un)

# Programs are seen under their real path. On some systems /home is a link to /var/home.
# The folder's name can contain characters that mean something in a pattern.
folders=$(printf '%s\n' "$home" "$(realpath -m "$home")" | sed 's/[][\.*^$+?(){}|]/\\&/g' | paste -sd '|')
running() { pgrep -u "$(id -u)" -f "^($folders)/$1" > /dev/null; }

if [ "${1:-}" = --remove ]; then
  # A running browser would write its cache again.
  if running "(current|versions/[^/]*)/drystone( |$)"; then
    echo "Close Drystone first, then run this again." >&2
    exit 1
  fi
  if [ -x "$home/updater/drystone-updater" ]; then "$home/updater/drystone-updater" --unregister; fi
  pkill -u "$(id -u)" -f "^($folders)/updater/drystone-updater run" || true
  rm -rf "$home" "$menu"
  # The same place as in Chromium (GetUserCacheDirectory). Somebody can have put a data folder of their
  # own there with --user-data-dir. Only data folders contain a file "Local State".
  cache=${XDG_CACHE_HOME:-$HOME/.cache}/drystone
  if [ -n "$(find "$cache" -name "Local State" -print -quit 2> /dev/null)" ]; then
    echo "$cache contains browser data, so it was kept."
  else
    rm -rf "$cache"
  fi
  if [ -f "$profile" ]; then
    echo "To remove the sandbox rule as well: sudo apparmor_parser -R $profile && sudo rm $profile"
  fi
  exit
fi

[ "$(id -u)" != 0 ] || { echo "Run this as yourself, not as root." >&2; exit 1; }
version=$("$here/drystone" --version | awk '{print $2}')
[ -n "$version" ] || { echo "The program does not start on this system." >&2; exit 1; }

mkdir -p "$home/versions" "$data/applications"
target=$home/versions/$version
# Replacing the files of a running browser would break it.
if running "(current|versions/$version)/drystone"; then
  echo "Close Drystone first, then run this again." >&2
  exit 1
fi
previous=$(readlink "$home/current" 2> /dev/null || true)
rm -rf "$target.new"
cp -r "$here" "$target.new"
rm -rf "$target"
mv "$target.new" "$target"
ln -sfn "versions/$version" "$home/current"
# Installs the launcher $home/drystone, and looks for updates from now on.
"$target/drystone-updater" --register
# Keep this version and the one before it, which is the way back if this one fails.
for old in "$home"/versions/*; do
  if [ "$old" != "$target" ] && [ "$old" != "$home/$previous" ]; then rm -rf "$old"; fi
done

# Chromium's sandbox needs user namespaces. Ubuntu 23.10 and newer only allow them to programs
# that have a rule for it.
if [ "$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2> /dev/null)" = 1 ]; then
  echo "This system needs a rule for Drystone's sandbox. It asks for your password once."
  sudo tee "$profile" > /dev/null << RULE
abi <abi/4.0>,
include <tunables/global>

profile drystone-$(id -u) "$home/versions/*/drystone" flags=(unconfined) {
  userns,
}
RULE
  sudo apparmor_parser -r "$profile"
fi

cat > "$menu" << ENTRY
[Desktop Entry]
Type=Application
Name=Drystone
GenericName=Web Browser
Exec="$home/drystone" %U
Icon=$home/current/icon.png
Terminal=false
StartupNotify=true
StartupWMClass=Drystone
Categories=Network;WebBrowser;
MimeType=text/html;application/xhtml+xml;x-scheme-handler/http;x-scheme-handler/https;
Actions=new-window;private-window;

[Desktop Action new-window]
Name=New window
Exec="$home/drystone" --new-window

[Desktop Action private-window]
Name=New private window
Exec="$home/drystone" --incognito
ENTRY
echo "Drystone $version is installed. It is in your app menu."

# Websites use H.264 and AAC a lot. Drystone plays them with the system's FFmpeg library.
if ! ls /usr/lib/x86_64-linux-gnu/libavcodec.so.* /usr/lib64/libavcodec.so.* \
    /usr/lib64/ffmpeg/libavcodec.so.* /usr/lib/libavcodec.so.* 2> /dev/null | grep -q .; then
  like=$(. /etc/os-release && echo " ${ID:-} ${ID_LIKE:-} ")
  case $like in
    *" fedora "*) get="sudo dnf install libavcodec-free openh264" ;;
    *" debian "*) get="sudo apt install ffmpeg" ;;
    *" arch "*) get="sudo pacman -S ffmpeg" ;;
    *) get="install FFmpeg from your system's software sources" ;;
  esac
  echo "Some videos need a part that this system doesn't have yet. To add it: $get"
fi
