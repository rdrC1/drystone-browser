#!/usr/bin/env bash
# Downloads the Chromium version in chromium-version.txt and applies our patches and icons.
# Usage: scripts/prepare.sh <work folder>
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
work=${1:?usage: scripts/prepare.sh <work folder>}
version=$(<"$repo/chromium-version.txt")
chromium=https://chromium.googlesource.com/chromium/src.git

mkdir -p "$work"
cd "$work"
work=$PWD

# The None entries are test data and benchmarks, which the browser does not need.
cat > .gclient <<CONFIG
solutions = [{
  "name": "src",
  "url": "$chromium",
  "managed": False,
  "custom_vars": {"checkout_pgo_profiles": True},
  "custom_deps": {
    "src/third_party/angle/third_party/VK-GL-CTS/src": None,
    "src/third_party/crossbench-web-tests": None,
    "src/third_party/jetstream/main": None,
    "src/third_party/jetstream/v2.2": None,
    "src/third_party/jetstream/v3.0": None,
    "src/third_party/speedometer/main": None,
    "src/third_party/speedometer/v2.0": None,
    "src/third_party/speedometer/v2.1": None,
    "src/third_party/speedometer/v3.0": None,
    "src/third_party/speedometer/v3.1": None,
    "src/third_party/webpagereplay": None,
  },
}]
target_os = ["android"]
CONFIG

[ -d src/.git ] || git init -q src
cd src
git sparse-checkout set --no-cone '/*' '!/third_party/blink/web_tests/*/'
git fetch --depth 1 "$chromium" "refs/tags/$version"
git checkout -q --force FETCH_HEAD

# Google's profile says which code should be fast, and comes with the order of the code in the app.
# Every phone file is compiled with it, so a new one means compiling them all again. Fixes for the
# same series of versions hardly change it, so they keep the one that speed-profile.txt names.
read -r series profile < "$repo/speed-profile.txt"
if [ "$(cut -d . -f 3 <<< "$version")" = "$series" ]; then
  echo "$profile" > chrome/build/android-arm64.orderfile.txt
fi

# The download tools in the version that belongs to this Chromium, and no self-update.
tools=$(sed -n "s|.*/chromium/tools/depot_tools.git' + '@' + '\([0-9a-f]\{40\}\)'.*|\1|p" DEPS)
[ -n "$tools" ] || { echo "No depot_tools version found in DEPS." >&2; exit 1; }
cd ..
[ -d depot_tools/.git ] || git init -q depot_tools
git -C depot_tools fetch -q --depth 1 https://chromium.googlesource.com/chromium/tools/depot_tools.git "$tools"
git -C depot_tools checkout -q --force FETCH_HEAD
export DEPOT_TOOLS_UPDATE=0
export PATH="$work/depot_tools:$PATH"
"$work/depot_tools/ensure_bootstrap"

gclient sync --no-history --shallow -D

# More test data. gclient cannot leave out this kind of package.
rm -rf src/android_webview/tools/cts_archive/cipd src/third_party/robolectric/cipd \
  src/third_party/android_sdk/public/emulator

cd src
# Building for Android also compiles a few tools for this machine.
for arch in amd64 i386; do
  build/linux/sysroot_scripts/install-sysroot.py --arch="$arch"
done

# Our own code, which some of the patches connect to the browser.
rm -rf drystone
mkdir -p drystone/updater drystone/safe_browsing drystone/dark
cp -r "$repo"/updater/{BUILD.gn,java,res} drystone/updater
cp -r "$repo"/safe_browsing/{BUILD.gn,java,res} drystone/safe_browsing
cp -r "$repo"/dark/{BUILD.gn,edge,java,res} drystone/dark

for patch in "$repo"/patches/*.patch; do
  echo "Applying $(basename "$patch")"
  git apply --index "$patch"
done
# FFmpeg is a repository of its own.
for patch in "$repo"/patches/ffmpeg/*.patch; do
  echo "Applying ffmpeg/$(basename "$patch")"
  git -C third_party/ffmpeg apply --index "$patch"
done
"$repo/icons/apply.sh" "$PWD"
