#!/usr/bin/env python3
"""Packs a built browser into drystone-<version>-linux-x64.tar.xz.

    desktop/linux/package.py <folder of the build> <folder for the archive>

The archive has one top folder with the same name. Only plain files and folders go into it, as the
updater refuses links. Building the updater needs Go 1.26 or newer.
"""

import os
import pathlib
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


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    build, target = map(pathlib.Path, sys.argv[1:])
    version = None
    for line in (REPO / "desktop/chromium-version.txt").read_text().split():
        parts = line.split(".")
        revision = int((REPO / "desktop/revision").read_text())
        version = ".".join(parts[:3] + [str(int(parts[3]) * 100 + revision)])
    name = f"drystone-{version}-linux-x64"
    target.mkdir(parents=True, exist_ok=True)
    archive = target / f"{name}.tar.xz"
    with tarfile.open(archive, "w:xz") as tar, tempfile.TemporaryDirectory() as work:
        updater = pathlib.Path(work, "drystone-updater")
        subprocess.run(["go", "build", "-trimpath", "-buildvcs=false", "-ldflags=-s -w", "-o", updater,
                        "./cmd/drystone-updater"], cwd=REPO / "desktop/updater", check=True,
                       env=os.environ | {"CGO_ENABLED": "0", "GOOS": "linux", "GOARCH": "amd64"})
        tar.add(updater, f"{name}/drystone-updater", filter=entry)
        for file in FILES + FOLDERS:
            # The program is called drystone in the package.
            tar.add(build / file, f"{name}/{'drystone' if file == 'chrome' else file}",
                    filter=entry)
        for file, source in EXTRA.items():
            tar.add(source, f"{name}/{file}", filter=entry)
    print(archive)


if __name__ == "__main__":
    main()
