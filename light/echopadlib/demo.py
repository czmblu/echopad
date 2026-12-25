"""EchoPad: demo (diviso da echopad.py l'01/12/2026)."""
import datetime
import hashlib
import json
import os
import math
import re
import random
import secrets
import shutil
import socket
import sys
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import urllib.parse
from urllib.parse import urlparse, parse_qs
import collections

from . import android, app_buttons, config, discord, games, media, notifications, pc, procs, recordings, sensors, server, weather


# ---------------------------------------------------------------------------
# Demo (01/12/2026): EchoPad virtuale, vedi DEMO in cima. Dati finti e comandi senza effetto.
# ---------------------------------------------------------------------------
DEMO_SONGS = [("Neon Harbour", "The Quiet Engines", "Night Shift", 214),
              ("Paper Satellites", "Mira Vale", "Low Orbit", 188),
              ("Static Bloom", "Northwind Radio", "Static Bloom", 241),
              ("Copper Sky", "Lumen & Ash", "Field Notes", 199)]


_demo = {"song": 0, "playing": True, "pos": 37.0, "at": time.time(), "vol": 55, "muted": False,
         "shuffle": False, "repeat": "NONE"}


# comandi che in demo fanno davvero il loro lavoro: cambiano solo file nella cartella temporanea della demo
DEMO_REAL = ("/api/settings", "/api/nav", "/api/apps", "/api/routines/save", "/api/live", "/api/control/autoupdate", "/api/anywhere")


DEMO_REAL_PREFIX = ("/api/module/",)


def _demo_pos():
    d = _demo
    pos = d["pos"] + (time.time() - d["at"] if d["playing"] else 0)
    length = DEMO_SONGS[d["song"]][3]
    if pos >= length:                    # fine del brano: il prossimo
        d.update(song=(d["song"] + 1) % len(DEMO_SONGS), pos=0.0, at=time.time())
        return 0.0
    return pos


def _demo_media():
    title, artist, album, length = DEMO_SONGS[_demo["song"]]
    return {"seekable": True, "status": "playing" if _demo["playing"] else "paused", "artist": artist,
            "title": title, "album": album, "art": "", "position": round(_demo_pos(), 1), "length": length,
            "source": None, "platform": "demo", "label": "Demo player", "caps": ["seek", "shuffle", "repeat"],
            "key": "demo|" + title, "shuffle": _demo["shuffle"], "repeat": _demo["repeat"]}


def _demo_temps():
    t = time.time()
    return {"cpu": round(48 + 6 * math.sin(t / 40)), "gpu": round(41 + 4 * math.sin(t / 55)),
            "use": round(14 + 8 * abs(math.sin(t / 25))), "alerts": []}


def _demo_action(aid):
    d = _demo
    if aid == "play_pause":
        d.update(pos=_demo_pos(), at=time.time(), playing=not d["playing"])
    elif aid in ("music_play", "music_pause"):
        d.update(pos=_demo_pos(), at=time.time(), playing=aid == "music_play")
    elif aid in ("next", "prev"):
        step = 1 if aid == "next" else -1
        d.update(song=(d["song"] + step) % len(DEMO_SONGS), pos=0.0, at=time.time(), playing=True)
    elif aid in ("vol_up", "vol_down"):
        d["vol"] = max(0, min(100, d["vol"] + (5 if aid == "vol_up" else -5)))
    elif aid == "mute":
        d["muted"] = not d["muted"]
    elif aid in app_buttons.APP_CATALOG:
        return "Demo: " + app_buttons.APP_CATALOG[aid][0] + " would open on your PC"
    return None


