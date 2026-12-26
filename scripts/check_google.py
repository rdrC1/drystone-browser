#!/usr/bin/env python3
"""Finds what docs/google-addresses.md doesn't explain in a built app.

It looks for Google addresses, and for parts written in Java that open a connection of their
own. The lock against requests to Google doesn't cover the latter, and they can hide their
addresses. A new version of Chromium can bring new ones. Somebody then has to look at what they
are for, and add them to that page.

    scripts/check_google.py <work folder>

Exit code: 0 = all are explained, 1 = the app has no lock against requests to Google, or
Google's logging library can send, 2 = the check could not run, 3 = there are new ones, or it
could not look at the Java code. An urgent update needn't wait for that.
"""

import pathlib
import re
import subprocess
import sys
import tempfile
import zipfile

REPO = pathlib.Path(__file__).parent.parent
PAGE = REPO / "docs/google-addresses.md"

# The domains that the lock knows, and the one that it leaves alone: passkeys by QR code.
DOMAINS = re.findall(r'^\+    "([a-z0-9.-]+)",$',
                     next(REPO.glob("patches/0013-*.patch")).read_text(), re.MULTILINE) + ["ua5v.com"]
WORD = re.compile(rb"[a-z0-9*.-]{4,}", re.IGNORECASE)
GOOGLE = re.compile(
    r"(?:[a-z0-9*][a-z0-9*-]*\.)*"
    r"(?:(?:" + "|".join(map(re.escape, DOMAINS)) + r")|google\.(?:com|net|org)|[a-z0-9-]+\.goog)")
# Many other words in the app end with ".google".
DOT_GOOGLE = re.compile(rb"https?://((?:[a-z0-9-]+\.)+google)(?![a-z0-9.-])")

# What Java code uses to open a connection.
CONNECTION = re.compile(
    r"Ljava/net/URL;\.(?:open|getContent)"
    r"|Ljavax?/net/[a-z/]*[A-Za-z]*Socket[A-Za-z]*;\.(?:<init>|createSocket)"
    r"|Ljava/nio/channels/[\w/]+;\.open"
    r"|Landroid/net/Network;\.(?:openConnection|bindSocket|getSocketFactory)"
    r"|Landroid/net/SSLCertificateSocketFactory;\."
    r"|Landroid/net/http/[\w$]+;\.<init>"
    r"|Landroid/app/DownloadManager;\.enqueue"
    r"|Landroid/media/\w+;\.setDataSource:\((?:Ljava/lang/String|Landroid/content/Context)"
    r"|Lorg/chromium/net/CronetEngine\$Builder;\.<init>"
    r"|Landroid/webkit/WebView;\.<init>")

# Patch 0013 writes this to the log when it stops a request.
LOCK = b"Stopped a request to Google"
# Patch 0013 takes this out of the manifest, where text has two bytes per letter or one.
LOGGING = "datatransport.cct.CctBackendFactory"


def addresses(data):
    words = {word.decode().lower().strip(".") for word in WORD.findall(data)}
    return ({word for word in words if GOOGLE.fullmatch(word)}
            | {word.decode() for word in DOT_GOOGLE.findall(data)})


def connections(work, app):
    """The Java classes that open connections, by their names before the build shortened them."""
    src = pathlib.Path(work, "src")
    dexdump = next(src.glob("third_party/android_sdk/public/build-tools/*/dexdump"))
    short = set()
    current = None
    with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(app) as files:
        code = [files.extract(name, folder) for name in files.namelist() if name.endswith(".dex")]
        with subprocess.Popen([dexdump, "-d", *code], stdout=subprocess.PIPE, text=True,
                              errors="replace") as dump:
            for line in dump.stdout:
                if line.startswith("  Class descriptor"):
                    current = line.split("'")[1][1:-1].replace("/", ".")
                elif "invoke-" in line and CONNECTION.search(line):
                    short.add(current)
        if dump.returncode:
            raise ValueError("dexdump failed")
    names = set()
    with open(f"{app}.mapping", encoding="utf-8") as mapping:
        for line in mapping:
            if line[0] not in " #" and line.rstrip().endswith(":"):
                name, _, new = line.rstrip()[:-1].partition(" -> ")
                if new in short:
                    short.discard(new)
                    names.add(name.rpartition(".")[2].partition("$")[0])
    return names | short


def main():
    found = {}
    locked = False
    path = pathlib.Path(sys.argv[1], "src/out/release/apks/ChromePublic.apk")
    with zipfile.ZipFile(path) as app:
        manifest = app.read("AndroidManifest.xml")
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
    if LOGGING.encode() in manifest or LOGGING.encode("utf-16-le") in manifest:
        print("Google's logging library can send.")
        return 1
    try:
        own = connections(sys.argv[1], path)
        if "Updater" not in own:
            raise ValueError("not even the connection of our updater was found")
    except (OSError, ValueError, StopIteration) as error:
        # The lock is proven at this point, so an urgent update shouldn't wait for this part.
        print(f"Could not look at the Java code: {error!r}", file=sys.stderr)
        print("The check could not look for Java code with connections of its own. Repair it.")
        return 3
    found |= {name: "Java code with a connection of its own" for name in own}

    explained = set(re.findall(r"`([^`\s]+)`", PAGE.read_text()))
    if new := sorted(found.keys() - explained):
        print(f"{len(new)} entries are missing from {PAGE.name}:")
        print("\n".join(f"  {address} ({found[address]})" for address in new))
        return 3
    print(f"All {len(found) - len(own)} Google addresses and {len(own)} connections of Java code "
          "are explained.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        sys.exit(main())
    except (OSError, ValueError, zipfile.BadZipFile, StopIteration) as error:
        print(f"Could not check: {error}", file=sys.stderr)
        sys.exit(2)
