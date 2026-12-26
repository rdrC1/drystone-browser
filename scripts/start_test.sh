#!/bin/sh
# Check that a signed arm64 APK really starts: it stays alive and shows the new tab page.
#
# Usage: scripts/start_test.sh <apk> [older apk]
#   With an older APK, that one is installed first and <apk> is installed over it.
# Needs: a booted emulator that allows "adb root" (google_apis image, not google_play),
#   adb, python3, and aapt2 (or set PACKAGE=). Exit code 0 = started, 1 = failed.
# Settings: PACKAGE, START_TIMEOUT (seconds, default 1500), SETTLE (seconds, default 60),
#   EXTRA_FLAGS (more browser switches, for example --log-net-log=...).
# Writes a screenshot to <apk>.start.png.
# It installs the exact file you pass in and prints its SHA-256. On x86 it then changes a few
# instructions in the emulator's INSTALLED copy only (see below) and prints each one. The hang
# patch touches only those two places; any other hang or crash still fails the test.
#
# About the emulator: an x86-64 emulator runs this APK through Google's arm64 translator,
# with hardware acceleration (/dev/kvm) too. The translator crashes on Chromium's
# replacement of one JNI function (FindClass), so on x86 this script blanks that one
# instruction in the INSTALLED copy. The APK you pass in is never changed. Tried only on
# Android 12 (API 31) without acceleration; newer images were not tried. NO_PATCH=1 skips
# the patch, to find out whether a newer translator still needs it.
# Second fault of the translator (0.2.3): "ucvtf d, x, #64" returns x instead of x / 2^64.
# Chromium's normal-distribution loop then never ends, and some starts hang on the splash
# screen. The script rewrites that loop with an equivalent pair ("#63", no doubling).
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
start = info.header_offset + 30 + n + e
print(start + hits.pop(), '1f2003d5')                      # nop
# "ucvtf d0, xN, #64" whose result is doubled a little later: the loop of std::normal_distribution.
word = lambda j: struct.unpack_from('<I', lib, j)[0]
loops, i = [], lib.find(b'\x43\x9e')
while i >= 0:
    j = i - 2
    if j % 4 == 0 and word(j) & 0xfffffc1f == 0x9e430000:
        for k in range(j + 4, j + 20, 4):
            if word(k) == 0x1e602800:                        # fadd d0, d0, d0
                loops.append((j, k))
                break
    i = lib.find(b'\x43\x9e', i + 1)
if len(loops) != 2:
    sys.exit('expected 2 draws in the normal-distribution loop, found %d; '
             'Chromium changed this code, update start_test.sh' % len(loops))
for j, k in loops:
    print(start + j, struct.pack('<I', word(j) | 0x400).hex())   # same, with #63
    print(start + k, '1f2003d5')                                 # nop
PY
  ) || fail "could not locate the instruction to patch"
fi

echo "start_test: testing $apk, SHA-256 $(python3 -I -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$apk")"

dev "am force-stop $pkg" >/dev/null || true
$ADB uninstall "$pkg" >/dev/null 2>&1 || true
if [ -n "$old" ]; then
  $ADB install -g "$old" >/dev/null || fail "older APK did not install"
fi
$ADB install -r -g "$apk" >/dev/null || fail "APK did not install (over the older one, if given)"

if [ -n "$patch_at" ]; then
  installed=$(dev "pm path $pkg" | sed -n 's/^package://p' | head -n 1)
  [ -n "$installed" ] || fail "installed APK not found"
  echo "start_test: NOTE: changing the installed copy in the emulator only, to work around translator faults:"
  echo "$patch_at" | while read -r at hex; do
    bytes=$(python3 -I -c 'import sys; print("".join("\\%03o" % b for b in bytes.fromhex(sys.argv[1])))' "$hex")
    dev "printf '$bytes' | dd of='$installed' bs=1 seek=$at conv=notrunc 2>/dev/null"
    got=$(dev "dd if='$installed' bs=1 skip=$at count=4 2>/dev/null | od -An -tx1" | tr -d ' \n')
    [ "$got" = "$hex" ] || fail "patching the installed copy did not work"
    echo "start_test: NOTE:   byte $at of base.apk is now $hex"
  done || exit 1
else
  echo "start_test: NOTE: no patch applied, the installed copy is the file as it is"
fi

# Test switches for a slow or software-rendered emulator. Userdebug images read this file.
dev 'setenforce 0' >/dev/null || true
dev "echo 'chrome --in-process-gpu --disable-gpu-watchdog --disable-hang-monitor --js-flags=\"--jitless --no-short-builtin-calls\" ${EXTRA_FLAGS:-}' > /data/local/tmp/chrome-command-line; chmod 644 /data/local/tmp/chrome-command-line"
# The final app id asks once to allow updates, over the new tab page. Allow it beforehand.
dev "appops set $pkg REQUEST_INSTALL_PACKAGES allow" >/dev/null || true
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
if [ "$shown" = 1 ]; then
  # A fast emulator can show the page before the first look at the process, which then found none.
  first=${first:-$(browser_pid)}
  sleep "${SETTLE:-60}"
fi
$ADB exec-out screencap -p > "$apk.start.png" || true

[ -n "$first" ] || fail "the browser process never appeared (screenshot: $apk.start.png)"
[ "$(browser_pid)" = "$first" ] || fail "the browser process died (screenshot: $apk.start.png)"
[ "$shown" = 1 ] || fail "no new tab page in time (screenshot: $apk.start.png)"
echo "start_test: OK: $pkg started and shows the new tab page (screenshot: $apk.start.png)"