def demo_post(handler, url):
    """Comandi in demo: True = gia' risposto. Niente esce dalla cartella temporanea della demo."""
    path, q = url.path, parse_qs(url.query)
    if path in DEMO_REAL or path.startswith(DEMO_REAL_PREFIX):
        return False
    if path.startswith("/api/notifications/"):
        what, raw = path.rsplit("/", 1)[-1], q.get("id", [""])[0]
        if what == "seen":
            notifications.notif_seen()
        elif what == "clear":
            notifications.notif_clear(int(raw) if raw.isdigit() else None)
        handler._json(200, {"ok": True})        # "open": nessuna app si apre
        return True
    if path.startswith("/api/action/"):
        msg = _demo_action(path[len("/api/action/"):])
        handler._json(200, {"ok": msg is None, "error": msg, "status": server.status()})
        return True
    if path == "/api/seek":
        try:
            _demo.update(pos=float(q.get("pos", ["0"])[0]), at=time.time())
        except ValueError:
            pass
        handler._json(200, {"ok": True})
        return True
    if path == "/api/music/cmd":
        cmd = q.get("cmd", [""])[0]
        if cmd == "shuffle":
            _demo["shuffle"] = not _demo["shuffle"]
        elif cmd == "repeat":
            _demo["repeat"] = {"NONE": "ALL", "ALL": "ONE"}.get(_demo["repeat"], "NONE")
        elif cmd == "volume":
            try:
                _demo["vol"] = max(0, min(100, int(float(q.get("value", [_demo["vol"]])[0]))))
            except ValueError:
                pass
        elif cmd == "mute":
            _demo["muted"] = not _demo["muted"]
        handler._json(200, {"ok": True})
        return True
    # tutto il resto (OBS, giochi, spegnimento, blocco schermo, routine, registrazioni...): finto
    handler._json(200, {"ok": True, "demo": True})
    return True


# 19/12/2026: anche meteo, Info, PC, processi, giochi e registrazioni sono finti (prima: meteo vuoto e i dati veri
# del PC su cui gira la demo)
def _demo_weather(force=False):
    now = datetime.datetime.now().replace(minute=0, second=0, microsecond=0)
    hours = [now + datetime.timedelta(hours=i) for i in range(25)]
    days = [now.date() + datetime.timedelta(days=i) for i in range(7)]
    t0 = 14 + 4 * math.sin(now.hour / 24 * 2 * math.pi - 2)
    codes = [1, 2, 3, 61, 2, 0, 1]
    return {"ok": True, "city": "Demo City", "age": 60, "error": None,
            "current": {"time": now.isoformat(timespec="minutes"), "interval": 900, "temperature_2m": round(t0, 1),
                        "apparent_temperature": round(t0 - 1.5, 1), "weather_code": 2, "wind_speed_10m": 11.0,
                        "wind_direction_10m": 230, "relative_humidity_2m": 64, "is_day": int(7 <= now.hour < 17),
                        "precipitation": 0.0},
            "hourly": {"time": [h.isoformat(timespec="minutes") for h in hours],
                       "temperature_2m": [round(14 + 4 * math.sin(h.hour / 24 * 2 * math.pi - 2), 1) for h in hours],
                       "weather_code": [2 if 8 <= h.hour < 18 else 1 for h in hours],
                       "precipitation_probability": [10 if h.hour % 6 else 25 for h in hours],
                       "is_day": [int(7 <= h.hour < 17) for h in hours]},
            "daily": {"time": [d.isoformat() for d in days], "weather_code": codes,
                      "temperature_2m_max": [17, 16, 15, 12, 14, 18, 17], "temperature_2m_min": [8, 9, 7, 6, 8, 9, 10],
                      "precipitation_probability_max": [10, 20, 35, 80, 30, 5, 10],
                      "sunrise": [d.isoformat() + "T07:21" for d in days], "sunset": [d.isoformat() + "T16:42" for d in days]}}


_DEMO_START = time.time()
GB = 1024 ** 3


def _demo_info():
    t = _demo_temps()
    return {"pc": {"host": "demo-pc", "os": "Linux (demo)", "kernel": "6.8.0", "uptime": 3 * 3600 + time.time() - _DEMO_START,
                   "load": round(t["use"] / 25, 2), "cpus": 8, "ram": 7 * GB, "ram_total": 16 * GB, "swap": 0,
                   "disk": 312 * GB, "disk_total": 512 * GB, "ip": "192.0.2.10"},
            "slow": {}, "audio": {"bluetooth": False, "output": "Speakers", "volume": _demo["vol"], "muted": _demo["muted"],
                                  "mic": "USB microphone", "mic_muted": False},
            "obs": {"rec": None, "since": 0, "replay": None}, "echo": {"ip": "", "seen": None},
            "ytm": None, "ytm_version": "", "assistant": {"service": "none", "live": "", "voice": None},
            "echopad": {"uptime": round(time.time() - _DEMO_START), "build": server.BUILD, "ver": server.PAGE_VER},
            "now": time.time()}


