"""EchoPad: night_mode (diviso da echopad.py l'01/12/2026)."""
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

from . import adbdev, config, info_tab, settings, speech


# ---------------------------------------------------------------------------
# Echo di notte (21/11/2026): nelle ore scelte nelle impostazioni la luminosita' dell'Echo scende (ADB) e la
# pagina mostra un orologio scuro dopo qualche minuto senza tocchi. Alla fine della notte torna com'era.
# ---------------------------------------------------------------------------
ECHO_DAY_BRI_FILE = os.path.join(config.CONFIG_DIR, "echo_day_brightness")


def _in_night(cfg, now=None):
    now = now or time.localtime()
    cur = now.tm_hour * 60 + now.tm_min
    a = int(cfg["nightFrom"][:2]) * 60 + int(cfg["nightFrom"][3:])
    b = int(cfg["nightTo"][:2]) * 60 + int(cfg["nightTo"][3:])
    return (a <= cur < b) if a < b else (cur >= a or cur < b)


def _echo_adb(*args):
    ip = config.CFG["echo_ip"] or info_tab._echo_seen["ip"]
    r = adbdev.run(ip, "shell", *args)
    return r.stdout.strip() if r is not None and r.returncode == 0 else None


def watch_night():
    while True:
        try:
            cfg = settings._ui["cfg"]
            night = cfg.get("nightOn") and _in_night(cfg) and config.CFG["echo_adb"]
            dimmed = os.path.exists(ECHO_DAY_BRI_FILE)
            if night and not dimmed and shutil.which("adb"):
                cur = _echo_adb("settings", "get", "system", "screen_brightness")
                mode = _echo_adb("settings", "get", "system", "screen_brightness_mode")
                if cur and cur.isdigit():
                    with open(ECHO_DAY_BRI_FILE, "w") as f:
                        json.dump({"bri": cur, "mode": mode or "0"}, f)
                    _echo_adb("settings", "put", "system", "screen_brightness_mode", "0")
                    _echo_adb("settings", "put", "system", "screen_brightness",
                              str(max(1, round(cfg.get("nightBri", 3) * 255 / 100))))
            elif not night and dimmed and shutil.which("adb"):
                with open(ECHO_DAY_BRI_FILE) as f:
                    day = json.load(f)
                if _echo_adb("settings", "put", "system", "screen_brightness", str(day["bri"])) is not None:
                    _echo_adb("settings", "put", "system", "screen_brightness_mode", str(day.get("mode", "0")))
                    os.remove(ECHO_DAY_BRI_FILE)
        except Exception as e:
            print("notte:", e)
        time.sleep(60)
