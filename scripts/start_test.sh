#!/bin/sh
# Check that a signed arm64 APK really starts: it stays alive and shows the new tab page.
#
# Usage: scripts/start_test.sh <apk> [older apk]
#   With an older APK, that one is installed first and <apk> is installed over it.
# Needs: a booted emulator that allows "adb root" (google_apis image, not google_play),
#   adb, python3, and aapt2 (or set PACKAGE=). Exit code 0 = started, 1 = failed.
# Settings: PACKAGE, START_TIMEOUT (seconds, default 1500), SETTLE (seconds, default 60).
# Writes a screenshot to <apk>.start.png.
#
# About the emulator: an x86-64 emulator runs this APK through Google's arm64 translator,
# with hardware acceleration (/dev/kvm) too. The translator crashes on Chromium's
# replacement of one JNI function (FindClass), so on x86 this script blanks that one
# instruction in the INSTALLED copy. The APK you pass in is never changed. Tried only on
# Android 12 (API 31) without acceleration; newer images were not tried. NO_PATCH=1 skips
# the patch, to find out whether a newer translator still needs it.
set -eu

fail() { echo "start_test: FAIL: $*" >&2; exit 1; }
[ $# -ge 1 ] && [ -f "$1" ] || fail "usage: $0 <apk> [older apk]"
apk=$1
old=${2:-}
[ -z "$old" ] || [ -f "$old" ] || fail "no such file: $old"

ADB=${ADB:-adb}
# adb joins its arguments into one remote command line, so pass one quoted string.
dev() { $ADB shell "$1" </dev/null | tr -d '\r'; }

pkg=${PACKAGE:-}
if [ -z "$pkg" ]; then
  aapt2=$(command -v aapt2 || ls "${ANDROID_SDK_ROOT:-${ANDROID_HOME:-/nonexistent}}"/build-tools/*/aapt2 2>/dev/null | sort -V | tail -n 1)
  [ -n "$aapt2" ] || fail "aapt2 not found; set PACKAGE=<application id>"
  pkg=$("$aapt2" dump packagename "$apk")
fi

$ADB root >/dev/null || fail "adb root refused"
sleep 3
$ADB wait-for-device
[ "$(dev 'id -u')" = 0 ] || fail "adb shell is not root"
[ "$(dev 'getprop sys.boot_completed')" = 1 ] || fail "the emulator has not finished booting"

native=$(dev 'getprop ro.product.cpu.abi')
patch_at=
if [ "$native" != arm64-v8a ] && [ "${NO_PATCH:-0}" != 1 ]; then
  # Find the instruction by its surroundings; its address changes with every version.
  patch_at=$(python3 -I - "$apk" <<'PY'
import struct, sys, zipfile
path = sys.argv[1]
name = 'lib/arm64-v8a/libchrome.so'
with zipfile.ZipFile(path) as z:
    info = z.getinfo(name)
    if info.compress_type != zipfile.ZIP_STORED:
        sys.exit(name + ' is compressed inside the APK, cannot patch in place')
    lib = z.read(name)
size = struct.pack('<I', 0x52800000 | (0x748 << 5) | 2)   # mov w2, #0x748 (size of the JNI table)
store = struct.pack('<I', 0xf9001a88)                     # str x8, [x20, #0x30] (FindClass slot)
hits, i = set(), lib.find(size)
while i >= 0:
    if i % 4 == 0:
        for j in range(i + 4, i + 48, 4):
            if lib[j:j + 4] == store:
                hits.add(j)
    i = lib.find(size, i + 1)
if len(hits) != 1:
    sys.exit('expected the FindClass store exactly once, found %d times; '
             'Chromium changed this code, update start_test.sh' % len(hits))
with open(path, 'rb') as f:
    f.seek(info.header_offset)
    header = f.read(30)
n, e = struct.unpack('<HH', header[26:30])
print(info.header_offset + 30 + n + e + hits.pop())
PY
  ) || fail "could not locate the instruction to patch"
fi

dev "am force-stop $pkg" >/dev/null || true
$ADB uninstall "$pkg" >/dev/null 2>&1 || true
if [ -n "$old" ]; then
  $ADB install -g "$old" >/dev/null || fail "older APK did not install"
fi
$ADB install -r -g "$apk" >/dev/null || fail "APK did not install (over the older one, if given)"

if [ -n "$patch_at" ]; then
  installed=$(dev "pm path $pkg" | sed -n 's/^package://p' | head -n 1)
  [ -n "$installed" ] || fail "installed APK not found"
  dev "printf '\\037\\040\\003\\325' | dd of='$installed' bs=1 seek=$patch_at conv=notrunc 2>/dev/null"
  got=$(dev "dd if='$installed' bs=1 skip=$patch_at count=4 2>/dev/null | od -An -tx1" | tr -d ' \n')
  [ "$got" = 1f2003d5 ] || fail "patching the installed copy did not work"
fi

# Test switches for a slow or software-rendered emulator. Userdebug images read this file.
dev 'setenforce 0' >/dev/null || true
dev "echo 'chrome --in-process-gpu --disable-gpu-watchdog --disable-hang-monitor --js-flags=\"--jitless --no-short-builtin-calls\"' > /data/local/tmp/chrome-command-line; chmod 644 /data/local/tmp/chrome-command-line"
dev 'input keyevent 224; wm dismiss-keyguard; svc power stayon true' >/dev/null || true
dev "am start -n $pkg/com.google.android.apps.chrome.Main" >/dev/null || fail "could not launch"

# $pkg alone is the browser process; helpers have ':' or '_zygote' after it.
browser_pid() { dev "pidof $pkg" || true; }
limit=$(( $(date +%s) + ${START_TIMEOUT:-1500} ))
first=
shown=0
while [ "$(date +%s)" -lt "$limit" ]; do
  now=$(browser_pid)
  if [ -n "$first" ] && [ "$now" != "$first" ]; then break; fi
  first=${first:-$now}
  # search_box_text is the box on the new tab page. It does not depend on the language.
  if dev 'uiautomator dump /data/local/tmp/ui.xml >/dev/null 2>&1; cat /data/local/tmp/ui.xml 2>/dev/null; rm -f /data/local/tmp/ui.xml' |
     grep -q "resource-id=\"$pkg:id/search_box_text\""; then
    shown=1
    break
  fi
  sleep 10
done
[ "$shown" = 1 ] && sleep "${SETTLE:-60}"
$ADB exec-out screencap -p > "$apk.start.png" || true

[ -n "$first" ] || fail "the browser process never appeared (screenshot: $apk.start.png)"
[ "$(browser_pid)" = "$first" ] || fail "the browser process died (screenshot: $apk.start.png)"
[ "$shown" = 1 ] || fail "no new tab page in time (screenshot: $apk.start.png)"
echo "start_test: OK: $pkg started and shows the new tab page (screenshot: $apk.start.png)"
