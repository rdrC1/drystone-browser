#!/usr/bin/env python3
"""Downloads the Chromium version of the PC builds, applies our changes and writes the settings.

    desktop/scripts/prepare.py <work folder> [--dev]

Runs on Linux and on Windows, and builds for the system it runs on. --dev adds args/dev.gn.
Then: autoninja -C <work folder>/src/out/drystone chrome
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
    (work / ".gclient").write_text(f"solutions = [{gclient!r}]\n")

    source = work / "src"
    if not (source / ".git").is_dir():
        run("git", "init", "-q", source)
    run("git", "config", "core.autocrlf", "false", cwd=source)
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
    run("gclient", "sync", "--no-history", "--shallow", "-D", cwd=work)


def use_tools(work):
    os.environ["DEPOT_TOOLS_UPDATE"] = "0"
    os.environ["PATH"] = f"{work / 'depot_tools'}{os.pathsep}{os.environ['PATH']}"


def patches():
    """The patches of this system, in the order of patches/series."""
    for line in (DESKTOP / "patches/series").read_text().splitlines():
        words = line.split("#")[0].split()
        if not words or (len(words) > 1 and words[1] != SYSTEM):
            continue
        yield from sorted(REPO.glob(words[0]))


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
    for patch in sorted((REPO / "patches/ffmpeg").glob("*.patch")):
        print(f"Applying {patch.relative_to(REPO)}", flush=True)
        run("git", "apply", "--index", patch, cwd=source / "third_party/ffmpeg")


def write_settings(source, dev):
    names = ["common", SYSTEM] + (["dev"] if dev else [])
    settings = {}
    for name in names:
        for line in (DESKTOP / f"args/{name}.gn").read_text().splitlines():
            key, equals, value = line.partition("=")
            if equals and not line.startswith("#"):
                settings[key.strip()] = value.strip()
    out = source / "out/drystone"
    out.mkdir(parents=True, exist_ok=True)
    (out / "args.gn").write_text("".join(f"{k} = {v}\n" for k, v in settings.items()))
    run("gn", "gen", "out/drystone", "--fail-on-unused-args", cwd=source)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("work", type=pathlib.Path)
    parser.add_argument("--dev", action="store_true", help="add args/dev.gn")
    options = parser.parse_args()
    work = options.work.resolve()
    work.mkdir(parents=True, exist_ok=True)

    download(work, (DESKTOP / "chromium-version.txt").read_text().strip())
    source = work / "src"
    if SYSTEM == "linux":
        run(sys.executable, "build/linux/sysroot_scripts/install-sysroot.py", "--arch=amd64",
            cwd=source)
    apply_changes(source)
    write_settings(source, options.dev)


if __name__ == "__main__":
    main()
