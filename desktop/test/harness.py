"""Starts a browser build, talks to it over the DevTools protocol, serves test pages and records
every host the browser asks for. Python standard library only."""

import base64
import http.server
import json
import os
import pathlib
import select
import shutil
import socket
import socketserver
import struct
import subprocess
import tempfile
import threading
import time
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent


class Failed(Exception):
    pass


def check(condition, message):
    if not condition:
        raise Failed(message)


def wait(what, condition, seconds=20):
    end = time.monotonic() + seconds
    while True:
        value = condition()
        if value:
            return value
        if time.monotonic() > end:
            raise Failed(f"no {what} after {seconds} s")
        time.sleep(0.2)


# ---- test pages ----

PAGE = b"<!doctype html><meta charset=utf-8><title>%s</title><body><h1>%s</h1>"
DOWNLOAD = bytes(range(256)) * 4096


class Pages(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def send(self, body, kind="text/html", headers=(), length=None):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body) if length is None else length))
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        name = path.strip("/")
        if name.startswith("media/") and (HERE / name).is_file():
            kind = "video/mp4" if name.endswith(".mp4") else "video/webm"
            self.send((HERE / name).read_bytes(), kind)
        elif name == "download":
            self.send(DOWNLOAD, "application/octet-stream",
                      [("Content-Disposition", "attachment; filename=whole.bin")])
        elif name == "broken-download":
            # Promises more than it sends, then hangs up.
            self.send(DOWNLOAD[:100_000], "application/octet-stream",
                      [("Content-Disposition", "attachment; filename=broken.bin")],
                      length=len(DOWNLOAD))
            self.close_connection = True
        else:
            title = (name or "start").encode()
            self.send(PAGE % (title, title))


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass


