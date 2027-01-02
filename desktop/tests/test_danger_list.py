#!/usr/bin/env python3
"""Builds the PC checker of the list of dangerous sites and tries it on a packed list.

    desktop/tests/test_danger_list.py [sites.bin.z]

Without a file it makes a list of its own. With a published one, it checks that the test site
is found. Needs g++, and the headers of zlib and OpenSSL.
"""

import importlib.util
import pathlib
import subprocess
import sys
import tempfile
import time
import zlib

DESKTOP = pathlib.Path(__file__).resolve().parent.parent
SOURCES = DESKTOP / "features/safe_browsing"


def main():
    spec = importlib.util.spec_from_file_location(
        "packer", DESKTOP.parent / "scripts/pack_danger_list.py")
    packer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(packer)

    if len(sys.argv) > 1:
        data = packer.read_packed(pathlib.Path(sys.argv[1]))
        names = [packer.TEST_DOMAIN]
    else:
        names = [f"bad-{i}.example{i % 7}.org" for i in range(20_000)]
        data = packer.pack(set(names), int(time.time()))

    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        (folder / "sites.bin").write_bytes(data)
        (folder / "names.txt").write_text("\n".join(names))
        # With the checks for reading outside the file and for undefined behaviour.
        subprocess.run(["g++", "-std=c++20", "-O1", "-g", "-Wall", "-Werror",
                        "-fsanitize=address,undefined", "-fno-sanitize-recover",
                        "-Wno-deprecated-declarations", f"-I{SOURCES}",
                        SOURCES / "danger_list.cc", DESKTOP / "tests/danger_list_test.cc",
                        "-lcrypto", "-lz", "-o", folder / "test"], check=True)
        subprocess.run([folder / "test", folder / "sites.bin", folder / "names.txt"], check=True)


if __name__ == "__main__":
    main()
