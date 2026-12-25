#!/usr/bin/env python3
"""Finds the newest stable Chromium for Android and checks that our patches still fit.

Downloads only the files the patches touch, so it takes seconds, not hours.

    scripts/check_release.py                  check the newest stable version
    scripts/check_release.py 160.0.8195.60    check a given version

Exit code: 0 = patches fit, 1 = a patch needs work, 2 = the check could not run.
"""

import base64
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

REPO = pathlib.Path(__file__).resolve().parent.parent
RELEASES = ("https://chromiumdash.appspot.com/fetch_releases"
            "?channel=Stable&platform=Android&num=50")
SOURCE = "https://chromium.googlesource.com/chromium/src/+/refs/tags/{}/{}?format=TEXT"


def fetch(url):
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


def as_numbers(version):
    return tuple(int(part) for part in version.split("."))


def newest_stable():
    return max((r["version"] for r in json.loads(fetch(RELEASES))), key=as_numbers)


def main():
    pinned = (REPO / "chromium-version.txt").read_text().strip()
    version = sys.argv[1] if len(sys.argv) > 1 else newest_stable()
    if not re.fullmatch(r"\d+(\.\d+){3}", version):
        raise ValueError(f"not a Chromium version: {version!r}")
    print(f"We use {pinned}, checking {version}")

    patches = sorted((REPO / "patches").glob("*.patch"))
    touched = {name for patch in patches
               for name in re.findall(r"^--- a/(.+)$", patch.read_text(), re.M)}
    broken = False
    with tempfile.TemporaryDirectory() as folder:
        for name in sorted(touched):
            try:
                content = base64.b64decode(fetch(SOURCE.format(version, name)))
            except urllib.error.HTTPError as error:
                if error.code != 404:
                    raise
                print(f"  gone from Chromium: {name}")
                continue
            target = pathlib.Path(folder, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        for patch in patches:
            result = subprocess.run(["git", "apply", str(patch)], cwd=folder,
                                    capture_output=True, text=True)
            print(f"  {'fits' if result.returncode == 0 else 'BROKEN'}: {patch.name}")
            if result.returncode:
                print(result.stderr)
                broken = True
    return 1 if broken else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        print(f"Could not check: {error}", file=sys.stderr)
        sys.exit(2)
