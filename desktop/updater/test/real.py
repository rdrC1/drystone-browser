#!/usr/bin/env python3
"""Updates a real Drystone package for Linux, with keys that are thrown away.

    desktop/updater/test/real.py <package.tar.xz> <work folder> [<folder of a newer Chrome>]

Run it as an ordinary user, in a desktop or under xvfb-run. Newer and older versions are the same
browser with another number written into the program. The version that crashes can be a newer
Chrome, which changes the databases.
"""

import functools
import hashlib
import http.server
import json
import os
import pathlib
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent.parent
PACKAGE, WORK = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2]).resolve()
BASE = re.search(r"-(\d+\.\d+\.\d+)\.(\d+)-", PACKAGE.name)
NUMBER = int(BASE[2])
SERVER = WORK / "server"
ROOT = WORK / "data/drystone"
PROFILE = WORK / "config/drystone"
ENV = os.environ | {"XDG_DATA_HOME": str(WORK / "data"), "XDG_CONFIG_HOME": str(WORK / "config"),
                    "HOME": str(WORK / "home")}
NEWER = pathlib.Path(sys.argv[3]).resolve() if len(sys.argv) > 3 else None
results = []


def version(step):
    return f"{BASE[1]}.{NUMBER + step}"


def run(*command, **options):
    return subprocess.run([str(c) for c in command], env=ENV, text=True, capture_output=True, **options)


def must(*command, **options):
    result = run(*command, **options)
    if result.returncode:
        sys.exit(f"{command}: {result.stderr[-2000:]}")
    return result.stdout


def check(name, good, detail=""):
    results.append(bool(good))
    print(f"{'ok  ' if good else 'FAIL'} {name}{'' if good else ': ' + str(detail)}", flush=True)


class Handler(http.server.SimpleHTTPRequestHandler):
    """Knows ranges, and can be slow or break off."""
    limit = None
    slow = False
    requests = []

    def log_message(self, *_):
        pass

    def do_GET(self):
        path = pathlib.Path(self.translate_path(self.path))
        if not path.is_file():
            return self.send_error(404)
        start = int((re.match(r"bytes=(\d+)-", self.headers.get("Range", "")) or [0, 0])[1])
        Handler.requests.append((self.path, start, dict(self.headers)))
        size = path.stat().st_size
        self.send_response(206 if start else 200)
        if start:
            self.send_header("Content-Range", f"bytes {start}-{size - 1}/{size}")
        self.send_header("Content-Length", size - start)
        self.end_headers()
        left = size - start
        if "downloads" in self.path and Handler.limit:
            left = min(left, Handler.limit)
        try:
            with path.open("rb") as file:
                file.seek(start)
                while left > 0 and (data := file.read(min(1 << 20, left))):
                    self.wfile.write(data)
                    left -= len(data)
                    if Handler.slow and "downloads" in self.path:
                        time.sleep(0.05)
        except ConnectionError:
            pass
        self.close_connection = True


# ---- Making releases

def make(step, edit=None, name=None):
    """Packs the browser as version(step). Packages of an earlier run are used again."""
    target = SERVER / f"downloads/v{name or step}/drystone-{version(step)}-linux-x64.tar.xz"
    if target.exists():
        return target
    folder = WORK / f"make/{name or step}/drystone-{version(step)}-linux-x64"
    shutil.rmtree(folder.parent, ignore_errors=True)
    shutil.copytree(WORK / "plain", folder)
    program = folder / "drystone"
    data = program.read_bytes()
    old, new = version(0).encode(), version(step).encode()
    assert len(old) == len(new) and old in data
    program.write_bytes(data.replace(old, new))
    must("strip", program)  # Only to pack faster.
    shutil.copy(WORK / "bin/drystone-updater", folder / "drystone-updater")
    if edit:
        edit(folder)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    must("tar", "-C", folder.parent, "-I", "xz -0 -T0", "-cf", part, folder.name)
    part.rename(target)
    shutil.rmtree(folder.parent)
    return target


