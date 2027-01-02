"""The tests. Each has a way to break the browser (sabotage) that it must notice."""

import os
import pathlib
import subprocess
import time

from harness import DOWNLOAD, check, wait, Failed

TESTS = []


class Test:
    def __init__(self, run, quick, online, sabotage):
        self.run, self.name = run, run.__name__
        self.quick, self.online, self.sabotage = quick, online, sabotage


def test(quick=False, online=False, sabotage=None):
    def add(run):
        TESTS.append(Test(run, quick, online, sabotage))
        return run
    return add


def flags(*extra):
    return lambda env: env.extra.extend(extra)


NO_SCRIPTS = flags("--blink-settings=scriptEnabled=false")


def missing_program(env):
    env.browser = "/bin/false"


def old_version(env):
    env.version = "1.0.0"


@test(quick=True, sabotage=old_version)
def version(env):
    got = env.start().run("Browser.getVersion")["product"].split("/")[1]
    check(got.startswith(env.version), f"version {got}, expected {env.version}")
    return got


# Stock Chromium is the broken case for the tests of our own changes.
@test(quick=True)
def says_drystone(env):
    tab = env.start().open("chrome://version")
    text = tab.js("document.querySelector('#logo, #company, body').innerText + ' ' + document.title"
                  " + ' ' + document.body.innerText")
    check("Drystone" in text, "chrome://version does not say Drystone")
    tab = env.browsers[0].open("chrome://settings/help")
    time.sleep(2)
    text = tab.js("""(function all(n) { let t = '';
        for (const c of n.childNodes) t += c.nodeType == 3 ? c.textContent + ' ' :
            (c.tagName == 'STYLE' || c.tagName == 'SCRIPT') ? '' : all(c);
        return n.shadowRoot ? t + all(n.shadowRoot) : t; })(document.body)""")
    wrong = [w for w in ("About Chromium", "About Chrome", "Get help with Chrom") if w in text]
    check("Drystone" in text and not wrong, f"About page: {wrong or 'no Drystone'}")


@test(quick=True, sabotage=NO_SCRIPTS)
def page_with_scripts(env):
    tab = env.start().open(env.url("hello"))
    check(tab.js("document.title") == "hello", "wrong page")
    drawn = tab.js("""(() => { const c = document.createElement('canvas').getContext('2d');
        c.fillStyle = '#0f0'; c.fillRect(0, 0, 1, 1); return c.getImageData(0, 0, 1, 1).data[1]; })()""")
    check(drawn == 255, "canvas draws nothing")
    check(tab.js("new Promise(r => { const s = document.createElement('script');"
                 "s.textContent = 'window.ran = 1'; document.body.append(s);"
                 "setTimeout(() => r(window.ran), 100) })") == 1, "scripts do not run")


@test(quick=True, sabotage=flags("--no-sandbox"))
def sandbox(env):
    tab = env.start().open("chrome://sandbox")
    time.sleep(2)
    text = tab.js("document.body.innerText")
    check("You are adequately sandboxed" in text, "not adequately sandboxed")


@test(quick=True, sabotage=missing_program)
def clean_start_and_restart(env):
    browser = env.start()
    tab = browser.open(env.url("keep"))
    tab.js("document.cookie = 'kept=yes; max-age=3600'; localStorage.kept = 'yes'")
    time.sleep(3)
    browser.close()
    check(browser.process.returncode == 0, f"closing ended with code {browser.process.returncode}")
    again = env.start(profile=browser.profile)
    tab = again.open(env.url("keep"))
    check(tab.js("[document.cookie, localStorage.kept]") == ["kept=yes", "yes"],
          "cookie or local storage lost by a restart")
    log = again.log.read_text(errors="replace")
    crashes = [line for line in log.splitlines()
               if ":FATAL:" in line or "Received signal" in line]
    check(not crashes, f"crash in the log: {crashes[:1]}")


def incognito(env):
    env.extra.append("--incognito")


@test(online=True, sabotage=flags("--kiosk"))
def new_tab_ready_to_type(env):
    browser = env.start()
    before = len(browser.pages())
    browser.key("ctrl+t")
    wait("new tab after Ctrl+T", lambda: len(browser.pages()) == before + 1, 8)
    time.sleep(4)
    browser.type(env.url("typed") + "\n")
    try:
        wait("page", lambda: any(p["url"].endswith("/typed") for p in browser.pages()), 8)
    except Failed:
        raise Failed("typing after Ctrl+T does not reach the address bar") from None


