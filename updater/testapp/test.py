#!/usr/bin/env python3
"""Tests the updater on a running emulator, with good, damaged and forged updates.

    ANDROID_HOME=... updater/testapp/test.py [scenario...]

Without arguments, all scenarios run that fit this version of Android. The emulator must allow "adb root", so use an image without the Play Store. A small web server
in this script plays the part of the GitHub releases page.
"""

import gzip
import hashlib
import http.server
import json
import os
import pathlib
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback

HERE = pathlib.Path(__file__).resolve().parent
ADB = os.path.join(os.environ["ANDROID_HOME"], "platform-tools", "adb")
APP = "io.github.rdrc1.drystone.updatertest"
CHECK, DOWNLOAD, INSTALL = 1_900_000_001, 1_900_000_002, 1_900_000_003
INSTALL_ONCE_CLOSED = 1_900_000_005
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
    raise AssertionError(f"Did not happen: {what}. Screen: {words(screen())}")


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


def clear_log():
    """Android sometimes refuses this for a moment."""
    def clear():
        return subprocess.run([ADB, "logcat", "-c"], capture_output=True).returncode == 0
    wait("empty log", clear, seconds=20)


def log():
    return adb("logcat", "-d", "-s", "DrystoneUpdater")


def screen():
    shell("uiautomator dump /sdcard/screen.xml", check=False)
    # A text with quotation marks comes in single quotes.
    return re.sub(r"='([^']*)'", lambda value: '="' + value[1].replace('"', "&quot;") + '"',
                  shell("cat /sdcard/screen.xml", check=False))


def words(text):
    """The texts on a screen, without the rest."""
    return [word for word in re.findall(r'text="([^"]*)"', text) if word]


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
    Releases.cut_after = None
    later(0)
    adb("uninstall", APP, check=False)
    # A second after a task is gone, Android kills all processes with the app's name. That would
    # also hit the new installation, and its start would never end.
    time.sleep(2)
    adb("install", str(apk))
    # Older versions of Android do not know these permissions.
    for permission in ["ACCESS_LOCAL_NETWORK"] + ["POST_NOTIFICATIONS"] * notifications:
        shell(f"pm grant {APP} android.permission.{permission}", check=False)
    shell(f"appops set {APP} REQUEST_INSTALL_PACKAGES {'allow' if allowed else 'deny'}")
    clear_log()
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


def launch():
    """Opens the app like a tap on its icon, after it was swiped away or stopped."""
    shell(f"am force-stop {APP}")
    shell("am start -W -a android.intent.action.MAIN -c android.intent.category.LAUNCHER"
          f" -n {APP}/{APP}.BrowserActivity")
    time.sleep(2)


def in_front():
    """The activity that the user sees."""
    match = re.search(r"ResumedActivity[:=] *ActivityRecord\{\S+ u0 (\S+)",
                      shell("dumpsys activity activities"))
    return match[1] if match else ""


def status():
    """What the browser says about the updates."""
    def find():
        shell(f"am force-stop {APP}")
        shell(f"am start -W -n {APP}/{APP}.BrowserActivity")
        time.sleep(1)
        text = screen()
        # A warning may cover it.
        if "not now" in text.lower():
            press("Not now")
            time.sleep(1)
            text = screen()
        return re.search(r'text="Status ([A-Z]+): ([^"]*)"', text)
    state, text = wait("status", find).groups()
    shell("input keyevent HOME")
    return state, text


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


def descriptions():
    return sum(path.endswith("latest/download/update.json") for path, _, _ in Releases.requests)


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


def check_again():
    """Makes the app read update.json once more, and gives it time to act on that."""
    count = descriptions()
    def step():
        job(CHECK)
        time.sleep(2)
        return descriptions() > count
    wait("check", step)
    time.sleep(3)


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


