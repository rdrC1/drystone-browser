#!/usr/bin/env python3
"""Finds the newest stable Chromium for Android and checks that our changes still fit.

Downloads only the files we change, so it takes a minute, not hours.

    scripts/check_release.py                  check the newest stable version
    scripts/check_release.py 160.0.8195.60    check a given version

Exit code: 0 = all fits, 1 = a patch or an icon needs work, 2 = the check could not run.
"""

import base64
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

REPO = pathlib.Path(__file__).resolve().parent.parent
# Which versions Google serves to phones right now, and to what share of them.
RELEASES = ("https://versionhistory.googleapis.com/v1/chrome/platforms/android/channels/stable"
            "/versions/all/releases?filter=endtime=none")
# Google gives the next major version to 0.25% of phones a week or two early. Fixes for the version
# that everybody else has can still be missing there, and phones never go back to an older one.
MIN_SHARE = 0.05
# The first 160 that has all fixes of 159.0.8154.112. Earlier ones are never released.
FIRST_160 = (160, 0, 8195, 78)
CHROMIUM = "https://chromium.googlesource.com/chromium/src/+/refs/tags/{}/"
MOVED = pathlib.Path(
    "chrome/browser/ui/android/theme/java/res/drawable/chrome_logo_24dp.xml")
FFMPEG = "https://chromium.googlesource.com/chromium/third_party/ffmpeg/+/{}/"


def fetch(url):
    """Tries again when the server is busy."""
    for wait in (5, 20, 60):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code != 429 and error.code < 500:
                raise
            time.sleep(wait)
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


def as_numbers(version):
    return tuple(int(part) for part in version.split("."))


def newest_stable():
    try:
        # The filter already leaves out versions that were taken back. Better check it.
        versions = [r["version"] for r in json.loads(fetch(RELEASES))["releases"]
                    if "endTime" not in r["serving"] and r.get("fraction", 0) >= MIN_SHARE
                    and not (160,) <= as_numbers(r["version"]) < FIRST_160]
    except (KeyError, TypeError) as error:
        raise ValueError(f"unknown answer from Google's version history: {error!r}") from error
    if not versions:
        raise ValueError("no stable version is on enough phones")
    return max(versions, key=as_numbers)


def main():
    pinned = (REPO / "chromium-version.txt").read_text().strip()
    version = sys.argv[1] if len(sys.argv) > 1 else newest_stable()
    if not re.fullmatch(r"\d+(\.\d+){3}", version):
        raise ValueError(f"not a Chromium version: {version!r}")
    print(f"We use {pinned}, checking {version}")

    chromium = CHROMIUM.format(version)
    revision = re.search(r"'ffmpeg_revision': '([0-9a-f]{40})'",
                         (download(chromium, "DEPS") or b"").decode())
    if not revision:
        raise ValueError("no FFmpeg revision in DEPS")
    results = [check_patches(chromium, REPO / "patches"),
               check_patches(FFMPEG.format(revision[1]), REPO / "patches/ffmpeg"),
               check_icons(chromium, version)]
    return 0 if all(results) else 1


def download(source, name):
    """Returns the content of a file, or None if it does not exist."""
    try:
        return base64.b64decode(fetch(f"{source}{name}?format=TEXT"))
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        return None


def check_icons(source, version):
    overlay = REPO / "icons/overlay"
    # One picture moved in Chromium 160. icons/apply.sh makes the same choice.
    before = REPO / "icons/overlay-159"
    names = {path.relative_to(overlay) for path in overlay.rglob("*") if path.is_file()}
    if int(version.split(".")[0]) < 160:
        names.remove(MOVED)
        names |= {path.relative_to(before) for path in before.rglob("*") if path.is_file()}
    gone = [name for name in sorted(names) if download(source, name) is None]
    print(f"  {'fits' if not gone else 'BROKEN'}: {len(names)} icons")
    for name in gone:
        print(f"  gone from Chromium: {name}")
    return not gone


def check_patches(source, folder):
    patches = sorted(folder.glob("*.patch"))
    touched = {name for patch in patches
               for name in re.findall(r"^--- a/(.+)$", patch.read_text(), re.M)}
    fits = True
    with tempfile.TemporaryDirectory() as copy:
        for name in sorted(touched):
            content = download(source, name)
            if content is None:
                print(f"  gone from Chromium: {name}")
                continue
            target = pathlib.Path(copy, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        for patch in patches:
            result = subprocess.run(["git", "apply", str(patch)], cwd=copy,
                                    capture_output=True, text=True)
            print(f"  {'fits' if result.returncode == 0 else 'BROKEN'}: {patch.name}")
            if result.returncode:
                print(result.stderr)
                fits = False
    return fits


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        print(f"Could not check: {error}", file=sys.stderr)
        sys.exit(2)
