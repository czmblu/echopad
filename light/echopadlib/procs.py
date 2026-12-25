"""EchoPad: procs (diviso da echopad.py l'01/12/2026)."""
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

from . import config, sensors


# ---------------------------------------------------------------------------
# Chi usa la CPU (21/11/2026): toccando l'uso della CPU nella barra in basso. Tempo di CPU di ogni processo tra
# due letture di /proc, raggruppato per programma (i processi di Firefox, Discord... sommati). Percentuale sul
# totale della CPU (tutti i 16 thread), come il numero nella barra.
# ---------------------------------------------------------------------------
_procs = {"t": 0.0, "ticks": {}, "names": {}, "lock": threading.Lock()}


_HZ = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100          # Windows: vedi winsys.processes()


_PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096


PROC_GROUPS = {"Isolated Web Co": "Firefox", "Web Content": "Firefox", "WebExtensions": "Firefox",
               "Privileged Cont": "Firefox", "RDD Process": "Firefox", "Socket Process": "Firefox",
               "Utility Process": "Firefox", "firefox-bin": "Firefox", "firefox": "Firefox", "GeckoMain": "Firefox",
               "Discord": "Discord", "chrome": "Chromium", "chromium": "Chromium", "claude-desktop": "Claude",
               "obs": "OBS", "steamwebhelper": "Steam", "steam": "Steam", "cinnamon": "Cinnamon (desktop)",
               "Xorg": "Xorg (display)", "pipewire": "PipeWire (audio)", "pipewire-pulse": "PipeWire (audio)",
               "wireplumber": "PipeWire (audio)", "GeometryDash.e": "Geometry Dash", "hidamari-player": "Hidamari",
               "@gddesktop": "GDLauncher", "GDLauncher__2.0": "GDLauncher", "Telegram": "Telegram", "signal-desktop": "Signal",
               "zapzap": "WhatsApp", "nemo": "Files", "nvidia-smi": "nvidia-smi (EchoPad temps)"}


def _proc_name(pid, comm):
    """Nome leggibile: gruppo noto, script Python (echo_voice.py, echopad.py...), gioco Windows (.exe) o comm."""
    if comm in PROC_GROUPS:
        return PROC_GROUPS[comm]
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            args = [a.decode("utf-8", "ignore") for a in f.read().split(b"\0") if a]
    except OSError:
        args = []
    if comm == "java" and any("minecraft" in a.lower() for a in args):
        return "Minecraft"
    if comm.startswith("python") and args:
        script = next((os.path.basename(a) for a in args[1:] if a.endswith(".py")), None)
        if script:
            return {"echo_voice.py": "Echo", "echopad.py": "EchoPad"}.get(script, script)
    exe = next((os.path.basename(a.replace("\\", "/")) for a in args[:2] if a.lower().endswith(".exe")), None)
    if exe:
        return exe[:-4]
    return comm


def _proc_sample():
    if config.WINDOWS:
        return config.winsys.processes(_HZ)
    ticks, info = {}, {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/stat") as f:
                st = f.read()
            comm = st[st.index("(") + 1:st.rindex(")")]
            rest = st[st.rindex(")") + 2:].split()
            key = (d, rest[19])                          # pid + istante di avvio (i pid si riusano)
            ticks[key] = int(rest[11]) + int(rest[12])   # utime + stime
            info[key] = (comm, int(rest[21]) * _PAGE)    # rss
        except (OSError, ValueError, IndexError):
            continue
    return ticks, info


def proc_usage():
    with _procs["lock"]:
        now = time.monotonic()
        if not _procs["t"] or now - _procs["t"] > 20:      # niente lettura recente: ne faccio una e aspetto
            _procs["ticks"], _ = _proc_sample()
            _procs["t"] = now
            time.sleep(0.6)
            now = time.monotonic()
        ticks, info = _proc_sample()
        dt = max(0.2, now - _procs["t"])
        groups = {}
        for key, t in ticks.items():
            used = (t - _procs["ticks"].get(key, t)) / _HZ / dt / (os.cpu_count() or 1) * 100
            if key not in _procs["names"]:
                _procs["names"][key] = _proc_name(key[0], info[key][0])
            g = groups.setdefault(_procs["names"][key], {"cpu": 0.0, "mem": 0, "n": 0})
            g["cpu"] += used
            g["mem"] += info[key][1]
            g["n"] += 1
        _procs.update(ticks=ticks, t=now)
        _procs["names"] = {k: v for k, v in _procs["names"].items() if k in ticks}
    top = sorted(groups.items(), key=lambda x: -x[1]["cpu"])[:10]
    return {"procs": [{"name": n, "cpu": round(g["cpu"], 1), "mem": round(g["mem"] / 1048576), "n": g["n"]} for n, g in top],
            "total": sensors.temps_status().get("use")}
