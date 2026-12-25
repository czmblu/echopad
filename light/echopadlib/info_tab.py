"""EchoPad: info_tab (diviso da echopad.py l'01/12/2026)."""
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

from . import android, config, pairing, speech


# ---------------------------------------------------------------------------
# Scheda Info: tutti i parametri in un posto. Quelli veloci si leggono a ogni richiesta, quelli lenti
# (nvidia-smi, ping, batterie, ADB dell'Echo) in un thread ogni 10 s (l'Echo ogni 30 s), e solo mentre
# qualcuno guarda la scheda (richieste negli ultimi 60 s).
# ---------------------------------------------------------------------------
_echo_seen = {"ip": None, "at": 0.0}       # ultima richiesta della pagina dell'Echo


_info = {"slow": {}, "echo": {}, "asked": 0.0, "thread": None}


_START = time.time()


_clients = {}            # ip -> {"at", "kind", "app"}: i dispositivi che hanno aperto il pannello (EchoPad Control)


def note_client(ip, ua="", control=False):
    if not (ip.startswith("127.") or ip == "::1"):
        if not control:
            _echo_seen.update(ip=ip, at=time.time())
        m = re.search(r"EchoPadApp/([\d.]+)", ua or "")
        kind = "app" if m else "iphone" if re.search(r"iPhone|iPad", ua or "") else "browser"
        _clients[ip] = {"at": time.time(), "kind": kind, "app": m.group(1) if m else None,
                        "control": control, "away": pairing.is_vpn(ip)}
    android.note_app(ip, ua)


def clients_list():
    """Dispositivi visti negli ultimi 10 minuti (EchoPad Control, 30/11/2026)."""
    now = time.time()
    out = []
    for ip, c in list(_clients.items()):
        if now - c["at"] > 600:
            continue
        out.append(dict(c, ip=ip, ago=round(now - c["at"]), speaker=speech.is_speaker(ip),
                        echo=bool(config.CFG["echo_ip"]) and ip == config.CFG["echo_ip"]))
    return sorted(out, key=lambda c: c["ago"])
