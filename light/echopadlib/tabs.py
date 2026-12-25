"""EchoPad: tabs (diviso da echopad.py l'01/12/2026)."""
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

from . import config, echo_service


# ---------------------------------------------------------------------------
# Accensione delle schede dall'hub (pulsante ⏻ accanto a ogni scheda)
#   assistant: avvia / ferma il servizio utente echo-voice (systemctl --user)
#   pad:    blocca il pannello di EchoPad (app, musica, volume); il server resta acceso,
#           altrimenti si spegnerebbe anche lo schermo dell'Echo
# Lo stato resta salvato in ~/.config/echopad/modules.json.
# ---------------------------------------------------------------------------
MODULES_FILE = os.path.join(config.CONFIG_DIR, "modules.json")


MODULES = ("pad", "notif", "music", "timers", "weather", "info", "obs", "games", "pc", "routines", "play",
           "recs", "agenda", "desk")


_svc = {"at": 0.0, "state": "unknown"}


def _load_modules():
    try:
        with open(MODULES_FILE) as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    return {m: bool(data.get(m, True)) for m in MODULES}


_mods = _load_modules()


def assistant_service(fresh=False):
    """Stato del servizio di Echo: active, activating, deactivating, inactive, failed... (echo_service.py)"""
    if _svc["state"] in ("activating", "deactivating") and time.monotonic() - _svc["at"] < 4 and not fresh:
        return _svc["state"]                 # appena acceso/spento dall'hub: il tempo di farlo
    return echo_service.status(fresh)


def modules_status():
    mods = dict(_mods)
    mods["assistant"] = assistant_service()
    return mods


def toggle_module(name):
    if name == "assistant":
        on = assistant_service(fresh=True) in ("active", "activating")
        # in un thread: fermare Echo richiede qualche secondo e la risposta non deve aspettare
        threading.Thread(target=echo_service.stop if on else echo_service.start, daemon=True).start()
        _svc.update(at=time.monotonic(), state="deactivating" if on else "activating")
    elif name in MODULES:
        _mods[name] = not _mods[name]
        os.makedirs(config.CONFIG_DIR, exist_ok=True)
        with open(MODULES_FILE, "w") as f:
            json.dump(_mods, f)
    else:
        raise KeyError(name)
    return modules_status()