@test(sabotage=flags("--kiosk"))
def tabs_and_windows(env):
    browser = env.start()
    before = len(browser.pages())
    browser.key("ctrl+t")
    wait("new tab after Ctrl+T", lambda: len(browser.pages()) == before + 1, 8)
    browser.key("ctrl+l")
    browser.type(env.url("typed") + "\n")
    wait("typed address loaded", lambda: any(p["url"].endswith("/typed") for p in browser.pages()), 10)
    browser.key("ctrl+w")
    wait("closed tab after Ctrl+W", lambda: len(browser.pages()) == before, 8)
    browser.key("ctrl+shift+t")
    wait("reopened tab after Ctrl+Shift+T",
         lambda: any(p["url"].endswith("/typed") for p in browser.pages()), 8)
    for number in range(20):
        browser.open(env.url(f"many{number}"))
    check(len(browser.pages()) >= before + 20, "not all of 20 tabs are open")
    browser.key("ctrl+n")
    wait("new window", lambda: len({browser.run("Browser.getWindowForTarget",
         {"targetId": p["targetId"]})["windowId"] for p in browser.pages()}) == 2, 8)


# Stock Chromium searches with Google, so it is the broken case.
@test()
def search_from_address_bar(env):
    browser = env.start()
    browser.key("ctrl+l")
    browser.type("zebra crossing\n")
    url = wait("search", lambda: next((p["url"] for p in browser.pages() if "zebra" in p["url"]), None), 10)
    check(url.startswith("https://duckduckgo.com/"), f"search goes to {url[:60]}")
    suggested = [h for h in env.proxy.hosts if h == "ac.duckduckgo.com"]
    check(not suggested, "typing was sent for suggestions")


@test(sabotage=flags("--single-process"))
def page_crash(env):
    browser = env.start()
    good = browser.open(env.url("good"))
    bad = browser.open(env.url("bad"))
    browser.cdp.post("Page.crash", session=browser.session(bad.target))
    time.sleep(2)
    check(browser.process.poll() is None, "one crashed page ended the browser")
    check(good.js("document.title") == "good", "the other tab is gone")


@test(sabotage=incognito)
def browser_killed(env):
    browser = env.start()
    tab = browser.open(env.url("first"))
    tab.js("document.cookie = 'kept=yes; max-age=3600'")
    browser.open(env.url("second"))
    time.sleep(35)  # Chromium writes cookies and the session every 30 s at the latest.
    browser.kill()
    again = env.start(profile=browser.profile)
    time.sleep(3)
    again.key("ctrl+shift+t")
    wait("tabs back after a kill", lambda: {"/first", "/second"} <= {
        "/" + p["url"].rsplit("/", 1)[-1] for p in again.pages()}, 10)
    check(again.open(env.url("check")).js("document.cookie") == "kept=yes", "cookie lost")


def no_downloads(env):
    env.download_behavior = "deny"


@test(sabotage=no_downloads)
def downloads(env):
    browser = env.start()
    folder = pathlib.Path(env.work) / "downloads"
    folder.mkdir()
    browser.run("Browser.setDownloadBehavior", {
        "behavior": getattr(env, "download_behavior", "allow"), "downloadPath": str(folder)})
    tab = browser.open(env.url("page"))
    tab.js("location.href = '/download'")
    whole = folder / "whole.bin"
    wait("downloaded file", lambda: whole.is_file() and whole.stat().st_size == len(DOWNLOAD), 15)
    check(whole.read_bytes() == DOWNLOAD, "downloaded file differs")
    tab.js("location.href = '/broken-download'")
    time.sleep(8)
    check(not (folder / "broken.bin").exists(), "a broken-off download looks complete")


PLAY = """new Promise(resolve => {
  const v = document.createElement('video'); v.muted = false; v.src = '/media/%s';
  document.body.append(v);
  const done = () => resolve([v.currentTime, v.getVideoPlaybackQuality().totalVideoFrames,
                              v.webkitAudioDecodedByteCount, v.error && v.error.code]);
  v.onerror = done; v.play().then(() => setTimeout(done, 1500), done); })"""


def no_media(env):
    env.media_folder = "absent/"


@test(sabotage=no_media)
def video_and_sound(env):
    tab = env.start("--autoplay-policy=no-user-gesture-required").open(env.url("page"))
    for name in ("vp9-opus.webm", "av1-opus.webm"):
        seconds, frames, sound, error = tab.js(PLAY % (getattr(env, "media_folder", "") + name))
        check(seconds > 0.5 and frames > 10 and sound > 0 and not error,
              f"{name}: time {seconds:.1f}, frames {frames}, sound bytes {sound}, error {error}")


# Fails until H.264 and AAC play.
@test(sabotage=no_media)
def h264_and_aac(env):
    tab = env.start("--autoplay-policy=no-user-gesture-required").open(env.url("page"))
    says = tab.js("document.createElement('video').canPlayType('video/mp4; codecs=\"avc1.64001f,mp4a.40.2\"')")
    seconds, frames, sound, error = tab.js(PLAY % (getattr(env, "media_folder", "") + "h264-aac.mp4"))
    plays = seconds > 0.5 and frames > 10 and sound > 0
    check(plays, f"pages are told '{says}', but time {seconds:.1f}, frames {frames}, sound {sound}, error {error}")


