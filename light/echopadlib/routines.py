"""EchoPad: routines (diviso da echopad.py l'01/12/2026)."""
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

from . import app_buttons, assistant, config, games, media, obs, pc, tabs, windowing


# ---------------------------------------------------------------------------
# Routine (21/11/2026): un tocco esegue piu' passi in fila. Si creano e modificano dall'Echo;
# stanno in ~/.config/echopad/routines.json. Un passo che non riesce viene saltato (resta nel registro).
# ---------------------------------------------------------------------------
ROUTINES_FILE = os.path.join(config.CONFIG_DIR, "routines.json")


ROUTINE_DEFAULT = [
    {"id": "gaming", "name": "Gaming", "icon": "game", "steps": [
        {"type": "app", "app": "obs"}, {"type": "obs", "cmd": "replay_start"},
        {"type": "music", "action": "pause"}, {"type": "mode", "intent": "dnd_on"}]},
    {"id": "night", "name": "Goodnight", "icon": "moon", "steps": [
        {"type": "music", "action": "pause"}, {"type": "mode", "intent": "night_on"},
        {"type": "alarm", "time": "07:30", "priority": False}, {"type": "shutdown", "min": 30}]},
    {"id": "record", "name": "Record", "icon": "rec", "steps": [
        {"type": "app", "app": "obs"}, {"type": "wait", "sec": 5}, {"type": "obs", "cmd": "rec_start"}]},
]


ROUTINE_STEPS = ("app", "game", "music", "volume", "mode", "obs", "alarm", "timer", "shutdown", "wait", "sink", "lock")


_rt = {"running": None, "step": 0, "total": 0, "log": [], "stop": False, "at": 0.0, "auto": None}


def routines_load():
    try:
        with open(ROUTINES_FILE) as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
    except (OSError, ValueError):
        pass
    return [dict(r) for r in ROUTINE_DEFAULT]


def _clean_step(st):
    t = st.get("type")
    if t not in ROUTINE_STEPS:
        return None
    out = {"type": t}
    if t == "app":
        if st.get("app") not in app_buttons.APP_CATALOG:
            return None
        out["app"] = st["app"]
    elif t == "game":
        if not re.fullmatch(r"\d+|mcp?:[^/]{1,80}", str(st.get("appid", ""))):
            return None
        out["appid"] = str(st["appid"])
    elif t == "music":
        if st.get("action") not in ("play", "pause", "next"):
            return None
        out["action"] = st["action"]
    elif t == "volume":
        out["value"] = max(0, min(100, int(st.get("value", 50))))
    elif t == "mode":
        if st.get("intent") not in assistant.MODE_CMDS or st.get("intent") == "voice_test":
            return None
        out["intent"] = st["intent"]
    elif t == "obs":
        if st.get("cmd") not in ("replay_start", "replay_stop", "rec_start", "rec_stop"):
            return None
        out["cmd"] = st["cmd"]
    elif t == "alarm":
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(st.get("time", ""))):
            return None
        out.update(time=st["time"], priority=bool(st.get("priority")))
    elif t == "timer":
        out["min"] = max(1, min(600, int(st.get("min", 10))))
    elif t == "shutdown":
        out["min"] = max(1, min(720, int(st.get("min", 30))))
    elif t == "wait":
        out["sec"] = max(1, min(120, int(st.get("sec", 5))))
    elif t == "sink":
        out["name"] = str(st.get("name", ""))[:200]
        out["desc"] = str(st.get("desc", ""))[:100]
    return out


def _clean_trigger(tr):
    """Quando parte da sola: None (solo col tocco), a un'ora in certi giorni, o quando si apre un gioco."""
    if not isinstance(tr, dict):
        return None
    if tr.get("type") == "time" and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(tr.get("time", ""))):
        days = sorted({int(d) for d in (tr.get("days") or []) if str(d).isdigit() and 0 <= int(d) <= 6})
        return {"type": "time", "time": tr["time"], "days": days or list(range(7))}
    if tr.get("type") == "game" and (tr.get("appid") == "any" or re.fullmatch(r"[\w:.-]{1,80}", str(tr.get("appid", "")))):
        return {"type": "game", "appid": str(tr["appid"])}
    return None


def routines_save(data):
    if not isinstance(data, list) or len(data) > 30:
        raise RuntimeError("Invalid routines")
    clean = []
    for r in data:
        if not isinstance(r, dict):
            continue
        steps = [x for x in (_clean_step(st) for st in (r.get("steps") or [])[:20] if isinstance(st, dict)) if x]
        rid = re.sub(r"[^a-z0-9_-]", "", str(r.get("id") or "")) or f"r{int(time.time() * 1000)}"
        clean.append({"id": rid[:40], "name": str(r.get("name") or "Routine")[:24],
                      "icon": str(r.get("icon") or "star")[:12], "steps": steps,
                      "trigger": _clean_trigger(r.get("trigger"))})
    with open(ROUTINES_FILE + ".tmp", "w") as f:
        json.dump(clean, f, indent=1)
    os.replace(ROUTINES_FILE + ".tmp", ROUTINES_FILE)
    return clean


