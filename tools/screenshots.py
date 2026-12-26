#!/usr/bin/env python3
"""Takes the screenshots of the README and the site, always with made-up data.

It opens the virtual EchoPad (ECHOPAD_DEMO=1, its own port, offline) in headless Chromium, answers a few requests
of the page with the invented data below, and saves one picture per screen. Nothing of this PC ends up in them.

    python3 tools/screenshots.py [folder] [name...]      # default: docs/img, every screen

Needs Chromium or Chrome and ffmpeg (to make the pictures smaller).
"""
import base64
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

import check_page as cp

HERE = os.path.dirname(os.path.abspath(__file__))
PORT, DEBUG, STATIC = 8795, 9295, 8794

# Runs in the page before its own code.
FAKE = r"""
(function () {
  var SHOT = (location.search.match(/[?&]shot=(\w+)/) || [])[1];
  var now = Math.floor(Date.now() / 1000), pad = function (n) { return (n < 10 ? "0" : "") + n; };
  function iso(d, h) { return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + (h == null ? "" : "T" + pad(h) + ":00"); }
  var d0 = new Date(), days = [0, 1, 2, 3, 4, 5, 6].map(function (i) { var d = new Date(d0); d.setDate(d.getDate() + i); return d; });
  var hours = []; for (var i = 0; i < 25; i++) { var h = new Date(d0.getTime() + i * 3600e3); hours.push(h); }
  var W = { ok: true, city: "London", age: 60, error: null,
    current: { time: iso(d0, d0.getHours()), temperature_2m: 17.2, apparent_temperature: 16.4, weather_code: 2, wind_speed_10m: 12.4,
               wind_direction_10m: 240, relative_humidity_2m: 58, is_day: 1, precipitation: 0 },
    hourly: { time: hours.map(function (h) { return iso(h, h.getHours()); }),
              temperature_2m: hours.map(function (h, i) { return 15 + 4 * Math.cos(i / 4); }),
              weather_code: hours.map(function (h, i) { return [2, 2, 1, 3, 61, 61, 3, 2, 0, 0][i % 10]; }),
              precipitation_probability: hours.map(function (h, i) { return [0, 0, 5, 10, 55, 60, 20, 0, 0, 0][i % 10]; }),
              is_day: hours.map(function (h) { return h.getHours() > 6 && h.getHours() < 20 ? 1 : 0; }) },
    daily: { time: days.map(function (d) { return iso(d); }), weather_code: [2, 61, 3, 0, 1, 80, 2],
             temperature_2m_max: [18, 16, 17, 21, 22, 18, 19], temperature_2m_min: [10, 11, 9, 10, 12, 12, 11],
             precipitation_probability_max: [10, 70, 15, 0, 0, 55, 10],
             sunrise: days.map(function (d) { return iso(d, 6).replace(":00", ":41"); }),
             sunset: days.map(function (d) { return iso(d, 19).replace(":00", ":24"); }) } };
  var OBS = { connected: true, rec: true, since: now - 754, paused: false, replay: true, scene: "Game",
    scenes: ["Game", "Desktop", "Just chatting", "Be right back"], clip: null, now: now,
    stats: { fps: 60, cpu: 1.1, disk: 412000, dropped: 3, drop_pct: 0.01, drop_rec: true },
    settings: { fps: 60, res: "2560×1440", encoder: "obs_nvenc_h264_tex", nvenc: true, rate: "CQ", bitrate: 20000, cqp: 18, preset: "p5" } };
  var LY = { status: "synced", source: "demo", key: "demo|Neon Harbour", lines: [[4, "Lights come on along the water"], [12, "Every window hums a tune"],
    [21, "We were counting paper lanterns"], [30, "Underneath a neon moon"], [39, "Stay until the engines quiet"], [48, "Stay until the tide is in"],
    [57, "All the boats are slowly turning"], [66, "And the harbour lets us in"], [75, "Night shift, night shift"], [84, "Nobody is going home"]] };
  // Echo, the assistant of the full version
  var ASK = [["what's the weather tomorrow", "Rain, sixteen degrees. Your plants are thrilled."], ["how hot is the CPU", "Fifty-four degrees. Warm, not worrying."],
    ["set a timer for ten minutes", "Ten minutes. I'll make a noise about it."]];
  var ECHO = function () { var t = Date.now() / 1000; return { now: t, alive: t, history: ASK.map(function (a) { return { heard: a[0], reply: a[1] }; }),
    timers: [{ id: 1, name: "", end: now + 512, dur: 600 }], alarms: [], reminders: [], events: [] }; };
  var COVER = "data:image/svg+xml," + encodeURIComponent("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><defs><linearGradient id='a' x2='0' y2='1'>" +
    "<stop stop-color='#24184f'/><stop offset='.6' stop-color='#c2488f'/><stop offset='1' stop-color='#ffb36b'/></linearGradient></defs><path fill='url(#a)' d='M0 0h100v100H0z'/>" +
    "<circle cx='50' cy='52' r='21' fill='#ffe3b0'/><path fill='#120c2b' d='M0 64h100v36H0zM14 64V46h9v18zm13 0V38h7v26zm40 0V42h10v22zm14 0V50h7v14z'/>" +
    "<path stroke='#ffb36b' stroke-width='1.6' d='M33 70h34M38 76h24M30 83h40M41 90h18'/></svg>");
  var G = [["Starfall Drifter", 148.2], ["Tiny Railways", 61.5], ["Hollow Orchard", 38.9], ["Moss & Lantern", 22.4], ["Byte Runner 2", 12.1], ["Deep Signal", 7.3]];
  var GAMES = { games: G.map(function (g, i) { return { appid: String(i + 1), name: g[0], hours: g[1], last: now - 86400 * i - 4000, cover: false, today: i ? 0 : 4260, week: [31000, 9000, 5200][i] || 0 }; }),
    playing: null, days: days.map(function (d, i) { var x = new Date(d0); x.setDate(x.getDate() - 6 + i); return { day: iso(x), sec: [5400, 0, 7900, 3600, 10800, 12900, 4260][i] }; }), today: 4260, week: 44860 };
  var fix = { "/api/weather": function () { return W; }, "/api/obs": function () { return OBS; }, "/api/music/lyrics": function () { return LY; },
    "/api/assistant": SHOT === "echo" || SHOT === "hub" ? ECHO : null, "/api/games": function () { return GAMES; } };
  // EchoPad Control and the phone page of Security: every answer is made up, nothing is asked to the server
  Object.defineProperty(navigator, "language", { get: function () { return "en-GB"; } });
  var t2 = function (min) { var d = new Date(d0.getTime() - min * 60e3); return pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds()); };
  var CONTROL = { version: "0.1.0", port: 8765, offline: false, demo: false, wayland: false, windows: false, local: true, now: now, journal: true,
    assistant: { service: "active", active: true, answers: true, ago: 2, mic: true, "private": true, night: false, quiet: false, dnd: false },
    clients: [{ ip: "192.168.1.40", ago: 1, kind: "app", app: "0.4.2", echo: true, speaker: true }, { ip: "192.168.1.52", ago: 3, kind: "iphone", control: true }],
    adb: { ip: "192.168.1.40", ok: true, link: "usb", new_usb: [] }, control_only: false, attempts: ["confirmed (0.97)"],
    modules: { notif: true, music: true, timers: true, weather: true, info: true, obs: true, games: true, pc: true, routines: true, recs: true, agenda: true, assistant: "active" },
    log: [{ t: t2(31), who: "●", text: "EchoPad Control opened" }, { t: t2(12), who: "you", text: "what's the weather tomorrow" }, { t: t2(12), who: "echo", text: ASK[0][1] },
          { t: t2(4), who: "you", text: "set a timer for ten minutes" }, { t: t2(4), who: "echo", text: ASK[2][1] }] };
  var ROOM = "<svg xmlns='http://www.w3.org/2000/svg' width='1024' height='768' viewBox='0 0 1024 768'><defs><linearGradient id='w' x2='0' y2='1'><stop stop-color='#8d97a8'/><stop offset='1' stop-color='#6b7486'/></linearGradient>" +
    "<linearGradient id='s' x2='0' y2='1'><stop stop-color='#ffd9a0'/><stop offset='1' stop-color='#f0957a'/></linearGradient></defs><path fill='url(#w)' d='M0 0h1024v560H0z'/><path fill='#4a4350' d='M0 560h1024v208H0z'/>" +
    "<path fill='#e9edf3' d='M90 90h300v250H90z'/><path fill='url(#s)' d='M104 104h130v222H104zM246 104h130v222H246z'/><path fill='#3b3342' d='M560 420h380v24H560zM585 444h18v170h-18zM897 444h18v170h-18z'/>" +
    "<path fill='#1b1e2b' d='M640 250h220v140H640zM735 390h30v30h-30z'/><path fill='#6f8cff' opacity='.75' d='M652 262h196v116H652z'/><path fill='#7a4b3a' d='M470 500h52l-8 70h-36z'/>" +
    "<path fill='#4d8a5b' d='M496 505c-60-40-50-120-20-150 0 50 20 70 20 150zm0 0c60-30 60-100 30-140 0 50-26 80-30 140zm0 0c-10-70-6-130 4-170 12 60 6 110-4 170z'/>" +
    "<path fill='#59506a' d='M60 640c120-40 420-40 560 0l-40 70H100z'/><path fill='#2b2f3d' d='M205 590c-6-60 20-86 70-86s88 30 84 88l10 40h-22l-14-34h-90l-16 34h-24z'/><circle cx='352' cy='500' r='34' fill='#2b2f3d'/>" +
    "<path fill='#2b2f3d' d='M326 480l2-34 22 18zM358 466l22-18 4 34zM206 590c-40-10-50-60-20-84l10 8c-18 18-8 48 16 56z'/></svg>";
  var day = iso(d0).replace(/-/g, "");
  var SEC = { armed: true, locked: true, password: true, manual: false, exit: 30, lang: "en", open: true, recording: false, wait: 0, sens: 3, pre: 0, mirror: 0, upside: 0, rotate: -1,
    motion: 0.1, light: 120, ver: "0.4.2", fps: 30, need: 1, moved: 240, temp: 52, cpu: 9, ram: 310, video: "1024x768", clips: 2, used: 12, max: 1500, free: 4200, alerts: 1, pause: 5, topic: "", sent: "", problem: "" };
  if (SHOT === "control" || SHOT === "security") {
    try { localStorage.setItem("echopad.controltip", "1"); } catch (e) {}
    window.fetch = function (u) {
      var path = String(u).split("?")[0], r = path === "/api/control/state" ? CONTROL : path === "/api/state" ? SEC
        : path === "/api/clips" ? [{ f: day + "-084512_8.mp4", s: 8, kb: 2150 }, { f: day + "-081903_12.mp4", s: 12, kb: 3310 }] : { ok: true };
      if (path === "/live.jpg") return new Promise(function (ok) { setTimeout(function () { ok(new Response(ROOM, { headers: { "Content-Type": "image/svg+xml", "X-Frame": "1" } })); }, 300); });
      return Promise.resolve(new Response(JSON.stringify(r), { headers: { "Content-Type": "application/json" } }));
    };
    addEventListener("load", function () {         // the small pictures of the clips
      new MutationObserver(function () {
        document.querySelectorAll("img[src^='/clip/']").forEach(function (i) { i.src = "data:image/svg+xml," + encodeURIComponent(ROOM); });
      }).observe(document.body, { childList: true, subtree: true });
    });
    return;
  }
  var THEME = (location.search.match(/[?&]theme=(\w+)/) || [])[1];
  var real = window.fetch;
  window.fetch = function (u, o) {
    var path = String(u && u.url || u).split("?")[0].replace(location.origin, "");
    if (fix[path]) return Promise.resolve(new Response(JSON.stringify(fix[path]()), { headers: { "Content-Type": "application/json" } }));
    return real.apply(this, arguments).then(function (r) {
      if (path !== "/api/status") return r;
      return r.json().then(function (s) {
        s.demo = false; s.obs = SHOT === "obs"; s.media.caps.push("lyrics"); s.media.art = COVER;
        s.build = "0.1.0"; s.settings.ui.hidden = ["desk"]; if (THEME) s.settings.ui.theme = THEME;
        if (fix["/api/assistant"]) { s.assistant_installed = true; s.modules.assistant = "active"; }
        s.obsx = { since: now - 754, replay: true, paused: false };
        s.temps = { cpu: 54, gpu: 47, use: 12, alerts: [] };
        return new Response(JSON.stringify(s), { headers: { "Content-Type": "application/json" } });
      });
    });
  };
  // the ring follows a made-up song
  var C = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
  window.EventSource = function () {
    var me = this, n = 0;
    this.t = setInterval(function () {
      n++;
      var s = "", b = n % 15 < 3 ? 1 : 0.55;
      for (var i = 0; i < 48; i++) {
        var v = (0.75 - i / 80) * (0.55 + 0.45 * Math.sin(i * 0.9 + n / 7) * Math.sin(i * 0.37 - n / 11)) * (i < 10 ? b : 0.85);
        s += C.charAt(Math.max(0, Math.min(63, Math.round(v * 63))));
      }
      if (me.onmessage) me.onmessage({ data: s + (n % 15 === 0 ? "7" : "0") + "120" });
    }, 33);
    this.close = function () { clearInterval(this.t); };
  };
})();
"""