PASSKEY = """(async () => {
  const id = crypto.getRandomValues(new Uint8Array(16)), c = crypto.getRandomValues(new Uint8Array(32));
  const made = await navigator.credentials.create({publicKey: {challenge: c, rp: {name: 'test'},
    user: {id, name: 'test', displayName: 'test'}, pubKeyCredParams: [{type: 'public-key', alg: -7}],
    authenticatorSelection: {residentKey: 'required', userVerification: 'required'}, timeout: 8000}});
  const got = await navigator.credentials.get({publicKey: {challenge: c, timeout: 8000,
    userVerification: 'required'}});
  return made.id === got.id; })()"""


def no_authenticator(env):
    env.authenticator = False


@test(sabotage=no_authenticator)
def passkeys(env):
    browser = env.start()
    tab = browser.open(f"http://localhost:{env.port}/passkey")
    if getattr(env, "authenticator", True):
        tab.call("WebAuthn.enable")
        tab.call("WebAuthn.addVirtualAuthenticator", {"options": {
            "protocol": "ctap2", "transport": "internal", "hasResidentKey": True,
            "hasUserVerification": True, "isUserVerified": True,
            "automaticPresenceSimulation": True}})
    check(tab.js(PASSKEY, timeout=20), "register and sign in do not match")


@test(sabotage=flags("--disable-site-isolation-trials", "--disable-features=IsolateOrigins,site-per-process"))
def sites_apart(env):
    browser = env.start()
    tab = browser.open(env.url("outer"))
    tab.js(f"new Promise(r => {{ const f = document.createElement('iframe'); f.onload = r;"
           f" f.src = '{env.url('inner', 'b.test')}'; document.body.append(f); }})")
    time.sleep(1)
    frames = [t for t in browser.run("Target.getTargets")["targetInfos"] if t["type"] == "iframe"]
    check(frames, "a frame of another site is in the same process")


# Stock Chromium is the broken case: it calls Google by itself.
ALLOWED = ("update.googleapis.com", "connectivitycheck.gstatic.com", "duckduckgo.com",
           "raw.githubusercontent.com", "github.com", "api.github.com")


@test()
def calls_by_itself(env):
    browser = env.start()
    browser.open(env.url("form")).js(
        "document.body.innerHTML = '<form action=/sent><input name=username autocomplete=username>"
        "<input type=password name=password></form>'; document.forms[0].username.value='a';"
        "document.forms[0].password.value='b'; document.forms[0].requestSubmit()")
    time.sleep(5)
    browser.open("chrome://newtab")
    browser.open("chrome://settings")
    time.sleep(150)
    seen = sorted(set(env.proxy.hosts))
    other = [h for h in seen if h not in ALLOWED and not h.endswith(".gvt1.com")]
    (pathlib.Path(env.work) / "hosts.txt").write_text("\n".join(seen) + "\n")
    check(not other, "contacted " + ", ".join(other))
    return ", ".join(seen) or "nothing"


def dead_network(env):
    env.proxy.online = False


@test(online=True, sabotage=dead_network)
def real_sites(env):
    browser = env.start()
    wrong = []
    for url, word in (("https://github.com/login", "Password"), ("https://www.bbc.com/news", "BBC"),
                      ("https://www.google.com/search?q=oslo", "Oslo"), ("https://m.youtube.com/", "YouTube"),
                      ("https://duckduckgo.com/?q=oslo", "Oslo"), ("https://index.hu/", "Index")):
        try:
            tab = browser.open(url)
            time.sleep(6)
            text = tab.js("document.title + ' ' + (document.body ? document.body.innerText : '')")
            if word.lower() not in text.lower():
                wrong.append(f"{url}: no '{word}' ({text[:50]!r})")
        except Failed as error:
            wrong.append(f"{url}: {error}")
    check(not wrong, "; ".join(wrong))


# A warning bar, such as for missing API keys. An unsupported switch brings one up on purpose.
@test(quick=True, sabotage=flags("--host-resolver-rules=MAP a.invalid 127.0.0.1"))
def no_warning_bar(env):
    browser = env.start(plain=True)
    time.sleep(3)
    from harness import Tab
    tab = Tab(browser, browser.pages()[0]["targetId"])  # the bar belongs to the first tab
    height = tab.js("outerHeight - innerHeight")
    check(height < 115, f"a bar under the address bar takes room ({height} px above the page)")


def other_desktop_name(env):
    env.desktop = "chromium-browser.desktop"


# The window must carry the name that the menu entry names, or the taskbar shows it as another program.
@test(quick=True, sabotage=other_desktop_name)
def window_name(env):
    # The menu entry of install.sh starts the browser with this variable.
    os.environ["CHROME_DESKTOP"] = getattr(env, "desktop", "drystone.desktop")
    try:
        window = env.start(plain=True).focus()
    finally:
        del os.environ["CHROME_DESKTOP"]
    names = subprocess.run(["xprop", "-id", window, "WM_CLASS"], capture_output=True, text=True).stdout
    check('"drystone"' in names.lower(), "window class is " + names.split("=")[-1].strip())
