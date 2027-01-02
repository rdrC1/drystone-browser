#!/usr/bin/env python3
"""Packs a built browser into drystone-<version>-linux-x64.tar.xz.

    desktop/linux/package.py <folder of the build> <folder for the archive>

The archive has one top folder with the same name. Only plain files and folders go into it, as the
updater refuses links. The programs are stripped. The symbols of the browser go to a file of
their own beside the archive, for reading crash reports. Needs strip, objcopy, xz
and, for the updater, Go 1.26 or newer.
"""

import contextlib
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[2]
# What the browser needs to run, from the output folder of the build.
FILES = [
    "chrome", "chrome_crashpad_handler", "chrome_100_percent.pak", "chrome_200_percent.pak",
    "resources.pak", "icudtl.dat", "v8_context_snapshot.bin", "libEGL.so", "libGLESv2.so",
    "libvulkan.so.1", "libvk_swiftshader.so", "vk_swiftshader_icd.json", "libqt5_shim.so",
    "libqt6_shim.so",
]
FOLDERS = ["locales", "resources", "MEIPreload", "IwaKeyDistribution"]
EXTRA = {
    "install.sh": REPO / "desktop/linux/install.sh",
    "icon.png": REPO / "desktop/icons/overlay/chrome/app/theme/chromium/linux/product_logo_256.png",
    "LICENSE": REPO / "LICENSE",
}


def entry(info):
    if not (info.isfile() or info.isdir()):
        sys.exit(f"{info.name} is not a plain file.")
    program = info.isdir() or info.mode & 0o100 or info.name.endswith(".so")
    info.mode = 0o755 if program else 0o644
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


@contextlib.contextmanager
def packed(archive):
    """A tar file that xz compresses on all cores."""
    with open(archive, "wb") as out:
        xz = subprocess.Popen(["xz", "-T0"], stdin=subprocess.PIPE, stdout=out)
        with tarfile.open(fileobj=xz.stdin, mode="w|") as tar:
            yield tar
        xz.stdin.close()
        if xz.wait():
            sys.exit("xz failed.")


def is_program(path):
    with open(path, "rb") as file:
        return file.read(4) == b"\x7fELF"


def stripped(source, work):
    """A copy without symbols, if the file is a program or library."""
    if not is_program(source):
        return source
    copy = work / source.name
    shutil.copy(source, copy)
    subprocess.run(["strip", copy], check=True)
    return copy


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    build, target = map(pathlib.Path, sys.argv[1:])
    programs = [build / file for file in FILES if is_program(build / file)]
    subprocess.run([sys.executable, REPO / "scripts/check_codecs.py", *programs], check=True)
    version = None
    for line in (REPO / "desktop/chromium-version.txt").read_text().split():
        parts = line.split(".")
        revision = int((REPO / "desktop/revision").read_text())
        version = ".".join(parts[:3] + [str(int(parts[3]) * 100 + revision)])
    name = f"drystone-{version}-linux-x64"
    target.mkdir(parents=True, exist_ok=True)
    archive = target / f"{name}.tar.xz"
    symbols = target / f"{name}.symbols"
    subprocess.run(["objcopy", "--only-keep-debug", build / "chrome", symbols], check=True)
    subprocess.run(["xz", "-T0", "-f", symbols], check=True)
    with tempfile.TemporaryDirectory() as work, packed(archive) as tar:
        updater = pathlib.Path(work, "drystone-updater")
        subprocess.run(["go", "build", "-trimpath", "-buildvcs=false", "-ldflags=-s -w", "-o", updater,
                        "./cmd/drystone-updater"], cwd=REPO / "desktop/updater", check=True,
                       env=os.environ | {"CGO_ENABLED": "0", "GOOS": "linux", "GOARCH": "amd64"})
        tar.add(updater, f"{name}/drystone-updater", filter=entry)
        for file in FILES + FOLDERS:
            path = build / file
            if path.is_file():
                path = stripped(path, pathlib.Path(work))
            # The program is called drystone in the package.
            tar.add(path, f"{name}/{'drystone' if file == 'chrome' else file}", filter=entry)
        for file, source in EXTRA.items():
            tar.add(source, f"{name}/{file}", filter=entry)
    print(archive)


if __name__ == "__main__":
    main()
