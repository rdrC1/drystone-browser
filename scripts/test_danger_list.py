#!/usr/bin/env python3
"""Tests the list of dangerous sites without a network: the packer, and the app's reader.

Needs a Java development kit in PATH.
"""

import hashlib
import pathlib
import subprocess
import tempfile
import time
import zlib

import pack_danger_list as packer

SOURCES = pathlib.Path(__file__).resolve().parent.parent / "safe_browsing"
PACKAGE = "io/github/rdrc1/drystone/safebrowsing"


def refuses(what, function, *args):
    try:
        function(*args)
    except ValueError as error:
        print(f"ok: refuses {what} ({error})")
    else:
        raise SystemExit(f"FAILED: accepts {what}")


def main():
    header = "# Last modified: 25 Dec 2026 14:56 UTC\n"
    domains = packer.read_domains(["Bad.example", "", "# note", "xn--bcher-kva.example"])
    assert domains == {"bad.example", "xn--bcher-kva.example"}
    made = packer.read_time(header)
    assert made == 1798210560, made
    refuses("a list without a date", packer.read_time, "bad.example\n")
    refuses("a web page", packer.read_domains, ["<html>", "<body>"])
    refuses("a list that is far too short", packer.read_other, "cert-pl", "bad.example\n")

    names = [f"site-{hashlib.md5(str(i).encode()).hexdigest()[:12]}.example" for i in range(400_000)]
    data = packer.pack(names, made)
    assert packer.read_header(data) == (made, len(names) + 1)
    assert packer.read_hashes(data) == {
        packer.shorten(name) for name in (*names, packer.TEST_DOMAIN)}
    without = packer.pack(names[:3], made, {names[0], "example.com"})
    assert packer.read_hashes(without) == {
        packer.shorten(name) for name in (*names[1:3], packer.TEST_DOMAIN)}
    refuses("a list from the future", packer.check_content, "new",
            packer.pack(names, int(time.time()) + 2 * packer.DAY))
    refuses("a damaged file", packer.read_header, data[:-1] + b"x")

    # Something new stays in the small file for 8 days, also after the large file has it.
    now = made + 100 * packer.DAY
    before = {"fresh.example": now - packer.DAY, "old.example": now - 9 * packer.DAY,
              "gone.example": now - packer.DAY}
    known = {packer.shorten(name) for name in ("known.example", "fresh.example", "old.example")}
    new = packer.add_new({"known.example", "fresh.example", "old.example", "brand-new.example"},
                         known, before, now)
    assert new == {"fresh.example": now - packer.DAY, "brand-new.example": now}, new
    print("ok: what is new")

    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        (folder / "sites.bin").write_bytes(data)
        packed = folder / "sites.bin.z"
        packed.write_bytes(zlib.compress(data))
        assert packer.read_packed(packed) == data
        for what, content in {
                "a packed file that was cut off": zlib.compress(data)[:-10],
                "a packed file with more after it": zlib.compress(data) + b"x",
                "a packed file that gets too long": zlib.compress(bytes(100_000_000)),
                "a file that is not packed": data}.items():
            (folder / "bad.z").write_bytes(content)
            refuses(what, packer.read_packed, folder / "bad.z")
        (folder / "names.txt").write_text("\n".join(names))
        subprocess.run(["javac", "-d", folder, SOURCES / "java" / PACKAGE / "DangerList.java",
                        SOURCES / "test" / PACKAGE / "DangerListTest.java"], check=True)
        subprocess.run(["java", "-cp", folder, PACKAGE.replace("/", ".") + ".DangerListTest",
                        folder / "sites.bin", folder / "names.txt"], check=True)


if __name__ == "__main__":
    main()
