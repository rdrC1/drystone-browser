#!/usr/bin/env python3
"""Builds the PC browser on many machines at once, for .github/workflows/desktop-linux.yml.

    desktop/build/build.py <work folder> plan <number of shares> <minutes>
    desktop/build/build.py <work folder> part <share, from 0> <part, from 0 to 3>
    desktop/build/build.py <work folder> help <share>
    desktop/build/build.py <work folder> finish
    desktop/build/build.py <work folder> again

Run desktop/scripts/prepare.py --ccache before. Each machine compiles its share into the compiler
cache, and "finish" builds the browser from all of them. The files that our patches change come
first, so that a mistake shows within minutes. "again" builds the browser on one machine from the last
build's output folder, and ends with 75 if too much changed for one. "help" compiles parts of slower machines. All of them
stop when the phone app needs GitHub's machines, because there are only twenty.
"""

import json
import os
import pathlib
import re
import subprocess
import sys
import time

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "scripts"
TARGETS = ["chrome"]
PARTS = 4
# Anyone can download the shares, so they must not contain codecs with patents.
CODECS = re.compile(r"/third_party/openh264/|"
                    r"/ffmpeg_internal/(autorename_libavcodec_\w*)?(h264[^5]|aacdec|aacps|aacsbr)")
# The workflows that build the phone app, and how many machines make it a real build.
PHONE = {"release.yml", "fast-build.yml"}
MANY = 8


def output(*command, **options):
    return subprocess.run(command, check=True, capture_output=True, text=True, **options).stdout


def changed_files(source):
    """The C++ files that differ from Chromium."""
    names = set()
    for folder in ("", "third_party/ffmpeg/"):
        diff = output("git", "diff", "--name-only", "HEAD", cwd=source / folder)
        names |= {folder + name for name in diff.split()}
    return {name for name in names if name.endswith((".cc", ".c", ".cpp", ".mm"))}


def deal(objects, first, shares):
    """Which files each part of each share gets. Neighbours in the sorted list cost about the
    same, so dealing them out in turn makes all parts equally big."""
    parts = [[[] for _ in range(PARTS)] for _ in range(shares)]
    for place, name in enumerate(objects):
        parts[place % shares][place // shares % PARTS].append(name)
    for place, name in enumerate(first):
        parts[place % shares][0].append(name)
    return parts


def plan(work, shares, minutes):
    source, out = work / "src", work / "src/out/release"
    (work / "deadline").write_text(str(time.time() + minutes * 60))
    (work / "ccache").mkdir(exist_ok=True)
    inputs = out / "inputs.txt"
    inputs.write_text(output("siso", "query", "inputs", "-C", "out/release", *TARGETS, cwd=source))
    changed = {f"../../{name}" for name in changed_files(source)}
    objects, first = read_graph(source, inputs, changed)
    forbidden = [name for name in objects if CODECS.search(name)]
    if forbidden:
        sys.exit("These settings compile H.264 or AAC codecs:\n" + "\n".join(forbidden))

    rest = [name for name in objects if name not in set(first)]
    (work / "parts.json").write_text(json.dumps(
        {"first": first, "parts": deal(rest, first, shares)}))
    print(f"{len(objects)} files in {shares} shares, {len(first)} of them from files we change")


def read_graph(source, inputs, changed):
    """All object files that can be shared out, and those that are made from a changed file."""
    made = set()
    with (subprocess.Popen(["siso", "query", "graph", "-C", "out/release"], cwd=source,
                           stdout=subprocess.PIPE, text=True) as graph,
          subprocess.Popen([sys.executable, SCRIPTS / "list_objects.py", inputs], text=True,
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL) as sorter):
        for line in graph.stdout:
            sorter.stdin.write(line)
            if any(name in line for name in changed):
                step = json.loads(line)
                if changed.intersection(step.get("inputs", [])):
                    made.add(step["output"])
        sorter.stdin.close()
        objects = sorter.stdout.read().split()
    if graph.returncode or sorter.returncode:
        sys.exit("The graph of the build can't be read.")
    return objects, [name for name in objects if name in made]


def phone_app_waits():
    """Whether the phone app is being built on many machines, or waits for them."""
    if "GITHUB_REPOSITORY" not in os.environ:
        return False
    runs = f"repos/{os.environ['GITHUB_REPOSITORY']}/actions"
    try:
        for workflow in PHONE:
            for status in ("in_progress", "queued"):
                answer = output("gh", "api", f"{runs}/workflows/{workflow}/runs?status={status}",
                                timeout=60)
                for run in json.loads(answer)["workflow_runs"]:
                    jobs = json.loads(output("gh", "api", f"{runs}/runs/{run['id']}/jobs",
                                             timeout=60))["jobs"]
                    if sum(job["status"] != "completed" for job in jobs) >= MANY:
                        return True
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"GitHub does not say whether the phone app waits: {error!r}", file=sys.stderr)
    return False


def compile_part(work, share, part):
    """Returns False once there is no time left."""
    left = float((work / "deadline").read_text()) - time.time()
    if left < 60:
        print("The time is up.")
        return False
    if phone_app_waits():
        (work / "gave-way").touch()
        sys.exit("The phone app needs the machines. Start this build again later.")
    parts = json.loads((work / "parts.json").read_text())["parts"]
    files = parts[share][part]
    print(f"Share {share}, part {part}: {len(files)} files, {left / 60:.0f} minutes left",
          flush=True)
    # Shows all mistakes at once, not only the first.
    with subprocess.Popen(["autoninja", "-C", "out/release", "-k", "0", *files],
                          cwd=work / "src", start_new_session=True) as build:
        try:
            status = build.wait(left)
        except subprocess.TimeoutExpired:
            os.killpg(build.pid, 2)
            build.wait()
            return False
    if status:
        sys.exit(status)
    return True


def help_others(work, own):
    shares = len(json.loads((work / "parts.json").read_text())["parts"])
    helped = []
    while True:
        choice = output(sys.executable, str(SCRIPTS / "next_part.py"), str(own), str(shares),
                        *helped).split()
        if not choice or not compile_part(work, *map(int, choice)):
            break
        helped.append(".".join(choice))
    subprocess.run(["ccache", "--show-stats"], check=True)


def finish(work, *watch):
    if phone_app_waits():
        sys.exit("The phone app needs the machines. Start this build again later.")
    subprocess.run(["ccache", "--zero-stats"], check=True)
    status = subprocess.run([*watch, "autoninja", "-C", "out/release", "-k", "0", *TARGETS],
                            cwd=work / "src", check=False).returncode
    subprocess.run(["ccache", "--show-stats"], check=True)
    compiled = (work / "src/out/release/obj").rglob("*.o")
    forbidden = [str(name) for name in compiled if CODECS.search(str(name))]
    if forbidden:
        sys.exit("H.264 or AAC codecs were compiled:\n" + "\n".join(forbidden))
    return status


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    work, command = pathlib.Path(sys.argv[1]).resolve(), sys.argv[2]
    numbers = [int(word) for word in sys.argv[3:]]
    if command == "plan":
        plan(work, *numbers)
    elif command == "part":
        compile_part(work, *numbers)
    elif command == "help":
        help_others(work, *numbers)
    elif command == "finish":
        return finish(work)
    elif command == "again":
        return finish(work, sys.executable, str(SCRIPTS / "small_build.py"))
    else:
        sys.exit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
