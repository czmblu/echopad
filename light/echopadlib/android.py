"""EchoPad: android (diviso da echopad.py l'01/12/2026)."""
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

from . import adbdev, config, echo_service, info_tab, obs, server, settings, speech, tabs, ytmusic


# ---------------------------------------------------------------------------
# App Android: aggiornamenti (28/11/2026). EchoPad tiene l'ultimo APK (EchoPad-X.Y.Z.apk accanto a echopad.py
# o nella cartella del config) e lo da' all'app quando e' piu' nuova della sua (la versione arriva nello
# User-Agent, "EchoPadApp/X.Y.Z"). Sul dispositivo dell'Echo, con ADB, l'installa da solo; sugli altri
# l'app lo scarica e Android chiede la conferma (senza root non si puo' fare di meglio).
# ---------------------------------------------------------------------------
APP_PACKAGE = "io.github.czmblu.echopad"


APK_RE = re.compile(r"^EchoPad-(\d+)\.(\d+)\.(\d+)\.apk$")


_apk = {"t": 0.0, "info": None}


_app_devices = {}        # ip -> versione dell'app vista


_app_tried = {}          # (ip, versione) -> quando si e' provato ad aggiornare via ADB


def _vtuple(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return (0,)


def app_latest():
    """L'APK piu' nuovo disponibile ({"version", "path", "size"}) o None; si ricontrolla ogni 30 s."""
    if time.time() - _apk["t"] < 30:
        return _apk["info"]
    best = None
    for d in {config.APP_DIR, config.CONFIG_DIR}:
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for name in names:
            m = APK_RE.match(name)
            if m and (best is None or tuple(map(int, m.groups())) > best[0]):
                best = (tuple(map(int, m.groups())), os.path.join(d, name))
    info = None
    if best:
        info = {"version": ".".join(map(str, best[0])), "path": best[1], "size": os.path.getsize(best[1])}
    _apk.update(t=time.time(), info=info)
    return info


def note_app(ip, ua):
    m = re.search(r"EchoPadApp/(\d+\.\d+\.\d+)", ua or "")
    if not m:
        return
    _app_devices[ip] = m.group(1)
    latest = app_latest()
    if not latest or _vtuple(latest["version"]) <= _vtuple(m.group(1)):
        return
    if settings._ui["cfg"].get("appUpdate") != "auto" or not config.CFG["echo_adb"] or not shutil.which("adb"):
        return
    if config.CFG["echo_ip"] and ip != config.CFG["echo_ip"]:
        return                          # ADB solo per il dispositivo dell'Echo
    key = (ip, latest["version"])
    if time.time() - _app_tried.get(key, 0) < 600:
        return
    _app_tried[key] = time.time()
    threading.Thread(target=_adb_update_app, args=(ip, latest), daemon=True).start()


def _adb_update_app(ip, latest):
    r = adbdev.run(ip, "install", "-r", latest["path"], timeout=180)
    if r is None or "Success" not in r.stdout:
        print("app update via ADB failed:", ((r.stderr or r.stdout).strip()[-200:] if r else "no device"), flush=True)
        return
    print(f"app updated to {latest['version']} on {ip}", flush=True)
    adbdev.run(ip, "shell", "am", "start", "-n", APP_PACKAGE + "/.MainActivity", timeout=10)


def _cmd(args, timeout=3):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _meminfo():
    if config.WINDOWS:
        return config.winsys.memory()
    m = {}
    try:
        for line in open("/proc/meminfo"):
            k, v = line.split(":", 1)
            m[k] = int(v.split()[0]) * 1024
    except (OSError, ValueError):
        pass
    return m


def _os_name():
    if config.WINDOWS:
        import platform
        return f"Windows {platform.release()} ({platform.version()})"
    try:
        for line in open("/etc/os-release"):
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return None


def _lan_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as so:
            so.connect(("1.1.1.1", 53))          # UDP: non manda niente, serve solo a scegliere l'interfaccia
            return so.getsockname()[0]
    except OSError:
        return None


def _info_slow():
    out = {}
    g = _cmd(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,power.draw,fan.speed",
              "--format=csv,noheader,nounits"])
    try:
        name, util, mu, mt, pw, fan = [x.strip() for x in g.split(",")]
        out["gpu"] = {"name": name, "use": int(float(util)), "vram": int(float(mu)), "vram_total": int(float(mt)),
                      "power": round(float(pw)), "fan": None if not fan.replace(".", "").isdigit() else int(float(fan))}
    except ValueError:
        pass
    ping = ["ping", "-n", "1", "-w", "1000", "1.1.1.1"] if config.WINDOWS else ["ping", "-c", "1", "-W", "1", "1.1.1.1"]
    p = "" if config.offline() else _cmd(ping, timeout=3)
    m = re.search(r"(?:time|durata|tempo|zeit|temps|tiempo)[=<]([\d.]+)", p or "")   # Windows lo scrive nella sua lingua
    out["ping"] = round(float(m.group(1))) if m else None
    # mouse (OpenLinkHub) e cuffie Bluetooth (upower)
    try:
        import urllib.request
        with urllib.request.urlopen("http://127.0.0.1:27003/api/batteryStats", timeout=2) as r:
            d = json.load(r).get("data") or {}
        out["mouse"] = next((v.get("Level") for v in d.values()), None)
    except Exception:
        out["mouse"] = None
    out["headphones"] = None
    for dev in _cmd(["upower", "-e"]).splitlines():
        if "headset" in dev or "headphones" in dev or "audio" in dev:
            info = _cmd(["upower", "-i", dev])
            name = re.search(r"model:\s*(.+)", info)
            pct = re.search(r"percentage:\s*([\d.]+)%", info)
            if pct:
                out["headphones"] = {"name": name.group(1).strip() if name else "Headphones",
                                     "level": round(float(pct.group(1)))}
    # Echo: da quando e' acceso
    out["assistant_since"] = echo_service.started_at()
    return out


