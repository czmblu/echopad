"""EchoPad: discord (diviso da echopad.py l'01/12/2026)."""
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

from . import app_buttons, config, media, windowing


# ---------------------------------------------------------------------------
# Chiamate Discord
# ---------------------------------------------------------------------------
def in_discord_call():
    """In chiamata = Discord sta usando il microfono (dalla memoria, aggiornata a eventi)."""
    with media._audio_lock:
        return media._audio["call"]


def refresh_call():
    call = _read_call()
    with media._audio_lock:
        media._audio["call"] = call


def watch_audio():
    """Un solo 'pactl subscribe' al posto di wpctl e pactl ogni 2 secondi: il sistema
    audio avvisa quando cambia il volume o quando un programma apre il microfono."""
    media.refresh_volume()
    refresh_call()
    while True:
        try:
            # in inglese: col sistema in italiano pactl scrive "Evento «nuovo» su source-output" e le
            # righe qui sotto non venivano mai riconosciute (i pulsanti della chiamata Discord non comparivano)
            proc = subprocess.Popen(["pactl", "subscribe"], stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True,
                                    env=dict(os.environ, LC_ALL="C", LANG="C"))
            for line in proc.stdout:
                if " on sink " in line or " on server" in line:
                    media.refresh_volume()
                elif " on source-output " in line and "'change'" not in line:
                    refresh_call()
        except OSError:
            pass
        time.sleep(5)


def _read_call():
    out = config.run(["pactl", "list", "source-outputs"])
    if not out:
        return False
    return re.search(r'application\.process\.binary = "discord"', out, re.I) is not None


def focus_discord():
    if config.WINDOWS:
        hwnd = windowing._win_find("discord")
        if not hwnd:
            raise RuntimeError("Discord window not found")
        config.winsys.activate(hwnd)
        return
    if not shutil.which("wmctrl"):
        raise RuntimeError("wmctrl missing: sudo apt install wmctrl")
    wid = windowing.find_window({"class": "discord"})
    if not wid:
        raise RuntimeError("Discord window not found")
    windowing.activate_window(wid)


_ralt = []


def right_alt_keysym():
    """Il nome del tasto Alt destro (tasto fisico 108) secondo la tastiera in uso."""
    if not _ralt:
        out = config.run(["xmodmap", "-pke"]) or ""
        m = re.search(r"^keycode\s+108\s*=\s*(\S+)", out, re.M)
        _ralt.append(m.group(1) if m else "ISO_Level3_Shift")
    return _ralt[0]


def discord_action(name):
    if name not in app_buttons.DISCORD_KEYS:
        raise RuntimeError("Set the Discord shortcut in config.json (discord_keys)")
    combo, needs_focus = app_buttons.DISCORD_KEYS[name]
    if combo is None:
        focus_discord()
        return
    if config.WINDOWS:            # "ctrl+shift+m" -> SendInput; RALT = AltGr
        names = ["altgr" if k.upper() == "RALT" else k for k in combo.split("+")]
        if needs_focus:
            focus_discord()
            time.sleep(0.2)
        config.winsys.keys(*names)
        return
    if not shutil.which("xdotool"):
        raise RuntimeError("xdotool missing: sudo apt install xdotool")
    combo = combo.replace("RALT", right_alt_keysym())
    if not needs_focus:
        sent = config.run(["xdotool", "key", "--clearmodifiers", combo])
    else:
        previous = config.run(["xdotool", "getactivewindow"])  # finestra in cui eri
        focus_discord()
        time.sleep(0.2)  # lascia a Discord il tempo di prendere il focus
        sent = config.run(["xdotool", "key", "--clearmodifiers", combo])
        time.sleep(0.1)
        if previous:
            config.run(["xdotool", "windowactivate", previous])  # torna dov'eri
    if sent is None:
        raise RuntimeError("Shortcut not sent")
