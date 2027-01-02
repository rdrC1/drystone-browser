#!/usr/bin/env python3
"""Downloads the Chromium version of the PC builds, applies our changes and writes the settings.

    desktop/scripts/prepare.py <work folder> [--dev] [--ccache]

Runs on Linux and on Windows, and builds for the system it runs on. --dev adds args/dev.gn.
Then: autoninja -C <work folder>/src/out/release chrome
"""

import argparse
import os
import pathlib
import shutil
import subprocess
import sys

DESKTOP = pathlib.Path(__file__).resolve().parent.parent
REPO = DESKTOP.parent
CHROMIUM = "https://chromium.googlesource.com/chromium/src.git"
DEPOT_TOOLS = "https://chromium.googlesource.com/chromium/tools/depot_tools.git"
SYSTEM = "windows" if os.name == "nt" else "linux"

# Test data and benchmarks, which the browser does not need.
LEFT_OUT = [
    "src/third_party/angle/third_party/VK-GL-CTS/src",
    "src/third_party/crossbench-web-tests",
    "src/third_party/jetstream/main",
    "src/third_party/jetstream/v2.2",
    "src/third_party/jetstream/v3.0",
    "src/third_party/speedometer/main",
    "src/third_party/speedometer/v2.0",
    "src/third_party/speedometer/v2.1",
    "src/third_party/speedometer/v3.0",
    "src/third_party/speedometer/v3.1",
    "src/third_party/webpagereplay",
]


def run(*command, cwd=None):
    # shutil.which also finds gclient.bat and the like on Windows.
    if str(command[0]) == "git":
        # Patches have to stay as they are, and Chromium's paths are long for Windows.
        command = ("git", "-c", "core.autocrlf=false", "-c", "core.longpaths=true", *command[1:])
    program = shutil.which(str(command[0])) or str(command[0])
    subprocess.run([program, *map(str, command[1:])], cwd=cwd, check=True)


def download(work, version):
    gclient = {
        "name": "src",
        "url": CHROMIUM,
        "managed": False,
        "custom_vars": {"checkout_pgo_profiles": True},
        "custom_deps": {name: None for name in LEFT_OUT},
    }
    target = {"linux": "linux", "windows": "win"}[SYSTEM]
    (work / ".gclient").write_text(f"solutions = [{gclient!r}]\ntarget_os = [{target!r}]\n")

    source = work / "src"
    if not (source / ".git").is_dir():
        run("git", "init", "-q", source)
    run("git", "sparse-checkout", "set", "--no-cone", "/*", "!/third_party/blink/web_tests/*/",
        cwd=source)
    run("git", "fetch", "--depth", "1", CHROMIUM, f"refs/tags/{version}", cwd=source)
    run("git", "checkout", "-q", "--force", "FETCH_HEAD", cwd=source)

    # The download tools in the version that belongs to this Chromium, and no self-update.
    marker = "/chromium/tools/depot_tools.git' + '@' + '"
    deps = (source / "DEPS").read_text(encoding="utf-8")
    if marker not in deps:
        sys.exit("No depot_tools version found in DEPS.")
    revision = deps.split(marker, 1)[1][:40]
    tools = work / "depot_tools"
    if not (tools / ".git").is_dir():
        run("git", "init", "-q", tools)
    run("git", "fetch", "-q", "--depth", "1", DEPOT_TOOLS, revision, cwd=tools)
    run("git", "checkout", "-q", "--force", "FETCH_HEAD", cwd=tools)
    use_tools(work)
    run(tools / ("bootstrap/win_tools.bat" if SYSTEM == "windows" else "ensure_bootstrap"))
    keep_speed_profile(source, version)
    run("gclient", "sync", "--no-history", "--shallow", "-D", cwd=work)


def use_tools(work):
    os.environ["DEPOT_TOOLS_UPDATE"] = "0"
    # Use the compiler that is installed on Windows, not Google's internal package.
    os.environ["DEPOT_TOOLS_WIN_TOOLCHAIN"] = "0"
    os.environ["PATH"] = f"{work / 'depot_tools'}{os.pathsep}{os.environ['PATH']}"


def patches():
    """The patches of this system, in the order of patches/series."""
    for line in (DESKTOP / "patches/series").read_text().splitlines():
        words = line.split("#")[0].split()
        if not words or (len(words) > 1 and words[1] != SYSTEM):
            continue
        yield from sorted(REPO.glob(words[0]))


