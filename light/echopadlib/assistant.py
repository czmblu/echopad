"""EchoPad: assistant (diviso da echopad.py l'01/12/2026)."""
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

from . import tabs


# ---------------------------------------------------------------------------
# Bottoni delle modalita' nella schermata Echo: EchoPad scrive il comando in un
# file e Echo lo esegue (la night mode tocca luci e luminosita', la DND le notifiche di Cinnamon).
_cmd_next = [int(time.time())]       # numero dei comandi mandati a Echo (modalita' e orologio)


MODE_CMD_FILE = os.path.expanduser("~/.cache/echo-voice/mode_cmd.json")


MODE_RESULT_FILE = os.path.expanduser("~/.cache/echo-voice/mode_result.json")


MODE_CMDS = ("private_on", "private_off", "night_on", "night_off", "quiet_on", "quiet_off",
             "dnd_on", "dnd_off", "normal_mode", "voice_test")


def mode_command(intent):
    if intent not in MODE_CMDS:
        raise KeyError(intent)
    if tabs.assistant_service() not in ("active", "activating"):
        raise RuntimeError("Echo is off: turn it on from the hub")
    _cmd_next[0] += 1
    cid = _cmd_next[0]
    os.makedirs(os.path.dirname(MODE_CMD_FILE), exist_ok=True)
    tmp = MODE_CMD_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"id": cid, "intent": intent, "t": time.time()}, f)
    os.replace(tmp, MODE_CMD_FILE)
    return cid


def mode_result(cid):
    try:
        with open(MODE_RESULT_FILE) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {"done": False}
    if data.get("id") != cid:
        # Echo tiene anche gli ultimi risultati: il nostro puo' essere stato superato da un altro
        data = next((r for r in data.get("recent", []) if r.get("id") == cid), None)
        if not data:
            return {"done": False}
    return {"done": True, "ok": bool(data.get("ok")), "text": data.get("text", "")}


# Scheda Timers (20/11/2026): timer, sveglie e promemoria vivono in Echo (i timer solo nella sua memoria,
# sveglie e promemoria in ~/echo-voice/calendar.json), quindi anche qui EchoPad scrive il comando in un file
# e Echo lo esegue (clock_do in echo_voice.py). I dati per la scheda arrivano dallo state.json di Echo
# (timers, alarms, reminders).
CLOCK_CMD_FILE = os.path.expanduser("~/.cache/echo-voice/clock_cmd.json")


CLOCK_RESULT_FILE = os.path.expanduser("~/.cache/echo-voice/clock_result.json")


_clock_lock = threading.Lock()


CLOCK_CMDS = ("timer_add", "timer_cancel", "timer_cancel_all", "alarm_add", "alarm_cancel", "reminder_cancel",
              "shutdown_in", "shutdown_cancel", "event_add", "reminder_add", "event_cancel")


def clock_command(intent, args):
    if intent not in CLOCK_CMDS:
        raise KeyError(intent)
    if not tabs._mods["timers"] and not intent.startswith(("shutdown", "event", "reminder_add")):
        raise RuntimeError("Timers is off")
    if tabs.assistant_service() not in ("active", "activating"):
        raise RuntimeError("Echo is off: timers and alarms live in Echo")
    clean = {}
    for k in ("sec", "start", "id"):
        if k in args:
            clean[k] = float(args[k])
    if "at" in args:
        clean["at"] = str(args["at"])[:16]
    if args.get("priority"):
        clean["priority"] = True                 # sveglia prioritaria (suono forte)
    if args.get("title"):
        clean["title"] = " ".join(str(args["title"]).split())[:80]      # appuntamenti e promemoria (Agenda)
    if args.get("all_day"):
        clean["all_day"] = True
    if isinstance(args.get("repeat"), list):     # sveglia che si ripete: giorni 0 = lunedi' ... 6 = domenica
        clean["repeat"] = sorted({int(d) for d in args["repeat"] if str(d).isdigit() and 0 <= int(d) <= 6})
    # un comando alla volta: se il file c'e' ancora Echo non l'ha letto (lo fa ogni 0,4 s), e scriverci
    # sopra perderebbe il comando prima (es. due tocchi veloci su 1m e 5m)
    with _clock_lock:
        limit = time.monotonic() + 3
        while os.path.exists(CLOCK_CMD_FILE) and time.monotonic() < limit:
            time.sleep(0.1)
        _cmd_next[0] += 1
        cid = _cmd_next[0]
        os.makedirs(os.path.dirname(CLOCK_CMD_FILE), exist_ok=True)
        tmp = CLOCK_CMD_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"id": cid, "intent": intent, "args": clean, "t": time.time()}, f)
        os.replace(tmp, CLOCK_CMD_FILE)
    return cid


def clock_result(cid):
    try:
        with open(CLOCK_RESULT_FILE) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {"done": False}
    if data.get("id") != cid:
        # Echo tiene anche gli ultimi risultati: il nostro puo' essere stato superato da un altro
        data = next((r for r in data.get("recent", []) if r.get("id") == cid), None)
        if not data:
            return {"done": False}
    return {"done": True, "ok": bool(data.get("ok")), "text": data.get("text", "")}
