#!/usr/bin/env python3
"""Tests the updater on a running emulator, with good, damaged and forged updates.

    ANDROID_HOME=... updater/testapp/test.py

The emulator must allow "adb root", so use an image without the Play Store. A small web server
in this script plays the part of the GitHub releases page.
"""

import gzip
import hashlib
import http.server
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
ADB = os.path.join(os.environ["ANDROID_HOME"], "platform-tools", "adb")
APP = "io.github.rdrc1.drystone.updatertest"
CHECK, DOWNLOAD, INSTALL = 1_900_000_001, 1_900_000_002, 1_900_000_003
PAGE = f"{APP}/io.github.rdrc1.drystone.updater.UpdateActivity"


class Releases:
    """What the server offers, and what it was asked for."""
    files = {}
    cut_after = None
    requests = []


class Server(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        wanted = self.headers.get("Range")
        Releases.requests.append((self.path, wanted, self.headers.get("User-Agent")))
        # GitHub also redirects both addresses.
        if self.path == "/releases/latest/download/update.json":
            return self.redirect("/files/update.json")
        if self.path.startswith("/releases/download/"):
            return self.redirect("/files/" + self.path.rsplit("/", 1)[1])
        content = Releases.files.get(self.path.removeprefix("/files/"))
        if content is None:
            return self.send_error(404)
        start = int(re.fullmatch(r"bytes=(\d+)-", wanted)[1]) if wanted else 0
        self.send_response(206 if wanted else 200)
        self.send_header("Content-Length", str(len(content) - start))
        self.end_headers()
        end = len(content)
        if Releases.cut_after and not self.path.endswith(".json"):
            end, Releases.cut_after = start + Releases.cut_after, None
        self.wfile.write(content[start:end])
        self.close_connection = True

    def redirect(self, path):
        self.send_response(302)
        self.send_header("Location", f"http://10.0.2.2:8099{path}")
        self.end_headers()

    def log_message(self, *args):
        pass


def adb(*command, check=True):
    result = subprocess.run([ADB, *command], capture_output=True, text=True, timeout=300)
    if check and result.returncode:
        raise RuntimeError(f"adb {command}: {result.stdout}{result.stderr}")
    return result.stdout


def shell(command, check=True):
    return adb("shell", command, check=check)


def wait(what, condition, seconds=90):
    end = time.time() + seconds
    while time.time() < end:
        result = condition()
        if result:
            return result
        time.sleep(1)
    print(adb("logcat", "-d", "-t", "300"))
    raise AssertionError(f"Did not happen: {what}")


def installed():
    """Version code of the installed app according to Android, or 0."""
    match = re.search(rf"^package:{re.escape(APP)} versionCode:(\d+)",
                      shell(f"pm list packages --show-versioncode {APP}"), re.M)
    return int(match[1]) if match else 0


def job(number, run=True):
    """Runs a job now, whatever it waits for. Returns False if it is not planned."""
    if not run:
        return re.search(rf"JOB #u0a\d+/{number}: ", shell(f"dumpsys jobscheduler {APP}"))
    return "Running job" in shell(f"cmd jobscheduler run -f {APP} {number}", check=False)


def log():
    return adb("logcat", "-d", "-s", "DrystoneUpdater")


def screen():
    shell("uiautomator dump /sdcard/screen.xml", check=False)
    return shell("cat /sdcard/screen.xml", check=False)


def press(text):
    """Presses a button, ignoring upper and lower case."""
    def find():
        return re.search(rf'text="(?:{text})"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
                         screen(), re.I)
    left, top, right, bottom = map(int, wait(f"button {text}", find).groups())
    shell(f"input tap {(left + right) // 2} {(top + bottom) // 2}")


def fresh(apk, allowed=True, notifications=True):
    """Installs the app anew, as after a download by hand, and closes it again."""
    Releases.files = {}
    adb("uninstall", APP, check=False)
    adb("install", str(apk))
    # Older versions of Android do not know these permissions.
    for permission in ["ACCESS_LOCAL_NETWORK"] + ["POST_NOTIFICATIONS"] * notifications:
        shell(f"pm grant {APP} android.permission.{permission}", check=False)
    shell(f"appops set {APP} REQUEST_INSTALL_PACKAGES {'allow' if allowed else 'deny'}")
    adb("logcat", "-c")
    Releases.requests.clear()
    shell(f"am start -W -n {APP}/{APP}.BrowserActivity")
    wait("regular check planned", lambda: str(CHECK) in shell(f"dumpsys jobscheduler {APP}"))
    if not allowed and sdk >= 31:
        press("Not now")
    shell("input keyevent HOME")
    time.sleep(3)


def later(days):
    """Moves the clock of the emulator, counted from the real time."""
    shell("settings put global auto_time 0")
    shell(f"date @{int(time.time() + days * 86400)}")


def start():
    shell(f"am force-stop {APP}")
    shell(f"am start -W -n {APP}/{APP}.BrowserActivity")
    time.sleep(2)


def page():
    """Opens the page with the updates and returns what it says."""
    shell(f"am start -W -n {PAGE}")
    time.sleep(2)
    return screen()


def offer(apk, code, **changes):
    content = apk.read_bytes()
    packed = gzip.compress(content, 1)
    Releases.files = {"Drystone.apk.gz": packed, "update.json": json.dumps({
        "versionCode": code, "versionName": f"1.0.0.{code}", "tag": f"1.0.0.{code}",
        "file": "Drystone.apk.gz", "size": len(packed),
        "sha256": hashlib.sha256(packed).hexdigest(), "apkSize": len(content),
        **changes}).encode()}


def downloads():
    return sum(path.startswith("/releases/download/") for path, _, _ in Releases.requests)


def find_and_download(ready=lambda: job(INSTALL, run=False)):
    """Checks for an update and downloads it. Android may start both steps by itself."""
    def step():
        if ready():
            return True
        job(CHECK)
        time.sleep(2)
        job(DOWNLOAD)
        time.sleep(2)
        return ready()
    wait("download", step)


def refused(name, reason):
    """Tries an update until the updater gives up, and expects the old version to stay."""
    before = installed()
    for attempt in range(1, 4):
        # Android installs silently only once in 30 seconds.
        time.sleep(35)
        find_and_download()
        assert job(INSTALL)
        wait(f"refusal {attempt}", lambda: f"failed {attempt} times" in log())
    assert re.search(reason, log()), log()
    count = downloads()
    job(CHECK)
    time.sleep(5)
    assert not job(DOWNLOAD) and downloads() == count, "tries for ever"
    after = installed()
    if after != before:
        details = shell(f"dumpsys package {APP}")
        raise AssertionError(f"version {before} became {after}\n{details}")
    print(f"ok: {name}", flush=True)


def main():
    global sdk
    def rooted():
        adb("root", check=False)
        adb("wait-for-device")
        return shell("id -u", check=False).strip() == "0"
    wait("adb as root", rooted)
    sdk = int(shell("getprop ro.build.version.sdk"))
    print(f"Android with API level {sdk}", flush=True)
    server = http.server.ThreadingHTTPServer(("", 8099), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)

        def build(name, code, key="own", package=APP, megabytes=1):
            store = folder / f"{key}.jks"
            if not store.exists():
                subprocess.run(["keytool", "-genkeypair", "-keystore", store, "-storepass",
                                "updatertest", "-alias", "key", "-keyalg", "RSA", "-keysize",
                                "2048", "-dname", f"CN={key}", "-validity", "9999"],
                               check=True, capture_output=True)
            apk = folder / f"{name}.apk"
            subprocess.run([HERE / "build.sh", apk, str(code), store, package], check=True,
                           capture_output=True,
                           env={**os.environ, "EXTRA_MB": str(megabytes)})
            return apk

        old = build("old", 1)
        new = build("new", 2)
        big = build("big", 3, megabytes=150)

        # With permission: nobody is asked.
        if sdk >= 31:
            fresh(old)
            offer(new, 2)
            find_and_download()
            shell(f"am start -W -n {APP}/{APP}.BrowserActivity")
            time.sleep(2)
            assert job(INSTALL)
            time.sleep(10)
            assert installed() == 1, "installed while the app was open"
            print("ok: waits while the app is open", flush=True)
            shell("input keyevent HOME")
            time.sleep(8)
            find_and_download()
            assert job(INSTALL)
            wait("silent update", lambda: installed() == 2)
            subprocess.run([HERE / "../../scripts/check_updater.sh", APP, "2"], check=True)
            wait("checks go on", lambda: str(CHECK) in shell(f"dumpsys jobscheduler {APP}"))
            wait("files removed", lambda: not shell(
                f"ls /data/user/0/{APP}/no_backup/updates").strip())
            assert all(agent == "Drystone" for _, _, agent in Releases.requests)
            print("ok: silent update", flush=True)

            count = downloads()
            job(CHECK)
            time.sleep(5)
            assert downloads() == count and installed() == 2
            print("ok: no update to the same version", flush=True)

            fresh(old)
            refused_apk = build("forged", 9, key="other")
            offer(refused_apk, 9)
            refused("wrong signature", "Installation: [1-7] .*(signature|UPDATE_INCOMPATIBLE)")
            text = page()
            assert "could not be installed" in text and "up to date" not in text, text
            print("ok: the page says that an update failed", flush=True)

            fresh(new)
            offer(old, 9)
            refused("older version announced as new", "DOWNGRADE")

            fresh(old)
            offer(build("stranger", 9, package="com.example.stranger"), 9)
            refused("another app", "Installation: [1-7] .*inconsistent with")
            assert "com.example.stranger" not in shell("pm list packages")

            fresh(old)
            offer(new, 2, apkSize=new.stat().st_size - 1)
            refused("wrong size", "announced size")

            fresh(old)
            offer(big, 3)
            Releases.cut_after = 40_000_000
            find_and_download()
            assert re.search("connection was cut|unexpected end of stream", log()), log()
            assert any(wanted for _, wanted, _ in Releases.requests), "started again from zero"
            wait("installation planned", lambda: job(INSTALL))
            # The phone loses power, or Android ends the app, while the update is copied.
            time.sleep(0.4)
            shell(f"kill -9 $(pidof {APP}:updater)", check=False)
            time.sleep(3)
            assert installed() in (1, 3)
            print(f"   version {installed()} after the kill", flush=True)
            if installed() == 1:
                shell(f"am start -W -n {APP}/{APP}.BrowserActivity")
                shell("input keyevent HOME")
                time.sleep(8)
                time.sleep(30)
                find_and_download()
                assert job(INSTALL)
            wait("update after interruptions", lambda: installed() == 3, 180)
            print("ok: continues a cut download and an interrupted installation", flush=True)

        # A damaged file never reaches Android's installer.
        fresh(old)
        offer(new, 2, sha256="0" * 64)
        find_and_download(lambda: "failed 3 times" in log())
        assert "Installation:" not in log() and installed() == 1
        print("ok: damaged download", flush=True)

        for difference in (-10, 10):
            fresh(old)
            offer(new, 2)
            size = len(Releases.files["Drystone.apk.gz"]) + difference
            offer(new, 2, size=size)
            find_and_download(lambda: "failed 3 times" in log())
            count = downloads()
            job(CHECK)
            time.sleep(5)
            assert downloads() == count and installed() == 1
        print("ok: file longer or shorter than announced", flush=True)

        # Nobody allowed anything, and new releases come faster than the reminder.
        fresh(old, allowed=False, notifications=False)
        offer(new, 2)
        find_and_download(lambda: "Newest release: 2" in log())
        later(2)
        offer(new, 3)
        find_and_download(lambda: "Newest release: 3" in log())
        start()
        assert "Update ready" not in screen()
        later(4)
        job(CHECK)
        wait("reminder in the browser", lambda: start() or "Update ready" in screen())
        press("Not now")
        start()
        assert "Update ready" not in screen(), "reminds every time"
        later(36)
        offer(new, 4)
        job(CHECK)
        wait("warning in the browser",
             lambda: start() or "No update for over a month" in screen())
        press("Show updates")
        wait("page", lambda: "1.0.0.1" in screen())
        later(0)
        print("ok: warns in the browser when updates do not arrive", flush=True)

        for name, text in {"nonsense": b"<html>", "path": None, "size": None}.items():
            fresh(old)
            if name == "path":
                offer(new, 2, file="../../../other/repository/evil.gz")
            elif name == "size":
                offer(new, 2, apkSize=1 << 40)
            else:
                Releases.files = {"update.json": text}
            find_and_download(lambda: "Cannot read update.json" in log())
            assert not downloads()
        print("ok: bad descriptions", flush=True)

        # Without permission: nothing happens until the user says yes to Android's question.
        fresh(old, allowed=False)
        offer(new, 2)
        # The list may still have notifications from the tests before, so look at the text.
        find_and_download(lambda: downloads() and "Tap to install version 1.0.0.2"
                          in shell("dumpsys notification --noredact"))
        assert not job(INSTALL) and installed() == 1
        shell(f"am start -W -n {PAGE}")
        wait("page", lambda: "1.0.0.2" in screen())
        shell("screencap -p /sdcard/page.png")
        adb("pull", "/sdcard/page.png", os.environ.get("SCREENSHOT", str(folder / "page.png")))
        shell(f"appops set {APP} REQUEST_INSTALL_PACKAGES allow")
        print("ok: asks when it may not install alone", flush=True)
        if sdk < 31:
            press("Update now")
            press("Install|Update")
            wait("update after the question", lambda: installed() == 2)
            print("ok: installs after Android's question", flush=True)
    print("All tests passed.")


if __name__ == "__main__":
    sys.exit(main())