class Apps:
    """Builds versions of the test app."""
    folder = None

    @classmethod
    def build(cls, name, code, key="own", package=APP, megabytes=1):
        store = cls.folder / f"{key}.jks"
        if not store.exists():
            subprocess.run(["keytool", "-genkeypair", "-keystore", store, "-storepass",
                            "updatertest", "-alias", "key", "-keyalg", "RSA", "-keysize", "2048",
                            "-dname", f"CN={key}", "-validity", "9999"],
                           check=True, capture_output=True)
        apk = cls.folder / f"{name}.apk"
        if not apk.exists():
            subprocess.run([HERE / "build.sh", apk, str(code), store, package], check=True,
                           capture_output=True,
                           env={**os.environ, "EXTRA_MB": str(megabytes)})
        return apk

    @classmethod
    def old(cls):
        return cls.build("old", 1)

    @classmethod
    def new(cls):
        return cls.build("new", 2)


# Scenarios. The silent ones need Android 12.

def silent_update():
    fresh(Apps.old())
    offer(Apps.new(), 2)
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
    assert updater_works("2")
    wait("checks go on", lambda: str(CHECK) in shell(f"dumpsys jobscheduler {APP}"))
    wait("files removed", lambda: not shell(
        f"ls /data/user/0/{APP}/no_backup/updates").strip())
    assert all(agent == "Drystone" for _, _, agent in Releases.requests)
    print("ok: silent update", flush=True)

    count = downloads()
    check_again()
    assert downloads() == count and installed() == 2
    print("ok: no update to the same version", flush=True)
    assert status()[0] == "CURRENT", status()


def updater_works(code):
    """The check that decides whether a new release may be published."""
    return subprocess.run([HERE / "../../scripts/check_updater.sh", APP, code]).returncode == 0


def broken_updater():
    fresh(Apps.new())
    offer(Apps.new(), 2)
    assert updater_works("2")
    Releases.files = {"update.json": b"<html>"}
    assert not updater_works("2"), "accepts a version that cannot read update.json"
    offer(Apps.new(), 2)
    shell(f"pm disable {APP}/io.github.rdrc1.drystone.updater.UpdateJob")
    assert not updater_works("2"), "accepts a version whose checks do not run"
    print("ok: a release with a broken updater is stopped", flush=True)


def wrong_signature():
    fresh(Apps.old())
    offer(Apps.build("forged", 9, key="other"), 9)
    refused("wrong signature", "Installation: [1-7] .*(signature|UPDATE_INCOMPATIBLE)")
    text = page()
    assert "could not be installed" in text and "up to date" not in text, words(text)
    assert status()[0] == "FAILED", status()
    print("ok: page and browser say that an update failed", flush=True)


def older_version():
    fresh(Apps.new())
    offer(Apps.old(), 9)
    refused("older version announced as new", "DOWNGRADE")


def another_app():
    fresh(Apps.old())
    offer(Apps.build("stranger", 9, package="com.example.stranger"), 9)
    refused("another app", "Installation: [1-7] .*inconsistent with")
    assert "com.example.stranger" not in shell("pm list packages")


def wrong_size():
    fresh(Apps.old())
    offer(Apps.new(), 2, apkSize=Apps.new().stat().st_size - 1)
    refused("wrong size", "announced size")


def interruptions():
    fresh(Apps.old())
    offer(Apps.build("big", 3, megabytes=150), 3)
    Releases.cut_after = 40_000_000
    find_and_download()
    assert re.search("connection was cut|unexpected end of stream", log()), log()
    assert any(wanted for _, wanted, _ in Releases.requests), "started again from zero"
    wait("installation planned", lambda: job(INSTALL, run=False))
    # The phone loses power, or Android ends the app, as soon as the update is being copied.
    copying = shell(f"cmd jobscheduler run -f {APP} {INSTALL}; for i in $(seq 500); do "
                    "ls -d /data/app/vmdl*.tmp 2> /dev/null && break; sleep 0.01; done; "
                    f"kill -9 $(pidof {APP}:updater)")
    assert "vmdl" in copying, copying
    time.sleep(10)
    assert installed() == 1 and "Installation:" not in log(), "was not interrupted"
    shell(f"am start -W -n {APP}/{APP}.BrowserActivity")
    shell("input keyevent HOME")
    time.sleep(8)
    find_and_download()
    assert job(INSTALL)
    wait("update after interruptions", lambda: installed() == 3, 180)
    print("ok: continues a cut download and an interrupted installation", flush=True)


def damaged_download():
    """A damaged file never reaches Android's installer."""
    fresh(Apps.old())
    offer(Apps.new(), 2, sha256="0" * 64)
    find_and_download(lambda: "failed 3 times" in log())
    assert "Installation:" not in log() and installed() == 1
    print("ok: damaged download", flush=True)


