#!/usr/bin/env python3
"""Builds the PC browser on many machines at once, for .github/workflows/desktop-linux.yml.

    desktop/build/build.py <work folder> plan <number of shares> <minutes>
    desktop/build/build.py <work folder> part <share, from 0> <part, from 0 to 3>
    desktop/build/build.py <work folder> help <share>
    desktop/build/build.py <work folder> finish
    desktop/build/build.py <work folder> sample <number of files>
    desktop/build/build.py <work folder> changed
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
import shutil
import signal
import subprocess
import sys
import time

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "scripts"
sys.path.insert(0, str(SCRIPTS))
import list_objects  # noqa: E402

WINDOWS = os.name == "nt"
TARGETS = ["chrome", "mini_installer"] if WINDOWS else ["chrome"]
OBJECT = ".obj" if WINDOWS else ".o"
# Windows limits how long a command can be.
COMMAND = 28000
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
    inputs.write_text(output(shutil.which("siso"), "query", "inputs", "-C", "out/release", *TARGETS, cwd=source))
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
    wanted = set(inputs.read_text().splitlines())
    with subprocess.Popen([shutil.which("siso"), "query", "graph", "-C", "out/release"],
                          cwd=source, stdout=subprocess.PIPE, text=True) as graph:
        def lines():
            for line in graph.stdout:
                if any(name in line for name in changed):
                    step = json.loads(line)
                    if changed.intersection(step.get("inputs", [])):
                        made.add(step["output"])
                yield line
        maker, needs = list_objects.read_graph(lines(), wanted)
    if graph.returncode:
        sys.exit("The graph of the build can't be read.")
    objects = sorted(name for name in wanted if name.endswith(OBJECT))
    counts = list_objects.count_needed(objects, maker, needs)
    objects = [name for name, count in zip(objects, counts) if count <= list_objects.MOST]
    return objects, [name for name in objects if name in made]


def batches(files):
    """The files in groups that fit into one command."""
    group, length = [], 0
    for name in files:
        if WINDOWS and group and length + len(name) + 3 > COMMAND:
            yield group
            group, length = [], 0
        group.append(name)
        length += len(name) + 3
    if group:
        yield group


def ninja(work, files, seconds=None):
    """Compiles files. Returns the status, or None when the time is up."""
    end = None if seconds is None else time.time() + seconds
    # autoninja.bat would cut long commands, so Windows runs what it runs.
    program = ([sys.executable, str(work / "depot_tools/autoninja.py")] if WINDOWS
               else ["autoninja"])
    status = 0
    for group in batches(files):
        options = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS
                   else {"start_new_session": True})
        # -k 0 shows all mistakes at once, not only the first.
        with subprocess.Popen([*program, "-C", "out/release", "-k", "0", *group],
                              cwd=work / "src", **options) as build:
            try:
                status = build.wait(None if end is None else max(end - time.time(), 0)) or status
            except subprocess.TimeoutExpired:
                if WINDOWS:
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(build.pid)], check=False)
                else:
                    os.killpg(build.pid, signal.SIGINT)
                build.wait()
                return None
    return status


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
    status = ninja(work, files, left)
    if status is None:
        return False
    if status:
        sys.exit(status)
    return True


def sample(work, number):
    """Compiles a few ordinary files, to see whether the compiler cache works."""
    names = output(shutil.which("siso"), "query", "inputs", "-C", "out/release", *TARGETS,
                   cwd=work / "src").split()
    files = sorted(n for n in names if n.startswith("obj/base/") and n.endswith(OBJECT))[:number]
    if len(files) < number:
        sys.exit(f"Only {len(files)} files to try.")
    return ninja(work, files)


def changed(work):
    """Compiles only the files that our patches change, after "plan", so that a mistake shows at once."""
    return ninja(work, json.loads((work / "parts.json").read_text())["first"])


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
    if watch:  # Linux only: see scripts/small_build.py.
        status = subprocess.run([*watch, "autoninja", "-C", "out/release", "-k", "0", *TARGETS],
                                cwd=work / "src", check=False).returncode
    else:
        status = ninja(work, TARGETS)
    subprocess.run(["ccache", "--show-stats"], check=True)
    compiled = (work / "src/out/release/obj").rglob(f"*{OBJECT}")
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
    elif command == "changed":
        return changed(work)
    elif command == "sample":
        return sample(work, *numbers)
    elif command == "again":
        return finish(work, sys.executable, str(SCRIPTS / "small_build.py"))
    else:
        sys.exit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