# name of the picture: screen
SHOTS = {"hub": "hub", "music": "music", "echo": "assistant", "weather": "weather", "obs": "obs", "notifications": "notif"}
THEMES = ["arc", "cobalt", "orange", "silver"]


OPEN = """
  window.ECHOPAD_SHOT = function (m) {
    if (ui.mode === "rest") ignite();
    if (m !== "hub") setTimeout(function () { setMode(m); }, 2600);
  };
"""

# Pictures made of several screens: the four themes, and the pages for the phone in a simple frame.
GRID = """<body style="margin:0;background:#060810;display:grid;grid-template-columns:1fr 1fr;gap:12px;padding:12px;width:764px">%s</body>"""
PHONES = """<body style="margin:0;background:radial-gradient(circle at 50%% 40%%,#18204a,#060810 75%%);display:flex;justify-content:center;gap:56px;padding:28px 0;width:900px">%s</body>"""
PHONE = '<img style="width:300px;border-radius:34px;border:7px solid #23283a;box-shadow:0 12px 40px #000a" src="%s">'


class Static(http.server.SimpleHTTPRequestHandler):
    """The phone page of the Security tab, which normally the Android app serves."""
    def __init__(self, *a):
        super().__init__(*a, directory=os.path.join(HERE, "..", "android", "assets", "security"))

    def log_message(self, *a):
        pass