def wrong_length():
    for difference in (-10, 10):
        fresh(Apps.old())
        offer(Apps.new(), 2)
        size = len(Releases.files["Drystone.apk.gz"]) + difference
        offer(Apps.new(), 2, size=size)
        find_and_download(lambda: "failed 3 times" in log())
        count = downloads()
        check_again()
        assert downloads() == count and installed() == 1
    print("ok: file longer or shorter than announced", flush=True)


def warnings():
    """Nobody allowed anything, and new releases come faster than the reminder."""
    fresh(Apps.old(), allowed=False, notifications=False)
    offer(Apps.new(), 2)
    check_again()
    later(2)
    offer(Apps.new(), 3)
    check_again()
    start()
    assert "Update ready" not in screen()
    later(4)
    job(CHECK)
    wait("reminder in the browser", lambda: start() or "Update ready" in screen())
    press("Not now")
    start()
    assert "Update ready" not in screen(), "reminds every time"
    print("ok: reminds in the browser of a waiting update", flush=True)


def honest_status():
    """The browser only says that it is up to date if that is known."""
    fresh(Apps.old())
    assert status()[0] == "UNKNOWN", status()
    Releases.files = {"update.json": b"<html>"}
    check_again()
    assert status()[0] == "UNKNOWN", status()
    offer(Apps.old(), 1)
    check_again()
    assert status()[0] == "CURRENT", status()
    # Moving the clock can start the regular check, which must not succeed now.
    Releases.files = {}
    later(4)
    assert status()[0] == "UNKNOWN", status()
    text = page()
    assert "up to date" not in text, words(text)
    later(-1)
    assert status()[0] == "UNKNOWN", status()
    later(36)
    assert status()[0] == "OUTDATED", status()
    text = page()
    assert "up to date" not in text, words(text)
    later(0)
    shell(f"appops set {APP} REQUEST_INSTALL_PACKAGES deny")
    offer(Apps.new(), 2)
    check_again()
    state, text = status()
    assert state == "WAITING" and "1.0.0.2" in text, (state, text)
    print("ok: the browser says what is known about the updates", flush=True)


def outdated():
    """The warning about old versions comes, even if there is a newer release every day."""
    fresh(Apps.old(), allowed=False, notifications=False)
    later(36)
    offer(Apps.new(), 4)
    check_again()
    wait("warning in the browser", lambda: start() or "No update for over a month" in screen())
    press("Show updates")
    wait("page", lambda: "1.0.0.1" in screen())
    print("ok: warns in the browser when updates do not arrive", flush=True)


def bad_descriptions():
    for name, text in {"nonsense": b"<html>", "path": None, "size": None}.items():
        fresh(Apps.old())
        if name == "path":
            offer(Apps.new(), 2, file="../../../other/repository/evil.gz")
        elif name == "size":
            offer(Apps.new(), 2, apkSize=1 << 40)
        else:
            Releases.files = {"update.json": text}
        find_and_download(lambda: "Cannot read update.json" in log())
        assert not downloads()
    print("ok: bad descriptions", flush=True)