def _info_echo():
    ip = config.CFG["echo_ip"] or info_tab._echo_seen["ip"]
    if not ip or not config.CFG["echo_adb"] or not shutil.which("adb"):
        return {}
    r = adbdev.run(ip, "shell", "cat /proc/uptime; settings get system screen_brightness; dumpsys audio | grep -A5 '^- STREAM_MUSIC:'")
    raw = r.stdout.strip() if r is not None and r.returncode == 0 else ""
    if not raw:
        return {"adb": False}
    lines = raw.splitlines()
    out = {"adb": True, "link": adbdev.how(ip)}
    try:
        out["uptime"] = float(lines[0].split()[0])
        out["brightness"] = round(int(lines[1]) * 100 / 255)
    except (ValueError, IndexError):
        pass
    m = re.search(r"streamVolume:(\d+)", raw)
    mx = re.search(r"Max:\s*(\d+)", raw)
    if m:
        out["volume"] = round(int(m.group(1)) * 100 / int(mx.group(1) if mx else 15))
    return out


def _info_loop():
    last_echo = 0.0
    while time.time() - info_tab._info["asked"] < 60:
        try:
            info_tab._info["slow"] = _info_slow()
            if time.time() - last_echo > 30:
                info_tab._info["echo"] = _info_echo()
                last_echo = time.time()
        except Exception as e:
            print("info:", e)
        time.sleep(10)
    info_tab._info["thread"] = None


def _audio_info():
    out = {}
    sink = _cmd(["pactl", "get-default-sink"])
    src = _cmd(["pactl", "get-default-source"])
    out["bluetooth"] = sink.startswith("bluez")
    try:
        data = json.loads(_cmd(["pactl", "-f", "json", "list", "sinks"]) or "[]")
        for d in data:
            if d.get("name") == sink:
                out["output"] = d.get("description") or sink
                vol = d.get("volume") or {}
                pcts = [int(str(v.get("value_percent", "0")).rstrip("%")) for v in vol.values()]
                out["volume"] = max(pcts) if pcts else None
                out["muted"] = bool(d.get("mute"))
        data = json.loads(_cmd(["pactl", "-f", "json", "list", "sources"]) or "[]")
        for d in data:
            if d.get("name") == src:
                out["mic"] = d.get("description") or src
                out["mic_muted"] = bool(d.get("mute"))
    except (ValueError, TypeError):
        out.setdefault("output", sink or None)
    return out


def info_status():
    info_tab._info["asked"] = time.time()
    if not info_tab._info["thread"]:
        info_tab._info["thread"] = threading.Thread(target=_info_loop, daemon=True)
        info_tab._info["thread"].start()
    mem = _meminfo()
    try:
        if config.WINDOWS:
            uptime, load = config.winsys.uptime(), None          # Windows non ha il "load average"
        else:
            with open("/proc/uptime") as f:
                uptime = float(f.read().split()[0])
            load = os.getloadavg()[0]
    except OSError:
        uptime, load = None, None
    du = shutil.disk_usage("/")
    ytm = None
    with ytmusic._ytm_cond:
        st, at = ytmusic._ytm["state"], ytmusic._ytm["at"]
    if st:
        ytm = {"ago": round(time.monotonic() - at), "ver": st.get("ver")}
    try:
        with open(settings.ASSISTANT_VOICE_FILE) as f:
            voice = json.load(f)
        voice["label"] = settings.VOICE_NAMES.get((voice.get("voice"), voice.get("speaker")), (voice.get("voice"),))[0]
    except (OSError, ValueError, AttributeError):
        voice = None
    return {
        "pc": {"host": socket.gethostname(), "os": _os_name(), "kernel": None if config.WINDOWS else os.uname().release, "uptime": uptime,
               "load": load, "cpus": os.cpu_count(),
               "ram": mem.get("MemTotal", 0) - mem.get("MemAvailable", 0), "ram_total": mem.get("MemTotal"),
               "swap": mem.get("SwapTotal", 0) - mem.get("SwapFree", 0),
               "disk": du.used, "disk_total": du.total, "ip": _lan_ip()},
        "slow": info_tab._info["slow"],
        "audio": _audio_info(),
        "obs": {"rec": obs._obs["rec"], "since": obs._obs["since"], "replay": obs._obs["replay"]},
        "echo": dict(info_tab._info["echo"], ip=info_tab._echo_seen["ip"],
                     seen=round(time.time() - info_tab._echo_seen["at"]) if info_tab._echo_seen["at"] else None),
        "ytm": ytm, "ytm_version": ytmusic.YTM_VERSION,
        "assistant": {"service": tabs.assistant_service(), "live": speech.LIVE["state"], "voice": voice},
        "echopad": {"uptime": round(time.time() - info_tab._START), "build": server.BUILD, "ver": server.PAGE_VER},
        "now": time.time(),
    }