def _wait_result(fn, cid, seconds=12):
    limit = time.time() + seconds
    while time.time() < limit:
        r = fn(cid)
        if r.get("done"):
            return r.get("ok", True), r.get("text", "")
        time.sleep(0.3)
    return False, "Echo didn't answer"


def _run_step(st):
    t = st["type"]
    if t == "app":
        label, _, cmd, rule = app_buttons.APP_CATALOG[st["app"]]
        windowing.open_app(label, cmd, rule)
        return f"Opened {label}"
    if t == "game":
        return games.launch_game(st["appid"])
    if t == "music":
        if st["action"] == "next":
            media.player("next")
        elif not media.ytm_command(st["action"]):
            media.player(st["action"])
        return "Music: " + st["action"]
    if t == "volume":
        if not media.ytm_command("volume", value=st["value"]):
            media.set_music_volume_abs(st["value"] / 100)
        return f"Volume {st['value']}%"
    if t == "mode":
        ok, text = _wait_result(assistant.mode_result, assistant.mode_command(st["intent"]))
        if not ok:
            raise RuntimeError(text)
        return text
    if t == "obs":
        limit = time.time() + 25                     # OBS appena aperto: aspetto che si colleghi
        while not obs._obs["ws"] and time.time() < limit and not _rt["stop"]:
            time.sleep(0.5)
        return obs.obs_command(st["cmd"])
    if t == "alarm":
        hh, mm = map(int, st["time"].split(":"))
        now = datetime.datetime.now()
        when = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if when <= now + datetime.timedelta(seconds=30):
            when += datetime.timedelta(days=1)
        ok, text = _wait_result(assistant.clock_result, assistant.clock_command("alarm_add", {"at": when.strftime("%Y-%m-%dT%H:%M"),
                                                                            "priority": st.get("priority")}))
        if not ok:
            raise RuntimeError(text)
        return text
    if t in ("timer", "shutdown"):
        intent = "timer_add" if t == "timer" else "shutdown_in"
        ok, text = _wait_result(assistant.clock_result, assistant.clock_command(intent, {"sec": st["min"] * 60}))
        if not ok:
            raise RuntimeError(text)
        return text
    if t == "wait":
        end = time.time() + st["sec"]
        while time.time() < end and not _rt["stop"]:
            time.sleep(0.2)
        return f"Waited {st['sec']} s"
    if t == "sink":
        return pc.set_sink(st["name"])
    if t == "lock":
        return pc.pc_command("lock")
    raise RuntimeError("Unknown step")


def _run_routine(r):
    _rt.update(running=r["id"], name=r["name"], step=0, total=len(r["steps"]), log=[], stop=False, at=time.time())
    for i, st in enumerate(r["steps"]):
        if _rt["stop"]:
            _rt["log"].append({"ok": False, "text": "Stopped"})
            break
        _rt["step"] = i + 1
        try:
            _rt["log"].append({"ok": True, "text": _run_step(st)})
        except Exception as e:
            _rt["log"].append({"ok": False, "text": str(e) or "Error"})
    _rt.update(running=None, at=time.time())


def routine_run(rid, auto=None):
    if _rt["running"]:
        raise RuntimeError("Another routine is running")
    r = next((x for x in routines_load() if x["id"] == rid), None)
    if r and auto:
        _rt["auto"] = {"id": rid, "name": r["name"], "why": auto, "at": time.time()}   # la pagina lo dice con un avviso
    if not r:
        raise RuntimeError("Routine not found")
    if not r["steps"]:
        raise RuntimeError("This routine has no steps")
    threading.Thread(target=_run_routine, args=(r,), daemon=True).start()
    return "Running " + r["name"]


def routines_on_game(appid):
    for r in routines_load():
        tr = r.get("trigger") or {}
        if tr.get("type") == "game" and tr.get("appid") in (appid, "any") and tabs._mods["routines"]:
            try:
                routine_run(r["id"], auto="game")
            except RuntimeError as e:
                print("routine automatica:", e)
            return                                   # una sola routine per volta


def watch_routine_times():
    """Le routine "a un'ora": controllo ogni 15 s, al massimo una volta al minuto previsto."""
    fired = {}
    while True:
        try:
            now = time.localtime()
            hm, wd = time.strftime("%H:%M", now), (now.tm_wday + 1) % 7     # 0 = domenica, come in JS
            for r in routines_load():
                tr = r.get("trigger") or {}
                key = r["id"] + time.strftime("%Y-%m-%d %H:%M", now)
                if tr.get("type") == "time" and tr.get("time") == hm and wd in tr.get("days", []) \
                        and key not in fired and tabs._mods["routines"]:
                    fired[key] = True
                    try:
                        routine_run(r["id"], auto="time")
                    except RuntimeError as e:
                        print("routine automatica:", e)
            if len(fired) > 200:
                fired.clear()
        except Exception as e:
            print("routine a orario:", e)
        time.sleep(15)
