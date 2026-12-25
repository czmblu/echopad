"""EchoPad: speech (diviso da echopad.py l'01/12/2026)."""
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

from . import adbdev, config, sensors


# ---------------------------------------------------------------------------
# Voce: un programma sul PC (Echo) manda un audio, l'Echo lo riproduce
# ---------------------------------------------------------------------------
# id che partono dall'ora attuale: se EchoPad si riavvia, la pagina dell'Echo (rimasta aperta)
# vede numeri piu' alti e non perde gli audio nuovi
SPEECH = {"id": int(time.time() * 1000), "items": {}}   # id -> (audio, tipo); tiene solo gli ultimi


SPEECH_KEEP = 8


SPEECH_LOCK = threading.Lock()


SPEECH_NEW = threading.Condition(SPEECH_LOCK)    # sveglia chi aspetta un audio nuovo


SPEECH_WAIT = 20                                 # secondi massimi di attesa per richiesta


SPEECH_MAX = 8 * 1024 * 1024


SPEECH_TYPES = {"audio/wav", "audio/x-wav", "audio/ogg", "audio/mpeg"}


def set_speech(data, ctype):
    with SPEECH_LOCK:
        SPEECH["id"] += 1
        new_id = SPEECH["id"]
        SPEECH["items"][new_id] = (data, ctype)
        SPEECH["items"].pop(new_id - SPEECH_KEEP, None)
        SPEECH_NEW.notify_all()
        return new_id


def wait_speech(after):
    """Risponde appena c'e' un audio con id > after (o dopo SPEECH_WAIT secondi)."""
    with SPEECH_NEW:
        SPEECH_NEW.wait_for(lambda: SPEECH["id"] > after, timeout=SPEECH_WAIT)
        return SPEECH["id"]


def first_speech():
    """Il primo audio ancora tenuto (id + 1 se non ce n'e' nessuno, es. subito dopo un riavvio di EchoPad): la pagina
    non chiede quelli prima, che darebbero 404 (19/12/2026)."""
    with SPEECH_LOCK:
        return min(SPEECH["items"]) if SPEECH["items"] else SPEECH["id"] + 1


def get_speech(speech_id):
    with SPEECH_LOCK:
        return SPEECH["items"].get(speech_id)


# Sblocco dell'audio: Android fa suonare la pagina solo dopo un tocco sullo schermo.
# Il PC lo simula via ADB in rete (sull'orologio, dove un tocco non fa niente).
ADB_PORT = 5555


UNLOCK_TAP = (880, 45)        # punto toccato, in pixel dello schermo dell'Echo


_last_unlock = {}


def is_speaker(ip):
    """La pagina aperta da questo indirizzo deve far sentire la voce di Echo (e suonare le sveglie a PC spento)?
    Con l'indirizzo dell'Echo nel config solo lui; senza, ogni dispositivo che non sia il PC. Ogni pagina puo'
    comunque scegliere da Settings -> Connect (24/11/2026: con la web app sul telefono parlavano in due)."""
    if ip.startswith("127.") or ip in ("::1", "::ffff:127.0.0.1"):
        return False
    return ip == config.CFG["echo_ip"] if config.CFG["echo_ip"] else True


def unlock_audio(ip):
    if ip.startswith("127.") or ip == "::1" or not config.CFG["echo_adb"]:
        return  # pagina aperta sul PC stesso, o niente ADB: niente da sbloccare
    if config.CFG["echo_ip"] and ip != config.CFG["echo_ip"]:
        return  # un telefono o un altro tablet: ADB vale solo per il dispositivo dell'Echo
    if not shutil.which("adb"):
        raise RuntimeError("adb missing on the PC: sudo apt install adb")
    now = time.time()
    if now - _last_unlock.get(ip, 0) < 10:
        return
    _last_unlock[ip] = now
    done = adbdev.run(ip, "shell", "input", "tap", str(UNLOCK_TAP[0]), str(UNLOCK_TAP[1]), timeout=6)
    if done is None or done.returncode != 0:
        raise RuntimeError("ADB: " + ((done.stderr.strip() if done else "") or "no connection to the device"))


ASSISTANT_STATE = os.path.expanduser("~/.cache/echo-voice/state.json")


ASSISTANT_MIC_OFF = os.path.expanduser("~/.cache/echo-voice/mic_off")   # c'e' = Echo non ascolta "Hey Echo"


def assistant_status():
    """Quello che Echo scrive per la sua schermata (storico, timer, sveglie)."""
    try:
        if not config.HAS_ASSISTANT:                         # pacchetto leggero: niente stato di Echo
            raise OSError
        with open(ASSISTANT_STATE) as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    data["now"] = time.time()
    data["mic_off"] = os.path.exists(ASSISTANT_MIC_OFF)
    data["temps"] = sensors.temps_status()
    return data


# Stato in diretta di Echo (ascolta / pensa / parla) per il reattore sull'Echo
LIVE = {"id": int(time.time() * 1000), "state": "idle", "dur": 0.0}


LIVE_NEW = threading.Condition()


LIVE_STATES = {"idle", "listening", "thinking", "speaking"}


def set_live(state, dur):
    with LIVE_NEW:
        LIVE.update(id=LIVE["id"] + 1, state=state, dur=dur)
        LIVE_NEW.notify_all()


def wait_live(after):
    with LIVE_NEW:
        if after >= 0:
            LIVE_NEW.wait_for(lambda: LIVE["id"] > after, timeout=SPEECH_WAIT)
        return dict(LIVE)


# Telecomando (30/11/2026): il pannello dentro EchoPad Control (pagina aperta con ?remote=1 dal PC) dice
# quale scheda ha aperto, e le pagine degli altri dispositivi (Echo Show, tablet) passano alla stessa.
NAV = {"seq": 0, "mode": None, "t": 0.0}


NAV_NEW = threading.Condition()


NAV_MODES = re.compile(r"^[a-z]{2,12}$")


def set_nav(mode):
    with NAV_NEW:
        NAV.update(seq=NAV["seq"] + 1, mode=mode, t=time.time())
        NAV_NEW.notify_all()


def wait_nav(after):
    with NAV_NEW:
        if after >= 0:
            NAV_NEW.wait_for(lambda: NAV["seq"] > after, timeout=SPEECH_WAIT)
        return dict(NAV, now=time.time())