def main():
    out = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "docs", "img"))
    only = sys.argv[2:]
    os.makedirs(out, exist_ok=True)
    home, profile = tempfile.mkdtemp(prefix="echopad-shots-"), tempfile.mkdtemp(prefix="echopad-shots-chrome-")
    with open(os.path.join(home, "config.json"), "w") as f:
        json.dump({"offline": True}, f)
    with open(os.path.join(home, "settings.json"), "w") as f:
        json.dump({"theme": "cobalt", "viz": "on", "vizStyle": "bars", "vizColor": "prism"}, f)
    env = dict(os.environ, ECHOPAD_HOME=home, ECHOPAD_PORT=str(PORT), ECHOPAD_NO_OPEN="1", ECHOPAD_DEMO="1")
    # a copy of EchoPad whose page also lets this script open a screen
    copy = os.path.join(home, "app")
    shutil.copytree(os.path.join(HERE, "..", "light"), copy)
    with open(os.path.join(copy, "echopadlib", "web", "js", "28-selftest.js"), "a", encoding="utf-8") as f:
        f.write(OPEN)
    server = subprocess.Popen([sys.executable, os.path.join(copy, "echopad.py")], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    chrome = None
    try:
        if not cp.wait_port(PORT, 20):
            sys.exit("EchoPad didn't start")
        token = open(os.path.join(home, "token")).read().strip()
        chrome = subprocess.Popen([cp.find_chromium(), "--headless=new", f"--remote-debugging-port={DEBUG}",
                                   f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check", "--disable-gpu",
                                   "--hide-scrollbars", "--mute-audio", "--host-resolver-rules=MAP phone.test 127.0.0.1",
                                   "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cp.wait_port(DEBUG, 30)
        time.sleep(1)
        page = [p for p in json.load(urllib.request.urlopen(f"http://127.0.0.1:{DEBUG}/json")) if p["type"] == "page"][0]
        ws = cp.WebSocket(page["webSocketDebuggerUrl"])

        def call(method, **params):
            ws.send(method, **params)
            while True:
                m = ws.recv(30)
                if m.get("id") == ws.next_id:
                    if "error" in m:
                        sys.exit(f"{method}: {m['error']}")
                    return m["result"]

        def js(code):
            r = call("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True)
            if "exceptionDetails" in r:
                print("  js:", r["exceptionDetails"].get("exception", {}).get("description"))
            return r["result"].get("value")

        def size(width, height, scale=2):
            call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=scale, mobile=False)

        def shoot():
            return base64.b64decode(call("Page.captureScreenshot", format="png")["data"])

        def save(name, png):
            png_file, jpg = os.path.join(home, name + ".png"), os.path.join(out, name + ".jpg")
            with open(png_file, "wb") as f:
                f.write(png)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", png_file, "-q:v", "2", jpg], check=True)
            print(name, os.path.getsize(jpg) // 1024, "KB")

        def panel(shot, mode, extra=""):
            size(788, 394)                       # an Echo Show's page, at twice the pixels
            call("Page.navigate", url=f"http://127.0.0.1:{PORT}/?k={token}&shot={shot}{extra}")
            time.sleep(2.5)
            js(f"ECHOPAD_SHOT({mode!r})")
            time.sleep(6)
            return shoot()

        def page(url, width, height):
            size(width, height)
            call("Page.navigate", url=url)
            time.sleep(4)
            return shoot()

        def compose(name, html, pngs, width, height, item):
            size(width, height)
            call("Page.navigate", url="about:blank")
            time.sleep(0.5)
            html = html % "".join(item % ("data:image/png;base64," + base64.b64encode(p).decode()) for p in pngs)
            js(f"document.documentElement.innerHTML = {json.dumps(html)}; "
               "Promise.all([...document.images].map(i => i.decode())).then(() => 1)")
            time.sleep(0.5)
            save(name, shoot())

        def wanted(name):
            return not only or name in only

        call("Page.enable")
        call("Page.addScriptToEvaluateOnNewDocument", source=FAKE)
        for name, mode in SHOTS.items():
            if wanted(name):
                save(name, panel(name, mode))
        if wanted("themes"):
            compose("themes", GRID, [panel("hub", "hub", "&theme=" + t) for t in THEMES], 788, 406,
                    '<img style="width:100%%;border-radius:8px;display:block" src="%s">')
        if wanted("control"):                    # the window on the PC
            save("control", page(f"http://127.0.0.1:{PORT}/control?k={token}&shot=control", 900, 575))
        if wanted("phones"):                     # Control and Security on a phone
            static = http.server.ThreadingHTTPServer(("127.0.0.1", STATIC), Static)
            threading.Thread(target=static.serve_forever, daemon=True).start()
            compose("phones", PHONES, [page(f"http://phone.test:{PORT}/control?k={token}&shot=control", 390, 800),
                                       page(f"http://127.0.0.1:{STATIC}/index.html?shot=security", 390, 800)], 900, 700, PHONE)
    finally:
        for p in (chrome, server):
            if p:
                p.terminate()
                p.wait(10)
        shutil.rmtree(home, ignore_errors=True)
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    main()
