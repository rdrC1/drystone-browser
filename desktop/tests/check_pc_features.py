#!/usr/bin/env python3
"""Checks the visible features of a built PC browser on Linux, on a virtual display.

    xvfb-run -a -s "-screen 0 1280x900x24" python3 desktop/tests/check_pc_features.py \\
        <browser> <folder for screenshots> [--proxy=host:port] [--ignore-certificate-errors] [check ...]

Needs the internet (the lists, example.net, the Web Store), ImageMagick and xdotool, and must not
run as root. It prints PASS or FAIL for each check and exits with 1 if one failed. Screenshots of
menus, dialogs and the private window are to be looked at: only their background is measured.
Without names, all checks run: warning, damaged, darkening, flash, strict, webgpu, black,
extension, hungarian.
"""

import base64, http.server, json, os, pathlib, shutil, socket, struct, subprocess, sys
import tempfile, threading, time, urllib.parse

ARGS = [a for a in sys.argv[1:] if a.startswith("--")]
WORDS = [a for a in sys.argv[1:] if not a.startswith("--")]
if len(WORDS) < 2:
    sys.exit(__doc__)
BROWSER, SHOTS, CHOSEN = WORDS[0], pathlib.Path(WORDS[1]), WORDS[2:]
PROXY = next((a.split("=", 1)[1] for a in ARGS if a.startswith("--proxy=")), "")
EXTRA = [a for a in ARGS if not a.startswith("--proxy=")]
WORK = pathlib.Path(tempfile.mkdtemp(prefix="drystone-check-"))
SHOTS.mkdir(parents=True, exist_ok=True)
EXTENSION = "ddkjiahejlhfcafbddmgiahcphecmpfh"  # uBlock Origin Lite
failed = []


def result(name, good, detail=""):
    print(("PASS " if good else "FAIL ") + name + (f"  ({detail})" if detail else ""), flush=True)
    if not good:
        failed.append(name)