def _demo_pc():
    now = time.time()
    pts = []
    for i in range(120, 0, -1):                       # l'ultima ora, un punto ogni 30 s
        tt = now - i * 30
        pts.append([round(tt), round(48 + 6 * math.sin(tt / 40)), round(41 + 4 * math.sin(tt / 55)),
                    round(14 + 8 * abs(math.sin(tt / 25)))])
    return {"sinks": [{"name": "demo.speakers", "desc": "Speakers", "default": True, "bt": False},
                      {"name": "demo.headphones", "desc": "Headphones", "default": False, "bt": False}],
            "hist": pts, "uptime": 3 * 3600 + now - _DEMO_START, "now": now, "volume": _demo["vol"], "muted": _demo["muted"]}


def _demo_procs():
    u = _demo_temps()["use"]
    names = [("Browser", .38, 1.9), ("Music player", .18, .4), ("Game", .22, 3.1), ("Chat", .08, .9),
             ("EchoPad", .03, .05), ("Desktop", .05, .3), ("File manager", .02, .1), ("Terminal", .01, .03)]
    return {"procs": [{"name": n, "cpu": round(u * f, 1), "mem": int(m * GB), "n": 1 + i % 3}
                      for i, (n, f, m) in enumerate(names)], "total": 214}


def _demo_games():
    now = int(time.time())
    g = [("demo1", "Star Courier", 41.5, 3600), ("demo2", "Pixel Garden", 12.0, 86400 * 2),
         ("demo3", "Night Racer", 7.2, 86400 * 5), ("demo4", "Deep Blue", 2.1, 86400 * 12)]
    days = [{"day": (datetime.date.today() - datetime.timedelta(days=6 - i)).isoformat(), "sec": s}
            for i, s in enumerate([1800, 0, 3600, 5400, 900, 2700, 1200])]
    return {"games": [{"appid": a, "name": n, "kind": "steam", "sub": "Steam", "hours": h, "last": now - ago,
                       "cover": False, "today": 1200 if i == 0 else 0, "week": [9000, 2400, 0, 0][i]}
                      for i, (a, n, h, ago) in enumerate(g)],
            "playing": None, "days": days, "today": 1200, "week": 11400}


def _demo_recs():
    return {"dir": "Videos", "items": [], "free": 180 * GB, "editors": {"kdenlive": False, "audacity": False}}


def demo_setup():
    """Sostituisce le letture del PC che mostrano cose personali o cambiano da sole con dati finti."""
    weather.weather_data = _demo_weather
    android.info_status = _demo_info
    pc.pc_status = _demo_pc
    procs.proc_usage = _demo_procs
    games.games_list = _demo_games
    recordings.recs_list = _demo_recs
    media.media_status = _demo_media
    media.music_volume = lambda: (_demo["vol"] / 100, _demo["muted"])
    discord.in_discord_call = lambda: False
    sensors.temps_status = _demo_temps
    games.playing_now = lambda: None
    notifications.NOTIF_FILE = os.path.join(config.CONFIG_DIR, "notifications.json")
    media.LYRICS_DIR = os.path.join(config.CONFIG_DIR, "lyrics")
    recordings.THUMB_DIR = os.path.join(config.CONFIG_DIR, "thumbs")
    now = time.time()
    fake = [("discord", "Alex", "are we still playing tonight?", 300),
            ("telegram", "Weekend trip", "Sam: I booked the train tickets", 1500),
            ("steam", "Steam", "A game on your wishlist is on sale", 4200),
            ("thunderbird", "Your order has shipped", "It should arrive on Thursday.", 9000)]
    with notifications._notif_lock:
        notifications._notif["items"] = [{"id": i + 1, "app": a, "title": t, "body": b, "t": now - ago, "seen": i < 2}
                           for i, (a, t, b, ago) in enumerate(reversed(fake))]
        notifications._notif["next"] = len(fake) + 1