def looks_like_the_browser():
    """The page is as light or dark as the browser, which can differ from Android."""
    folder = pathlib.Path(os.environ.get("SCREENSHOTS", Apps.folder))
    looks = {
        "light": ("--ez dark false", 200, 255),
        "dark": ("--ez dark true --ez black false", 10, 80),
        "black": ("--ez dark true --ez black true", 0, 0),
        # Black is only for the dark theme.
        "light-black": ("--ez dark false --ez black true", 200, 255),
        # Notifications do not say it, so the page remembers it.
        "remembered": ("--ez dark true", 0, 0),
    }
    for name, (extras, darkest, brightest) in looks.items():
        shell(f"am force-stop {APP}")
        shell(f"am start -W -n {PAGE} {extras}")
        wait("page", lambda: "1.0.0.2" in screen())
        shell("screencap -p /sdcard/page.png; screencap /sdcard/page.raw")
        adb("pull", "/sdcard/page.png", str(folder / f"page-{name}.png"))
        adb("pull", "/sdcard/page.raw", str(Apps.folder / "page.raw"))
        raw = (Apps.folder / "page.raw").read_bytes()
        width, height = struct.unpack("<II", raw[:8])
        # One pixel at the edge, beside the cards.
        start = len(raw) - 4 * width * height + 4 * (width * (height * 3 // 4) + 5)
        brightness = sum(raw[start:start + 3]) / 3
        assert darkest <= brightness <= brightest, (name, brightness)
    print("ok: the page is as light or dark as the browser", flush=True)


def asks():
    """Without permission, nothing happens until the user says yes to Android's question."""
    fresh(Apps.old(), allowed=False)
    offer(Apps.new(), 2)
    # The list may still have notifications from the tests before, so look at the text.
    find_and_download(lambda: downloads() and "Tap to install version 1.0.0.2"
                      in shell("dumpsys notification --noredact"))
    assert not job(INSTALL) and installed() == 1
    shell(f"am start -W -n {PAGE}")
    wait("page", lambda: "1.0.0.2" in screen())
    # The emulator's graphics driver for Android 17 cannot take pictures.
    if sdk < 37:
        looks_like_the_browser()
    shell(f"appops set {APP} REQUEST_INSTALL_PACKAGES allow")
    print("ok: asks when it may not install alone", flush=True)
    if sdk < 31:
        press("Update now")
        press("Install|Update")
        wait("update after the question", lambda: installed() == 2)
        print("ok: installs after Android's question", flush=True)


def stopped():
    """Google Play Protect may stop an update at night. The emulator does not have it, so this
    sends the answer that Android gives then."""
    fresh(Apps.old())
    offer(Apps.new(), 2)
    find_and_download()
    shell(f"am broadcast -n {APP}/io.github.rdrc1.drystone.updater.InstallResultReceiver"
          " --ei android.content.pm.extra.STATUS 3 --es android.content.pm.extra.STATUS_MESSAGE"
          " 'INSTALL_FAILED_VERIFICATION_FAILURE: Install not allowed'"
          " --el io.github.rdrc1.drystone.updater.VERSION 2")
    def notified():
        return "Play Protect stopped version 1.0.0.2" in shell("dumpsys notification --noredact")
    wait("notification", notified)
    job(INSTALL)
    time.sleep(10)
    assert installed() == 1, "asks again at once"
    assert "Play Protect did not allow" in page(), words(screen())
    if sdk < 37:
        shell("screencap -p /sdcard/page.png")
        adb("pull", "/sdcard/page.png",
            str(pathlib.Path(os.environ.get("SCREENSHOTS", Apps.folder)) / "page-stopped.png"))
    # Notifications may be switched off, so the browser says it too.
    state, text = status()
    assert state == "WAITING" and "Play Protect did not allow" in text, (state, text)
    later(1)
    check_again()
    wait("next try", lambda: job(INSTALL) and False or installed() == 2)
    print("ok: tells why an update was stopped, and tries again the next day", flush=True)


def offered():
    """Someone who always stops the app gets the update when opening it."""
    fresh(Apps.old())
    offer(Apps.new(), 2)
    if sdk < 31:
        find_and_download(lambda: downloads() and "Tap to install version 1.0.0.2"
                          in shell("dumpsys notification --noredact"))
    else:
        find_and_download()
    shell(f"am force-stop {APP}")
    shell(f"am start -W -a android.intent.action.VIEW -n {APP}/{APP}.BrowserActivity")
    time.sleep(2)
    assert "is downloaded" not in screen(), "covers a link"
    launch()
    assert "Version 1.0.0.2 is downloaded" in screen(), words(screen())
    press("Not now")
    launch()
    assert "is downloaded" not in screen(), "asks every time"

    later(1)
    count = descriptions()
    launch()
    assert "Version 1.0.0.2 is downloaded" in screen(), words(screen())
    if sdk < 37:
        shell("screencap -p /sdcard/page.png")
        adb("pull", "/sdcard/page.png",
            str(pathlib.Path(os.environ.get("SCREENSHOTS", Apps.folder)) / "page-offer.png"))
    wait("checks run again", lambda: job(CHECK, run=False) and descriptions() > count)
    print("ok: offers the update on opening, but not every time or over a link", flush=True)

    press("Update now")
    if sdk < 31:
        press("Install|Update")
    if sdk >= 37:
        # Android itself opens the app again. It takes a picture for that, at which it crashes in
        # the emulator, so this only looks at what it wanted to do.
        wait("Android opens the app again", lambda: re.search(
            rf"START u0 {{act=android.intent.action.MAIN [^}}]*cmp={re.escape(APP)}/.BrowserActivity}}"
            r".*com.android.systemui.*result code=0",
            adb("logcat", "-d", "-s", "ActivityTaskManager")))
        print("ok: Android opens the app after the update", flush=True)
        return
    wait("update", lambda: installed() == 2)
    time.sleep(10)
    front = in_front()
    told = "Tap to go back to your tabs" in shell("dumpsys notification --noredact")
    print(f"After the update: {front} in front, notification: {told}", flush=True)
    assert "BrowserActivity" in front or told
    shell("input keyevent HOME")
    shell("am start -W -a android.intent.action.MAIN -c android.intent.category.LAUNCHER"
          f" -f 0x10200000 -n {APP}/{APP}.BrowserActivity")
    wait("browser", lambda: "BrowserActivity" in in_front())
    print("ok: goes on with the browser after the update", flush=True)


def swipe_away():
    """Removes the app from the recent apps, as the user does. Android then ends it."""
    task = re.search(rf"\* Recent #\d+: Task\{{\S+ #(\d+) [^\n]*{re.escape(APP)}",
                     shell("dumpsys activity recents"))
    shell(f"am stack remove {task[1]}")


def told():
    """The updater's notification, if there is one now."""
    text = shell("dumpsys notification --noredact").split("Notification List:")[1]
    return re.search(rf"NotificationRecord\([^\n]*pkg={re.escape(APP)} ",
                     text.split("\n  \n")[0])


def on_close():
    """If the user wants it, a waiting update is installed as soon as the app is swiped away."""
    fresh(Apps.old())
    offer(Apps.new(), 2)
    shell(f"am start -W -n {APP}/{APP}.BrowserActivity")
    find_and_download()
    swipe_away()
    time.sleep(15)
    assert installed() == 1, "installs without being asked to"
    print("ok: off at first", flush=True)

    launch()
    press("Not now")
    press("Status [^\"]*")
    press("Update when I close Drystone[^\"]*")
    time.sleep(2)
    shell("input keyevent BACK")
    time.sleep(20)
    assert installed() == 1, "installed while the app was open"
    shell("input keyevent HOME")
    time.sleep(20)
    assert installed() == 1, "installed although the app was only left"
    print("ok: waits until the app is closed", flush=True)
    shell("am start -W -a android.intent.action.MAIN -c android.intent.category.LAUNCHER"
          f" -f 0x10200000 -n {APP}/{APP}.BrowserActivity")
    time.sleep(3)
    swipe_away()
    shell("am start -a android.intent.action.MAIN -c android.intent.category.LAUNCHER"
          f" -n {APP}/{APP}.BrowserActivity")
    time.sleep(15)
    assert installed() == 1 and "BrowserActivity" in in_front(), "closes the app that is in use"
    print("ok: gives up if the app is opened again at once", flush=True)
    swipe_away()
    start = time.time()
    wait("update after closing", lambda: installed() == 2, seconds=20)
    print(f"ok: installed {time.time() - start:.0f} seconds after closing", flush=True)
    time.sleep(10)
    assert not told() and APP not in in_front()
    print("ok: says nothing", flush=True)
    launch()
    assert "is downloaded" not in screen() and "CURRENT" in screen(), words(screen())


def on_close_later():
    """Android ends the service soon after the app was left. Then a job has to notice."""
    fresh(Apps.old())
    offer(Apps.new(), 2)
    shell(f"am start -W -n {PAGE}")
    press("Update when I close Drystone[^\"]*")
    shell("input keyevent BACK")
    shell(f"am start -W -n {APP}/{APP}.BrowserActivity")
    find_and_download()
    launch()
    assert "is downloaded" not in screen(), "asks although it should not"
    shell("input keyevent HOME")
    shell(f"am make-uid-idle {APP}")
    wait("end of the service", lambda: "CloseService" not in shell(
        f"dumpsys activity services {APP}"))
    swipe_away()
    time.sleep(5)
    assert installed() == 1
    wait("job", lambda: job(INSTALL_ONCE_CLOSED) or installed() == 2)
    wait("update found by the job", lambda: installed() == 2)
    print("ok: also installs if the app was left long ago", flush=True)


def reopens():
    """Opens the app again after the update, if the user allows that."""
    fresh(Apps.old(), allowed=True)
    offer(Apps.new(), 2)
    shell(f"am start -W -n {PAGE}")
    if sdk >= 37:
        assert "Reopen" not in screen()
        return
    if sdk < 31:
        assert "when I close" not in screen()
    find_and_download(lambda: downloads() and not job(DOWNLOAD, run=False))
    press("Reopen after an update[^\"]*")
    wait("Android's page for the permission", lambda: APP not in in_front())
    shell("input keyevent BACK")
    wait("page", lambda: "Reopen" in screen())
    assert not re.search(r'text="Reopen[^>]*checked="true"', screen()), "on without permission"
    shell(f"appops set {APP} SYSTEM_ALERT_WINDOW allow")
    press("Reopen after an update[^\"]*")
    wait("switch", lambda: re.search(r'text="Reopen[^>]*checked="true"', screen()))
    shell(f"am start -W -n {APP}/{APP}.BrowserActivity")
    launch()
    press("Update now")
    if sdk < 31:
        press("Install|Update")
    wait("update", lambda: installed() == 2)
    wait("browser", lambda: "BrowserActivity" in in_front(), seconds=30)
    time.sleep(8)
    assert "BrowserActivity" in in_front() and not told()
    print("ok: opens again by itself with the permission", flush=True)
    shell(f"am start -W -n {PAGE}")
    press("Reopen after an update[^\"]*")
    wait("Android's page to take it back", lambda: APP not in in_front())
    shell("input keyevent BACK")
    wait("hint", lambda: "still allows" in screen())
    print("ok: leads to Android's page when switched off", flush=True)


def question_waits():
    """The question for the permission does not cover another question at the first start."""
    fresh(Apps.old())
    shell(f"pm clear {APP}")
    shell(f"appops set {APP} REQUEST_INSTALL_PACKAGES deny")
    shell(f"am start -W --ez question true -n {APP}/{APP}.BrowserActivity")
    time.sleep(8)
    assert "A question of the browser" in screen(), words(screen())
    press("Answer")
    wait("question", lambda: "Install updates automatically?" in screen(), seconds=30)
    press("Not now")
    launch()
    time.sleep(6)
    assert "Install updates automatically?" not in screen(), "asks again"
    print("ok: waits for other questions", flush=True)


SILENT = [question_waits, on_close, on_close_later, silent_update, stopped, wrong_signature, older_version, another_app, wrong_size,
          interruptions]
ALWAYS = [broken_updater, damaged_download, wrong_length, warnings, outdated, honest_status,
          bad_descriptions, asks, reopens,
          offered]


def main():
    global sdk
    def rooted():
        adb("root", check=False)
        adb("wait-for-device")
        return shell("id -u", check=False).strip() == "0"
    wait("adb as root", rooted)
    sdk = int(shell("getprop ro.build.version.sdk"))
    print(f"Android with API level {sdk}", flush=True)
    wanted = sys.argv[1:]
    scenarios = [scenario for scenario in (SILENT if sdk >= 31 else []) + ALWAYS
                 if not wanted or scenario.__name__ in wanted]
    if len(scenarios) < len(wanted) or not scenarios:
        sys.exit("Unknown scenario")
    server = http.server.ThreadingHTTPServer(("", 8099), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    failed = []
    with tempfile.TemporaryDirectory() as folder:
        Apps.folder = pathlib.Path(folder)
        for scenario in scenarios:
            try:
                scenario()
            except (AssertionError, RuntimeError, subprocess.SubprocessError):
                traceback.print_exc()
                print(f"FAILED: {scenario.__name__}", flush=True)
                failed.append(scenario.__name__)
    if failed:
        sys.exit(f"Failed: {' '.join(failed)}")
    print(f"All {len(scenarios)} scenarios passed.")


if __name__ == "__main__":
    main()