class Socket:
    """The little of the DevTools protocol that is needed here."""

    def __init__(self, port, path):
        self.socket = socket.create_connection(("127.0.0.1", port), 30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.socket.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                             f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                             "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        self.file = self.socket.makefile("rb")
        while self.file.readline() not in (b"\r\n", b""):
            pass
        self.calls = 0

    def send(self, message):
        data = json.dumps(message).encode()
        if len(data) < 126:
            head = bytes([0x81, 0x80 | len(data)])
        elif len(data) < 65536:
            head = b"\x81\xfe" + struct.pack(">H", len(data))
        else:
            head = b"\x81\xff" + struct.pack(">Q", len(data))
        mask = os.urandom(4)
        self.socket.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def receive(self):
        message = b""
        while True:
            head = self.file.read(2)
            if len(head) < 2:
                raise RuntimeError("the browser closed the connection")
            length = head[1] & 127
            if length == 126:
                length = struct.unpack(">H", self.file.read(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self.file.read(8))[0]
            message += self.file.read(length)
            if head[0] & 0x80:
                return json.loads(message)

    def call(self, method, params=None, session=None, timeout=60):
        self.calls += 1
        message = {"id": self.calls, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        self.socket.settimeout(timeout)
        self.send(message)
        while True:
            answer = self.receive()
            if answer.get("id") == message["id"]:
                if "error" in answer:
                    raise RuntimeError(f"{method}: {answer['error']['message']}")
                return answer["result"]


class Browser:
    def __init__(self, profile, args=(), language="en"):
        port = profile / "DevToolsActivePort"
        port.unlink(missing_ok=True)
        profile.mkdir(parents=True, exist_ok=True)
        flags = [f"--user-data-dir={profile}", "--remote-debugging-port=0", "--no-first-run",
                 "--no-default-browser-check", "--password-store=basic", "--window-size=1280,900",
                 "--window-position=0,0", *EXTRA, *args]
        if PROXY and not any(a.startswith("--proxy-pac-url") for a in args):
            flags.append(f"--proxy-server={PROXY}")
        self.process = subprocess.Popen(
            [BROWSER, *flags, "about:blank"], stdout=open(SHOTS / "browser.log", "ab"), stderr=subprocess.STDOUT,
            env=os.environ | {"HOME": str(WORK), "LANGUAGE": language})
        for _ in range(120):
            if port.is_file() and len(port.read_text().split()) == 2:
                break
            time.sleep(0.5)
        number, path = port.read_text().split()
        self.cdp = Socket(int(number), path)
        self.session = None
        time.sleep(3)
        page = [t for t in self.cdp.call("Target.getTargets")["targetInfos"] if t["type"] == "page"][0]
        self.session = self.cdp.call(
            "Target.attachToTarget", {"targetId": page["targetId"], "flatten": True})["sessionId"]

    def open(self, url, wait=6):
        self.cdp.call("Page.navigate", {"url": url}, self.session)
        time.sleep(wait)

    def js(self, expression):
        answer = self.cdp.call("Runtime.evaluate", {
            "expression": expression, "returnByValue": True, "awaitPromise": True,
            "userGesture": True}, self.session)
        return answer["result"].get("value")

    def click_id(self, element):
        """Clicks an element of the browser's own pages, through all shadow trees."""
        return self.js("(()=>{const w=r=>{for(const e of r.querySelectorAll('*')){if(e.id===%s){e.click();"
                       "return true}if(e.shadowRoot&&w(e.shadowRoot))return true}return false};"
                       "return w(document)})()" % json.dumps(element))

    def text(self):
        return self.js("(()=>{let s='';const w=r=>{for(const e of r.querySelectorAll('*')){if(e.shadowRoot)"
                       "w(e.shadowRoot);for(const n of e.childNodes)if(n.nodeType===3)s+=n.data+' '}};"
                       "w(document);return s})()") or ""

    def alive(self):
        return self.process.poll() is None

    def close(self):
        try:
            self.cdp.call("Browser.close")
        except (OSError, RuntimeError):
            pass
        try:
            self.process.wait(20)
        except subprocess.TimeoutExpired:
            self.process.kill()


def shot(name):
    subprocess.run(["import", "-window", "root", str(SHOTS / f"{name}.png")], check=True)


def brightness(x, y):
    """The brightest channel of one point of the screen, 0 to 255."""
    text = subprocess.run(["import", "-window", "root", "-crop", f"1x1+{x}+{y}", "-depth", "8",
                           "txt:-"], capture_output=True, text=True, check=True).stdout
    return max(int(v) for v in text.split("(")[1].split(")")[0].split(",")[:3])


def keys(*what):
    subprocess.run(["xdotool", *what], check=False)
    time.sleep(3)


def blocked_lists():
    """A proxy setting that keeps only the lists from being downloaded."""
    rest = f"PROXY {PROXY}" if PROXY else "DIRECT"
    pac = ("function FindProxyForURL(u,h){return h=='raw.githubusercontent.com'?"
           f"'PROXY 127.0.0.1:9':'{rest}'}}")
    return "--proxy-pac-url=data:application/x-ns-proxy-autoconfig," + urllib.parse.quote(pac)


def wait_for_lists(profile):
    for _ in range(90):
        files = [profile / "Drystone Danger List" / f"{n}.bin" for n in ("sites", "new")]
        if all(f.is_file() and f.stat().st_size > 1000 for f in files):
            return True
        time.sleep(1)
    return False


def warned(browser):
    return bool(browser.js("!!document.getElementById('details-button') && "
                           "!!document.getElementById('proceed-link')"))


def warning():
    profile = WORK / "warning"
    b = Browser(profile)
    result("lists are downloaded", wait_for_lists(profile))
    b.open("http://example.net/", 8)
    result("a listed site gives the warning", warned(b))
    shot("warning")
    b.js("document.getElementById('details-button').click();"
         "document.getElementById('proceed-link').click()")
    time.sleep(8)
    result("going on opens the site", b.js("document.title") == "Example Domain")
    b.open("https://example.com/")
    result("an unlisted site gives no warning", not warned(b) and b.js("document.title") == "Example Domain")
    b.close()
    # Navigations that are given up before their check has answered, and a restart each time.
    died = 0
    for number in range(6):
        b = Browser(profile)
        try:
            for step in range(12):
                b.cdp.call("Page.navigate", {"url": f"http://example.net/{number}-{step}"}, b.session)
                time.sleep((step % 4) * 0.05)
            b.open("https://example.com/", 12)
            died += not b.alive()
        except (OSError, RuntimeError):
            died += 1
        b.close()
    result("no crash when checks are given up (6 starts)", not died, f"{died} crashed, see browser.log")


def damaged():
    profile = WORK / "damaged"
    b = Browser(profile, [blocked_lists()])
    b.open("http://example.net/", 10)
    result("no list download: pages open, nothing crashes", b.alive() and not warned(b),
           b.js("document.title"))
    b.close()
    folder = profile / "Drystone Danger List"
    folder.mkdir(exist_ok=True)
    for name in ("sites", "new"):
        (folder / f"{name}.bin").write_bytes(os.urandom(100000))
        (folder / f"{name}.etag").write_text('"old"')
    b = Browser(profile, [blocked_lists()])
    b.open("http://example.net/", 10)
    result("damaged list: pages open, nothing crashes", b.alive() and not warned(b))
    b.close()
    b = Browser(profile)
    time.sleep(30)
    b.open("http://example.net/", 8)
    result("damaged list is fetched again", warned(b))
    b.close()


class Pages(http.server.BaseHTTPRequestHandler):
    PAGE = b"<!doctype html><title>light</title><body style='background:#fff;margin:0;height:100vh'>text"

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.path.startswith("/slow"):
            self.wfile.write(b" " * 2048)
            self.wfile.flush()
            time.sleep(2)
        self.wfile.write(self.PAGE)

    def log_message(self, *args):
        pass


def local():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"


def darkening():
    url, profile = local(), WORK / "darkening"
    b = Browser(profile, ["--force-dark-mode"])
    b.open(url + "/", 4)
    result("dark browser: a light page is darkened", brightness(900, 600) < 80)
    for wanted, name in ((False, "switched off: the page stays light"), (True, "switched on again")):
        b.open("chrome://settings/appearance", 4)
        b.click_id("drystoneDarkenWebsites")
        time.sleep(2)
        b.open(url + "/", 4)
        value = brightness(900, 600)
        result(name, value < 80 if wanted else value > 200, f"brightness {value}")
    b.close()
    b = Browser(WORK / "light")
    b.open(url + "/", 4)
    result("light browser: the page stays light", brightness(900, 600) > 200)
    b.close()


def flash():
    url = local()
    b = Browser(WORK / "flash", ["--force-dark-mode"])
    b.open(url + "/", 4)
    seen = []
    for number in range(5):
        b.cdp.send({"id": 100000 + number, "method": "Page.navigate",
                    "params": {"url": f"{url}/slow{number}"}, "sessionId": b.session})
        end = time.time() + 4
        while time.time() < end:
            seen.append(brightness(900, 600))
    result("no white flash while a page loads (sampled, not every frame)", max(seen) < 80,
           f"{len(seen)} samples, brightest {max(seen)}")
    b.close()


TIMING = ("(()=>{let s=0;const f=(a,i)=>(a*31+i)%1000003;const t=performance.now();"
          "for(let k=0;k<4;k++)for(let i=0;i<5e6;i++)s=f(s,i);return Math.round(performance.now()-t)})()")


def strict():
    b = Browser(WORK / "strict")
    times = {}
    for url in ("https://www.wikipedia.org/", "https://example.com/"):
        b.open(url)
        times[url] = b.js(TIMING)
    known, unknown = times.values()
    result("an unknown site runs without the optimizer, a well-known one with it",
           unknown > known * 1.8, f"well known {known} ms, unknown {unknown} ms")
    b.close()


def webgpu():
    profile = WORK / "webgpu"
    state = lambda: json.loads((profile / "Local State").read_text()).get("drystone", {}).get("webgpu_allowed", False)
    b = Browser(profile)
    b.open("chrome://settings/security", 4)
    result("WebGPU is off on a new profile", not state())
    b.click_id("drystoneWebgpu")
    time.sleep(2)
    shot("webgpu-on")
    b.close()
    result("the WebGPU switch is saved", state())


def black():
    profile = WORK / "black"
    b = Browser(profile, ["--force-dark-mode"])
    b.open("chrome://settings/appearance", 5)
    shot("settings")
    result("tab strip and toolbar are black", brightness(700, 20) == 0 and brightness(108, 63) == 0)
    result("settings page is black", brightness(1150, 600) == 0)
    keys("mousemove", "1256", "63", "click", "1")
    shot("menu")
    result("main menu is black", brightness(890, 120) == 0)
    for number, name in enumerate(("History", "Bookmarks", "Tools")):
        keys("mousemove", "960", str((280, 340, 614)[number]))
        shot(f"submenu-{name.lower()}")
    keys("key", "Escape")
    keys("key", "Escape")
    keys("key", "ctrl+d")
    shot("dialog-bookmark")
    keys("key", "Escape")
    keys("key", "ctrl+shift+Delete")
    shot("dialog-delete-data")
    for name in ("history", "downloads", "extensions", "bookmarks"):
        b.open(f"chrome://{name}/", 3)
        shot(f"page-{name}")
    keys("key", "ctrl+shift+n")
    shot("private-window")
    result("private window is black", brightness(700, 20) == 0)
    b.close()


def extension():
    profile = WORK / "extension"
    b = Browser(profile, ["--force-dark-mode"])
    b.open(f"https://chromewebstore.google.com/detail/ublock-origin-lite/{EXTENSION}", 12)
    # Closes the store's advertisements for Chrome, then "Add to Chrome" and "Add extension".
    for x, y in ((1012, 390), (1098, 350), (1094, 425)):
        keys("mousemove", str(x), str(y), "click", "1")
    time.sleep(6)
    shot("extension-question")
    keys("mousemove", "778", "243", "click", "1")
    time.sleep(20)
    shot("extension-added")
    result("an extension installs from the Web Store",
           (profile / "Default/Extensions" / EXTENSION).is_dir(),
           "the clicks follow the store's layout: if it fails, look at extension-question.png")
    b.close()


def hungarian():
    b = Browser(WORK / "hungarian", ["--force-dark-mode"], language="hu")
    for page, words in (("appearance", ["Webhelyek sötétítése"]),
                        ("security", ["Veszélyes webhelyek", "Figyelmeztet, mielőtt", "WebGPU"])):
        b.open(f"chrome://settings/{page}", 5)
        text = b.text()
        shot(f"hungarian-{page}")
        missing = [w for w in words if w not in text]
        result(f"Hungarian texts: {page}", not missing, ", ".join(missing))
    b.close()


CHECKS = (warning, damaged, darkening, flash, strict, webgpu, black, extension, hungarian)
for check in CHECKS:
    if not CHOSEN or check.__name__ in CHOSEN:
        try:
            check()
        except Exception as error:  # One broken check must not hide the others.
            result(check.__name__, False, f"{type(error).__name__}: {error}"[:200])
shutil.rmtree(WORK, ignore_errors=True)
sys.exit(1 if failed else 0)