def sign(step, file, key=None, tag=None, platform="linux-x64"):
    env = ENV | {"PC_SIGNING_KEY": key or KEY[0], "DRYSTONE_TEST_KEYS": OTHER[1] if key else KEY[1]}
    result = subprocess.run([WORK / "bin/drystone-sign", "sign", platform, version(step),
                             tag or file.parent.name, file], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


def announce(text):
    (SERVER / "updates").mkdir(parents=True, exist_ok=True)
    (SERVER / "updates/linux-x64.json").write_text(text)


# ---- Looking at the installation

def updater(*arguments):
    return run(ROOT / "updater/drystone-updater", *arguments)


def current():
    return os.readlink(ROOT / "current").split("/")[-1]


def versions():
    return json.loads((ROOT / "state/versions.json").read_text())


def refused(name, words, kept):
    result = updater("check")
    check(name, result.returncode and re.search(words, result.stderr) and current() == kept,
          (result.returncode, result.stderr, current()))


def processes():
    found = []
    for link in pathlib.Path("/proc").glob("[0-9]*/exe"):
        try:
            if os.readlink(link).startswith(str(ROOT / "versions")):
                found.append(int(link.parent.name))
        except OSError:
            pass
    return found


def launch(*arguments):
    log = open(WORK / "browser.log", "a")
    return subprocess.Popen([ROOT / "drystone", "--no-first-run", "--password-store=basic",
                             "--remote-debugging-port=9333", *arguments], env=ENV, stdout=log, stderr=log)


def pages():
    import urllib.request
    with urllib.request.urlopen("http://127.0.0.1:9333/json", timeout=3) as answer:
        return [p for p in json.load(answer) if p["type"] == "page"]


def browser_version():
    import urllib.request
    with urllib.request.urlopen("http://127.0.0.1:9333/json/version", timeout=3) as answer:
        return json.load(answer)["Browser"].split("/")[-1]


def wait(what, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if value := what():
                return value
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(0.3)
    return None


def stop():
    # Only once: a second signal ends the browser before it has written its databases.
    for pid in processes():
        try:
            if b"--type=" not in pathlib.Path(f"/proc/{pid}/cmdline").read_bytes():
                os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    if not wait(lambda: not processes(), 20):
        sys.exit("The browser does not end.")


def crashing(seconds):
    """A browser that passes the test start, but crashes after a while with the real profile."""
    def edit(folder):
        (folder / "drystone").rename(folder / "drystone-real")
        program = f'"{NEWER}/chrome" --user-data-dir="{PROFILE}"' if NEWER else '"$here/drystone-real"'
        (folder / "drystone").write_text(f"""#!/bin/bash
here=$(dirname "$(readlink -f "$0")")
case " $* " in *" --version "*|*" --headless "*) exec "$here/drystone-real" "$@";; esac
echo start >> "{WORK}/starts"
{program} "$@" &
sleep {seconds}
kill -TERM $!; wait $!
kill -SEGV $$
""")
        (folder / "drystone").chmod(0o755)
    return edit


def main():
    for folder in ("bin", "plain", "home", "data", "config", "make"):
        shutil.rmtree(WORK / folder, ignore_errors=True)
        (WORK / folder).mkdir(parents=True)
    SERVER.mkdir(exist_ok=True)
    for file in ("starts", "browser.log"):
        (WORK / file).unlink(missing_ok=True)
    for name in ("drystone-updater", "drystone-sign"):
        must("go", "build", "-trimpath", "-tags", "drystonetest", "-o", WORK / "bin" / name, f"./cmd/{name}", cwd=HERE)
    # Packages contain the updater, so they only last as long as it stays the same.
    sums = "".join(hashlib.sha256(f.read_bytes()).hexdigest()
                   for f in (WORK / "bin/drystone-updater", pathlib.Path(__file__), PACKAGE)) + str(NEWER)
    if not (SERVER / "made-with").exists() or (SERVER / "made-with").read_text() != sums:
        shutil.rmtree(SERVER)
        SERVER.mkdir()
        (SERVER / "made-with").write_text(sums)
    global KEY, OTHER
    KEY, OTHER = (re.findall(r"\S+=", must(WORK / "bin/drystone-sign", "key")) for _ in range(2))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=SERVER))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    ENV.update(DRYSTONE_TEST_KEYS=KEY[1], DRYSTONE_TEST_SERVER=f"http://127.0.0.1:{server.server_port}",
               DRYSTONE_TEST_PROVEN="15s")

    must("tar", "-C", WORK / "plain", "--strip-components=1", "-xJf", PACKAGE)
    first = ROOT / "versions" / version(1)
    shutil.copytree(WORK / "plain", first)
    data = (first / "drystone").read_bytes()
    (first / "drystone").write_bytes(data.replace(version(0).encode(), version(1).encode()))
    shutil.copy(WORK / "bin/drystone-updater", first)
    os.symlink(f"versions/{version(1)}", ROOT / "current")
    must(first / "drystone-updater", "--register")

    print("Packing test versions", flush=True)
    good, later, bad = make(2), make(3), make(4, crashing(8))
    last = make(5)

    # ---- Bad updates
    now = version(1)
    refused("no server", "can't look for updates", now)
    text = sign(2, good)
    announce(text)
    updated = json.loads(text)
    import base64
    inner = json.loads(base64.b64decode(updated["update"]))
    fake = inner | {"version": version(7)}
    announce(json.dumps(updated | {"update": base64.b64encode(json.dumps(fake).encode()).decode()}))
    refused("changed description", "not signed", now)
    small = WORK / "make/small"
    small.write_text("x")
    announce(sign(2, small, key=OTHER[0]))
    refused("signed with another key", "not signed", now)
    announce(json.dumps(updated | {"signatures": []}))
    refused("no signature", "not signed", now)
    announce(text[:-40])
    refused("cut description", "damaged", now)
    announce(sign(2, small, platform="windows-x64"))
    refused("description for Windows", "not for linux", now)
    announce("x" * (1 << 20))
    refused("endless description", "too long", now)

    announce(text)
    original = good.read_bytes()
    middle = len(original) // 2
    good.write_bytes(original[:middle] + bytes([original[middle] ^ 1]) + original[middle + 1:])
    refused("one bit of the file changed", "not the one that was signed", now)
    good.write_bytes(original + b"x")
    refused("file too long", "not the one that was signed", now)
    good.write_bytes(original[:-1])
    refused("file too short", "not the one that was signed", now)
    good.write_bytes(original)
    wrong = subprocess.run([WORK / "bin/drystone-sign", "sign", "linux-x64", version(7), "v7", good],
                           env=ENV | {"PC_SIGNING_KEY": KEY[0]}, capture_output=True, text=True)
    check("does not sign a package as another version", wrong.returncode and not wrong.stdout
          and "the package contains" in wrong.stderr, wrong)

    # ---- A good update with interruptions
    announce(text)
    Handler.limit = 20 << 20
    refused("connection breaks off", "EOF|not the one", now)
    Handler.limit = None
    Handler.requests.clear()
    Handler.slow = True
    process = subprocess.Popen([ROOT / "updater/drystone-updater", "check"], env=ENV, stderr=subprocess.PIPE)
    time.sleep(1.5)
    process.kill()
    process.wait()
    Handler.slow = False
    starts = [start for path, start, _ in Handler.requests if "downloads" in path]
    check("killed during the download", starts and starts[0] >= 1 << 20 and current() == now, starts)

    browser = launch("about:blank")
    wait(browser_version)
    check("browser starts through the launcher", browser_version() == now, browser_version())
    killed = {}
    for what, seconds in (("unpacking", 40), ("test start", 60)):
        # Kill the updater when the step has just begun.
        process = subprocess.Popen([ROOT / "updater/drystone-updater", "check"], env=ENV, stderr=subprocess.PIPE)
        begun = wait(lambda: (ROOT / "versions/.new/locales").exists() if what == "unpacking"
                     else list((ROOT / "state").glob("test-*")), seconds)
        process.kill()
        process.wait()
        killed[what] = bool(begun)
        check(f"killed during {what}", begun and current() == now and not (ROOT / "versions" / version(2)).exists(),
              (begun, current()))
    Handler.requests.clear()
    began = time.time()
    result = updater("check")
    check("good update, while the browser runs", result.returncode == 0 and current() == version(2)
          and browser_version() == now, (result.stderr, current()))
    print(f"     {time.time() - began:.0f} s without the download; asked for:",
          [(p, s) for p, s, _ in Handler.requests])
    check("requests say nothing about this computer",
          all(set(h) <= {"Host", "User-Agent", "Connection", "Range"} and h["User-Agent"] == "Drystone"
              for _, _, h in Handler.requests), Handler.requests)
    left = [*ROOT.glob("versions/.new"), *ROOT.glob("state/test-*/**/*"), *ROOT.glob("state/download-*")]
    check("nothing is left over", not left, left)
    check("running version is kept", first.exists())
    stop()

    # ---- The new version proves itself
    browser = launch("about:blank")
    wait(browser_version)
    check("new version starts", browser_version() == version(2))
    time.sleep(3)
    zombies = [p for p in pathlib.Path("/proc").glob("[0-9]*/stat")
               if "(drystone-update) Z" in p.read_text()]
    check("no dead processes are left", not zombies, zombies)
    check("not proven at once", versions().get("unproven") == version(2), versions())
    check("proven after a while", wait(lambda: "unproven" not in versions(), 30), versions())
    stop()

    announce(sign(0, small))
    refused("older version, really signed", "already announced", version(2))
    announce(text)
    result = updater("check")
    check("same version again", result.returncode == 0 and current() == version(2), result.stderr)

    # ---- Two at once
    announce(sign(3, later))
    both = [subprocess.Popen([ROOT / "updater/drystone-updater", "check"], env=ENV, stderr=subprocess.PIPE)
            for _ in range(2)]
    codes = sorted(p.wait() for p in both)
    check("two updaters at once", codes[0] == 0 and codes[1] and current() == version(3), (codes, current()))

    # ---- Back from a version that crashes, with browser data
    page = WORK / "server/page.html"
    page.write_text("<title>t</title><script>localStorage.n=+(localStorage.n||0)+1;document.cookie="
                    "'c=kept;max-age=999999';document.title='visit '+localStorage.n+' '+document.cookie</script>")
    address = ENV["DRYSTONE_TEST_SERVER"] + "/page.html"
    launch(address)
    check("browser data: first visit", wait(lambda: any("visit 1 c=kept" == p["title"] for p in pages())))
    wait(lambda: "unproven" not in versions(), 30)
    time.sleep(32)  # Cookies are written every 30 seconds.
    stop()
    form = sqlite3.connect(PROFILE / "Default/Web Data")
    form.execute("insert into autofill values ('city', 'Eger', 'eger', 1700000000, 1700000000, 3)")
    form.commit()
    form.close()
    announce(sign(4, bad))
    result = updater("check")
    check("version that will crash gets installed", current() == version(4), result.stderr)
    launch(address)
    back = wait(lambda: browser_version() == version(3), 90)
    starts = (WORK / "starts").read_text().count("start")
    check("goes back after two crashes without the page", back and current() == version(3) and starts == 3,
          (current(), starts))
    check("does not open that page in the old version", wait(pages) and not any("page.html" in p["url"] for p in pages()),
          pages() if back else "")
    launch(address)
    title = wait(lambda: [p["title"] for p in pages() if re.match(r"visit \d+ c=kept", p["title"])], 20)
    check("old version opens the data of the newer one", title, pages() if back else "")
    print("     ", title)
    time.sleep(12)  # History is written every 10 seconds.
    check("old version keeps running", processes())
    stop()
    history = sqlite3.connect(f"file:{PROFILE}/Default/History?immutable=1", uri=True)
    visits = history.execute("select visit_count from urls where url = ?", (address,)).fetchone()
    check("history is kept", visits and visits[0] >= 2, visits)
    print("      visits", visits, "last version", (PROFILE / "Last Version").read_text())
    form = sqlite3.connect(f"file:{PROFILE}/Default/Web Data?immutable=1", uri=True)
    check("form data is kept", form.execute("select value from autofill").fetchall() == [("Eger",)])
    print("      log:", [l for l in (WORK / "browser.log").read_text().splitlines() if "Put back" in l])
    refused("does not install the broken version again", "did not work on this computer", version(3))
    announce(sign(5, last))
    result = updater("check")
    check("installs the next one", result.returncode == 0 and current() == version(5), result.stderr)
    check("old versions are removed", sorted(p.name for p in (ROOT / "versions").iterdir()) ==
          [version(3), version(5)] or updater("check") and
          sorted(p.name for p in (ROOT / "versions").iterdir()) == [version(3), version(5)],
          list((ROOT / "versions").iterdir()))

    print(f"{sum(results)} of {len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        for pid in processes():
            os.kill(pid, signal.SIGKILL)