def copy_icons(source):
    """Our icons over Chromium's. Fails if a file is gone, so the old logo cannot come back."""
    # As icons/apply.sh does: one picture moved in Chromium 160.
    moved = "chrome/browser/ui/android/theme/java/res/drawable/chrome_logo_24dp.xml"
    major = (source / "chrome/VERSION").read_text().split()[0].partition("=")[2]
    overlays = [REPO / "icons/overlay", DESKTOP / "icons/overlay"]
    if int(major) < 160:
        overlays.append(REPO / "icons/overlay-159")
    for overlay in overlays:
        for icon in sorted(path for path in overlay.rglob("*") if path.is_file()):
            name = icon.relative_to(overlay).as_posix()
            if int(major) < 160 and overlay.name == "overlay" and name == moved:
                continue
            if not (source / name).is_file():
                sys.exit(f"Icon target is missing in Chromium: {name}")
            shutil.copyfile(icon, source / name)


def apply_changes(source):
    # Our own code. Some of the phone app's patches name it in build files.
    ours = source / "drystone"
    shutil.rmtree(ours, ignore_errors=True)
    for name, parts in (("updater", ["java", "res"]), ("safe_browsing", ["java", "res"]),
                        ("dark", ["edge", "java", "res"])):
        for part in parts:
            shutil.copytree(REPO / name / part, ours / name / part)
        shutil.copy(REPO / name / "BUILD.gn", ours / name)
    if (DESKTOP / "features").is_dir():
        shutil.copytree(DESKTOP / "features", ours / "desktop")

    for patch in patches():
        print(f"Applying {patch.relative_to(REPO)}", flush=True)
        run("git", "apply", "--index", patch, cwd=source)
    ffmpeg = [*sorted((REPO / "patches/ffmpeg").glob("*.patch")),
              *sorted((DESKTOP / "patches/ffmpeg").glob("*.patch"))]
    for patch in ffmpeg:
        print(f"Applying {patch.relative_to(REPO)}", flush=True)
        run("git", "apply", "--index", patch, cwd=source / "third_party/ffmpeg")


def set_version(source):
    """Our own releases of one Chromium version: PATCH becomes PATCH x 100 + desktop/revision.

    Websites still get Chromium's number (patches/common/0101). Windows allows 65535 at most.
    """
    file = source / "chrome/VERSION"
    values = dict(line.split("=") for line in file.read_text().split())
    patch, revision = int(values["PATCH"]), int((DESKTOP / "revision").read_text())
    if patch > 655 or not 0 <= revision <= 99 or patch * 100 + revision > 65535:
        sys.exit(f"No version number for PATCH {patch}, revision {revision}.")
    values["PATCH"] = patch * 100 + revision
    file.write_text("".join(f"{key}={value}\n" for key, value in values.items()), newline="\n")


def keep_speed_profile(source, version):
    """Fixes for one series of versions keep one of Google's speed profiles, so that they don't
    recompile everything. desktop/speed-profile.txt: system, series, profile name."""
    file = DESKTOP / "speed-profile.txt"
    name = {"linux": "linux", "windows": "win64"}[SYSTEM]
    for line in file.read_text().splitlines() if file.is_file() else []:
        system, series, profile = line.split()
        if system == SYSTEM and version.split(".")[2] == series:
            (source / f"chrome/build/{name}.pgo.txt").write_text(profile + "\n", newline="\n")


def write_settings(source, dev, ccache):
    names = ["common", SYSTEM] + (["dev"] if dev else [])
    settings = {}
    for name in names:
        for line in (DESKTOP / f"args/{name}.gn").read_text().splitlines():
            key, equals, value = line.partition("=")
            if equals and not line.startswith("#"):
                settings[key.strip()] = value.strip()
    if ccache:
        settings["cc_wrapper"] = '"ccache"'
    out = source / "out/release"  # scripts/reuse.py expects this folder
    out.mkdir(parents=True, exist_ok=True)
    (out / "args.gn").write_text("".join(f"{k} = {v}\n" for k, v in settings.items()))
    run("gn", "gen", "out/release", "--fail-on-unused-args", cwd=source)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("work", type=pathlib.Path)
    parser.add_argument("--dev", action="store_true", help="add args/dev.gn")
    parser.add_argument("--ccache", action="store_true",
                        help="compile through ccache (Linux: . scripts/environment.sh first)")
    options = parser.parse_args()
    work = options.work.resolve()
    work.mkdir(parents=True, exist_ok=True)

    version = (DESKTOP / "chromium-version.txt").read_text().strip()
    source = work / "src"
    download(work, version)
    if SYSTEM == "linux":
        run(sys.executable, "build/linux/sysroot_scripts/install-sysroot.py", "--arch=amd64",
            cwd=source)
    apply_changes(source)
    copy_icons(source)
    set_version(source)
    write_settings(source, options.dev, options.ccache)
    # Fixed file dates, so that compiled files can be reused elsewhere: scripts/reuse.py.
    if SYSTEM == "linux":
        run(sys.executable, REPO / "scripts/reuse.py", "date", work)


if __name__ == "__main__":
    main()
