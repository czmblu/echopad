#!/usr/bin/env python3
"""Automatic page check: a broken panel page must never reach a device.

It starts a throwaway copy of EchoPad (temporary config, its own port, offline mode so nothing goes to the
internet), opens the panel in headless Chromium with ?selftest=1 (the page walks through every screen by
itself), and collects JavaScript errors and uncaught exceptions over the Chrome DevTools protocol.

    python3 tools/check_page.py [--demo] [path/to/echopad.py]   # default: light/echopad.py next to this folder
                                                                # --demo: the virtual EchoPad (ECHOPAD_DEMO=1)

Exit code 0 = the page is fine, 1 = errors (listed), 2 = the check could not run (no Chromium...).
Only the standard library is used.
"""
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER_PORT = 8797
DEBUG_PORT = 9297
TIMEOUT = 90


def free(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def wait_port(port, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if not free(port):
            return True
        time.sleep(0.2)
    return False


class WebSocket:
    """Just enough of a WebSocket client for the DevTools protocol (text frames, no extensions)."""

    def __init__(self, url):
        host, path = url[len("ws://"):].split("/", 1)
        h, p = host.split(":")
        self.sock = socket.create_connection((h, int(p)), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET /{path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            head += self.sock.recv(1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise ConnectionError(head.decode(errors="replace"))
        self.next_id = 0

    def _recv_exact(self, n):
        data = b""
        while len(data) < n:
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                raise ConnectionError("closed")
            data += chunk
        return data

    def send(self, method, **params):
        self.next_id += 1
        payload = json.dumps({"id": self.next_id, "method": method, "params": params}).encode()
        mask = os.urandom(4)
        n = len(payload)
        head = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n)
                                if n < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", n))
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def recv(self, timeout):
        self.sock.settimeout(timeout)
        msg = b""
        while True:
            b1, b2 = self._recv_exact(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._recv_exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._recv_exact(8))[0]
            data = self._recv_exact(n)
            if b1 & 0x0F in (0x1, 0x0):
                msg += data
                if b1 & 0x80:
                    return json.loads(msg)
            # ping/pong/close: ignored


def find_chromium():
    names = ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable")
    if os.environ.get("CI"):                       # GitHub's runners ship Google Chrome
        names = names[2:] + names[:2]
    for name in names:
        path = shutil.which(name)
        if path:
            return path
    return None


def main():
    args = [a for a in sys.argv[1:] if a != "--demo"]
    demo = "--demo" in sys.argv[1:]
    script = os.path.abspath(args[0] if args else os.path.join(HERE, "..", "light", "echopad.py"))
    browser = find_chromium()
    if not browser:
        print("check_page: no Chromium or Chrome found, can't check the page")
        return 2
    if not free(SERVER_PORT) or not free(DEBUG_PORT):
        print(f"check_page: port {SERVER_PORT} or {DEBUG_PORT} is busy")
        return 2
    home = tempfile.mkdtemp(prefix="echopad-check-")
    profile = tempfile.mkdtemp(prefix="echopad-check-chrome-")
    with open(os.path.join(home, "config.json"), "w") as f:
        json.dump({"offline": True}, f)            # nothing goes to the internet during the check
    env = dict(os.environ, ECHOPAD_HOME=home, ECHOPAD_PORT=str(SERVER_PORT), ECHOPAD_NO_OPEN="1")
    # isolated: the copy never reads or controls this PC's players, volume, notifications or apps
    # (before 01/12/2026 every check restarted the video playing in Firefox), and its buttons do nothing
    env["ECHOPAD_DEMO" if demo else "ECHOPAD_TEST"] = "1"
    server = subprocess.Popen([sys.executable, script], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    chrome = None
    errors, warnings, result = [], [], None
    try:
        if not wait_port(SERVER_PORT, 20):
            print("check_page: EchoPad didn't start:")
            print(server.stderr.read().decode(errors="replace")[-2000:] if server.poll() is not None else "(no answer)")
            return 1
        token = open(os.path.join(home, "token")).read().strip()
        # on CI servers (Ubuntu 24.04 blocks the sandbox for unprivileged users) Chrome needs --no-sandbox;
        # on your own PC the sandbox stays on
        extra = ["--no-sandbox"] if os.environ.get("CI") else []
        chrome = subprocess.Popen([browser, *extra, "--headless=new", f"--remote-debugging-port={DEBUG_PORT}",
                                   f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                                   "--disable-gpu", "--host-resolver-rules=MAP phone.test 127.0.0.1", "--window-size=788,394", "--autoplay-policy=no-user-gesture-required",
                                   "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_port(DEBUG_PORT, 30):
            print(f"check_page: {browser} didn't start")
            return 2
        pages = []
        for _ in range(50):
            try:
                pages = [p for p in json.load(urllib.request.urlopen(f"http://127.0.0.1:{DEBUG_PORT}/json", timeout=2))
                         if p.get("type") == "page"]
            except OSError:
                pages = []
            if pages:
                break
            time.sleep(0.2)
        ws = WebSocket(pages[0]["webSocketDebuggerUrl"])
        ws.send("Runtime.enable")
        ws.send("Log.enable")
        ws.send("Page.navigate", url=f"http://127.0.0.1:{SERVER_PORT}/?k={token}&selftest=1")
        end = time.time() + TIMEOUT
        while time.time() < end and result is None:
            try:
                m = ws.recv(timeout=max(0.5, end - time.time()))
            except socket.timeout:
                break
            method, p = m.get("method"), m.get("params", {})
            if method == "Runtime.exceptionThrown":
                d = p.get("exceptionDetails", {})
                desc = (d.get("exception") or {}).get("description") or d.get("text")
                errors.append(f"exception: {desc} (line {d.get('lineNumber')})")
            elif method == "Runtime.consoleAPICalled":
                text = " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", []))
                if text.startswith("ECHOPAD_SELFTEST"):
                    result = text
                elif p.get("type") == "error":
                    errors.append("console.error: " + text)
            elif method == "Log.entryAdded":
                e = p.get("entry", {})
                if e.get("level") == "error":
                    (warnings if e.get("source") == "network" else errors).append(f"{e.get('source')}: {e.get('text')}")
        # then the panel inside the phones' frame, and EchoPad Control as on the PC and as on a phone (any other host
        # name): a few seconds of polling, no JavaScript errors either
        for name, host, path in (("phone panel", "phone.test", "/?phone=1&"), ("control page", "127.0.0.1", "/control?"),
                                 ("control page on a phone", "phone.test", "/control?")) if result is not None else ():
            ws.send("Page.navigate", url=f"http://{host}:{SERVER_PORT}{path}k={token}")
            end = time.time() + 6
            while time.time() < end:
                try:
                    m = ws.recv(timeout=max(0.5, end - time.time()))
                except socket.timeout:
                    break
                method, p = m.get("method"), m.get("params", {})
                if method == "Runtime.exceptionThrown":
                    d = p.get("exceptionDetails", {})
                    errors.append(name + ": " + str((d.get("exception") or {}).get("description") or d.get("text")))
                elif method == "Runtime.consoleAPICalled" and p.get("type") == "error":
                    errors.append(name + " console.error: " + " ".join(str(a.get("value", "")) for a in p.get("args", [])))
    finally:
        for proc in (chrome, server):
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        shutil.rmtree(home, ignore_errors=True)
        shutil.rmtree(profile, ignore_errors=True)

    for w in warnings:
        print("  warning:", w)
    if result is None:
        errors.append("the self-test never finished (the page script didn't run to the end)")
    elif not result.startswith("ECHOPAD_SELFTEST ok"):
        errors.append(result)
    if errors:
        print("check_page: FAILED")
        for e in errors:
            print("  -", e)
        return 1
    print("check_page: OK,", result.replace("ECHOPAD_SELFTEST ", ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
