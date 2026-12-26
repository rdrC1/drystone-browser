#!/usr/bin/env python3
"""Finds Google addresses in a built app that docs/google-addresses.md doesn't explain.

A new version of Chromium can bring new ones. Somebody then has to look at what the
address is for, and add it to that page.

    scripts/check_google.py <work folder>

Exit code: 0 = all are explained, 1 = the app has no lock against requests to Google,
2 = the check could not run, 3 = there are new addresses. The lock stops these too, so an
urgent update needn't wait for the explanation.
"""

import pathlib
import re
import sys
import zipfile

PAGE = pathlib.Path(__file__).parent.parent / "docs/google-addresses.md"

WORD = re.compile(rb"[a-z0-9*.-]{5,}", re.IGNORECASE)
GOOGLE = re.compile(
    r"(?:[a-z0-9*][a-z0-9*-]*\.)*"
    r"(?:(?:android|app-measurement|appspot|chrome|chromium|crashlytics|doubleclick|ggpht"
    r"|google|google-analytics|googleadservices|googleapis|googlesyndication"
    r"|googletagmanager|googleusercontent|googlezip|gstatic|gvt\d|recaptcha|withgoogle"
    r"|youtube|ytimg)\.(?:com|net|org)|goo\.gl|[a-z0-9-]+\.goog)")

# Patch 0013 writes this to the log when it stops a request.
LOCK = b"Stopped a request to Google"


def addresses(data):
    words = {word.decode().lower().strip(".") for word in WORD.findall(data)}
    return {word for word in words if GOOGLE.fullmatch(word)}


def main():
    found = {}
    locked = False
    with zipfile.ZipFile(pathlib.Path(sys.argv[1],
                                      "src/out/release/apks/ChromePublic.apk")) as app:
        for name in app.namelist():
            if name.endswith((".so", ".dex")):
                data = app.read(name)
                locked = locked or LOCK in data
                for address in addresses(data):
                    found.setdefault(address, name)

    if "update.googleapis.com" not in found:
        raise ValueError("not even the address for updates was found")
    if not locked:
        print("The app has no lock against requests to Google.")
        return 1
    explained = set(re.findall(r"`([^`\s]+)`", PAGE.read_text()))
    if new := sorted(found.keys() - explained):
        print(f"{len(new)} addresses are missing from {PAGE.name}:")
        print("\n".join(f"  {address} ({found[address]})" for address in new))
        return 3
    print(f"All {len(found)} Google addresses in the app are explained.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        sys.exit(main())
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        print(f"Could not check: {error}", file=sys.stderr)
        sys.exit(2)