def serve(handler):
    server = Server(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# ---- proxy that records, and refuses unless online ----

class Proxy(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True

    def __init__(self, online):
        self.online = online
        self.hosts = []
        super().__init__(("127.0.0.1", 0), ProxyRequest)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def handle_error(self, request, client_address):
        pass


class ProxyRequest(socketserver.BaseRequestHandler):
    def handle(self):
        head = b""
        while b"\r\n\r\n" not in head:
            data = self.request.recv(65536)
            if not data:
                return
            head += data
        method, target = head.split(b" ", 2)[:2]
        host = (target.decode().rsplit(":", 1)[0] if method == b"CONNECT"
                else urllib.parse.urlsplit(target.decode()).hostname)
        self.server.hosts.append(host)
        upstream = os.environ.get("https_proxy")
        if not self.server.online or method != b"CONNECT":
            self.request.sendall(b"HTTP/1.1 502 Refused\r\nContent-Length: 0\r\n"
                                 b"Connection: close\r\n\r\n")
            return
        if upstream:
            parts = urllib.parse.urlsplit(upstream)
            other = socket.create_connection((parts.hostname, parts.port), 30)
            other.sendall(head)
        else:
            name, port = target.decode().rsplit(":", 1)
            other = socket.create_connection((name, int(port)), 30)
            self.request.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
        with other:
            ends = [self.request, other]
            while True:
                ready = select.select(ends, [], [], 120)[0]
                if not ready:
                    return
                for source in ready:
                    data = source.recv(65536)
                    if not data:
                        return
                    ends[source is ends[0]].sendall(data)


# ---- DevTools protocol ----

class Socket:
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

    def send(self, text):
        data = text.encode()
        head = b"\x81"
        if len(data) < 126:
            head += bytes([0x80 | len(data)])
        elif len(data) < 65536:
            head += b"\xfe" + struct.pack(">H", len(data))
        else:
            head += b"\xff" + struct.pack(">Q", len(data))
        mask = os.urandom(4)
        self.socket.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def receive(self):
        message = b""
        while True:
            head = self.file.read(2)
            if len(head) < 2:
                raise Failed("the browser closed the connection")
            length = head[1] & 127
            if length == 126:
                length = struct.unpack(">H", self.file.read(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self.file.read(8))[0]
            message += self.file.read(length)
            if head[0] & 0x80:
                return json.loads(message)

    def post(self, method, params=None, session=None):
        """Sends without waiting for an answer."""
        self.calls += 1
        message = {"id": self.calls, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        self.send(json.dumps(message))

    def call(self, method, params=None, session=None, timeout=30):
        self.calls += 1
        call = self.calls
        message = {"id": call, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        self.socket.settimeout(timeout)
        try:
            self.send(json.dumps(message))
            while True:
                answer = self.receive()
                if answer.get("id") == call:
                    break
        except socket.timeout:
            raise Failed(f"no answer to {method}") from None
        if "error" in answer:
            raise Failed(f"{method}: {answer['error']['message']}")
        return answer["result"]


# ---- the browser ----

class Browser:
    def __init__(self, env, args=(), profile=None, plain=False):
        self.env = env
        self.profile = pathlib.Path(profile or tempfile.mkdtemp(prefix="profile-", dir=env.work))
        self.log = self.profile.parent / (self.profile.name + ".log")
        port_file = self.profile / "DevToolsActivePort"
        port_file.unlink(missing_ok=True)
        command = [env.browser, "--remote-debugging-port=0", f"--user-data-dir={self.profile}",
                   "--no-first-run", "--no-default-browser-check", "--password-store=basic",
                   "--window-size=1280,900", "--window-position=0,0", "--enable-logging=stderr",
                   f"--proxy-server=127.0.0.1:{env.proxy.server_address[1]}",
                   "--proxy-bypass-list=*.test;localhost;127.0.0.1",
                   # Chromium shows a warning bar for this switch, so "plain" leaves it out.
                   *([] if plain else ["--host-resolver-rules=MAP *.test 127.0.0.1"]),
                   *env.extra, *args, "about:blank"]
        with open(self.log, "ab") as log:
            self.process = subprocess.Popen(command, stdout=log, stderr=log, start_new_session=True)

        def port():
            if self.process.poll() is not None:
                raise Failed(f"the browser ended with code {self.process.returncode}")
            lines = port_file.read_text().split() if port_file.is_file() else []
            return lines if len(lines) == 2 else None

        number, path = wait("DevTools port", port, 40)
        self.cdp = Socket(int(number), path)
        self.sessions = {}

    def pages(self):
        return [t for t in self.cdp.call("Target.getTargets")["targetInfos"] if t["type"] == "page"]

    def session(self, target):
        if target not in self.sessions:
            self.sessions[target] = self.cdp.call(
                "Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        return self.sessions[target]

    def open(self, url):
        target = self.cdp.call("Target.createTarget", {"url": url})["targetId"]
        tab = Tab(self, target)
        tab.loaded()
        return tab

    def run(self, method, params=None):
        return self.cdp.call(method, params)

    def close(self):
        if self.process.poll() is None:
            try:
                self.cdp.call("Browser.close", timeout=10)
                self.process.wait(15)
            except Exception:
                self.kill()

    def kill(self):
        try:
            os.killpg(self.process.pid, 9)
        except (ProcessLookupError, AttributeError):
            self.process.kill()
        self.process.wait(10)

    # Real keyboard input to the window, as a person types (Linux with xdotool).
    def xdotool(self, *args):
        check(shutil.which("xdotool"), "xdotool is missing")
        return subprocess.run(["xdotool", *args], capture_output=True, text=True).stdout.split()

    def focus(self):
        window = wait("browser window", lambda: self.xdotool(
            "search", "--onlyvisible", "--pid", str(self.process.pid)))[-1]
        self.xdotool("windowfocus", "--sync", window)
        return window

    def key(self, *keys):
        self.focus()
        self.xdotool("key", "--clearmodifiers", *keys)
        time.sleep(0.5)

    def type(self, text):
        self.focus()
        self.xdotool("type", "--delay", "40", text)


class Tab:
    def __init__(self, browser, target):
        self.browser, self.target = browser, target

    def call(self, method, params=None, timeout=30):
        return self.browser.cdp.call(method, params, self.browser.session(self.target), timeout)

    def js(self, expression, timeout=30):
        answer = self.call("Runtime.evaluate", {
            "expression": expression, "returnByValue": True, "awaitPromise": True,
            "userGesture": True}, timeout)
        if "exceptionDetails" in answer:
            detail = answer["exceptionDetails"]
            raise Failed(detail.get("exception", {}).get("description", detail["text"])[:200])
        return answer["result"].get("value")

    def loaded(self):
        def ready():
            try:
                return self.js("location.href != 'about:blank' && document.readyState == 'complete'")
            except Failed:
                return False
        wait("loaded page", ready, 30)
