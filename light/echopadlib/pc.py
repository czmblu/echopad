"""EchoPad: pc (diviso da echopad.py l'01/12/2026)."""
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

from . import config, media, sensors


# ---------------------------------------------------------------------------
# Scheda PC (21/11/2026): spegnimento programmato (passa da Echo, cosi' compare il conto alla rovescia sul
# reattore), spegni / riavvia / sospendi / blocca subito, uscita audio, grafico delle temperature dell'ultima ora.
# ---------------------------------------------------------------------------
def audio_sinks():
    if config.WINDOWS:                   # Windows (03/12/2026): Core Audio (winvolume.py)
        try:
            return media.winvolume.outputs()
        except Exception:
            return []
    try:
        data = json.loads(config.run(["pactl", "-f", "json", "list", "sinks"]) or "[]")
    except ValueError:
        data = []
    default = (config.run(["pactl", "get-default-sink"]) or "").strip()
    return [{"name": d.get("name"), "desc": d.get("description") or d.get("name"),
             "default": d.get("name") == default, "bt": str(d.get("name", "")).startswith("bluez")}
            for d in data if d.get("name")]


def set_sink(name):
    if name not in [x["name"] for x in audio_sinks()]:
        raise RuntimeError("Unknown audio output")
    if config.WINDOWS:
        media.winvolume.set_default_output(name)
        media.refresh_volume()
        return "Audio: " + next((x["desc"] for x in audio_sinks() if x["name"] == name), name)
    subprocess.run(["pactl", "set-default-sink", name], timeout=5)
    for line in (config.run(["pactl", "list", "short", "sink-inputs"]) or "").splitlines():
        sid = line.split("\t")[0]
        if sid.isdigit():
            subprocess.run(["pactl", "move-sink-input", sid, name], timeout=5)
    desc = next((x["desc"] for x in audio_sinks() if x["name"] == name), name)
    return "Audio: " + desc


def pc_status():
    with sensors._temps_lock:
        hist = list(sensors._temp_hist)
    step = 30                                     # un punto ogni 30 s
    pts, last = [], 0.0
    for t, c, g, u in hist:
        if t - last >= step - 1:
            pts.append([round(t), c, g, u])
            last = t
    try:
        if config.WINDOWS:
            up = config.winsys.uptime()
        else:
            with open("/proc/uptime") as f:
                up = float(f.read().split()[0])
    except OSError:
        up = None
    vol, muted = media.get_volume()                 # volume generale (03/12/2026, anche per Echo)
    return {"sinks": audio_sinks(), "hist": pts, "uptime": up, "now": time.time(),
            "volume": None if vol is None else round(vol * 100), "muted": bool(muted)}


def pc_command(cmd, arg=None):
    def later(c):
        threading.Timer(2.0, config.launch, (c,)).start()   # il tempo di rispondere alla pagina
    if config.WINDOWS and cmd in ("lock", "suspend", "reboot", "poweroff"):
        w = config.winsys
        if cmd == "lock":
            w.lock()
            return "Screen locked"
        threading.Timer(2.0, {"suspend": w.suspend, "reboot": w.reboot, "poweroff": w.poweroff}[cmd]).start()
        return {"suspend": "Going to sleep…", "reboot": "Restarting…", "poweroff": "Shutting down…"}[cmd]
    if cmd == "lock":
        config.launch(["cinnamon-screensaver-command", "--lock"] if shutil.which("cinnamon-screensaver-command")
               else ["loginctl", "lock-session"])
        return "Screen locked"
    if cmd == "suspend":
        later(["systemctl", "suspend"])
        return "Going to sleep…"
    if cmd == "reboot":
        later(["systemctl", "reboot"])
        return "Restarting…"
    if cmd == "poweroff":
        later(["systemctl", "poweroff"])
        return "Shutting down…"
    if cmd == "sink":
        return set_sink(arg)
    if cmd == "volume":                             # volume generale a N% (POST /api/pc/volume?name=N)
        try:
            v = max(0, min(100, int(float(arg))))
        except (TypeError, ValueError):
            raise RuntimeError("Volume: a number from 0 to 100")
        media.set_volume_abs(v / 100)
        return f"Volume {v}%"
    if cmd == "mute":                               # muto generale (POST /api/pc/mute?name=1|0): lo usa Echo su Windows (19/12/2026)
        on = str(arg) == "1"
        if config.WINDOWS:
            media.winvolume.set_master(mute=on)
        elif config.run(["wpctl", "set-mute", media.SINK, "1" if on else "0"]) is None:
            raise RuntimeError("Cannot change the volume")
        media.refresh_volume()
        return "Muted" if on else "Unmuted"
    raise KeyError(cmd)
