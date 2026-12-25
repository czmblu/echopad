"""EchoPad: sensors (diviso da echopad.py l'01/12/2026)."""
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

from . import app_buttons, config

if config.WINDOWS:
    from . import wintemp


# ---------------------------------------------------------------------------
# Temperature di processore e scheda video
# ---------------------------------------------------------------------------
_temps = {"cpu": None, "gpu": None, "use": None, "alerts": []}


_temp_hist = collections.deque(maxlen=3600 // app_buttons.TEMP_EVERY)   # ultima ora, per il grafico della scheda PC


_cpu_prev = None


def read_cpu_use():
    """Uso della CPU (%) dalla chiamata precedente, letto da /proc/stat."""
    global _cpu_prev
    if config.WINDOWS:
        t = config.winsys.cpu_times()
        if not t:
            return None
        idle, total = t
    else:
        try:
            with open("/proc/stat") as f:
                vals = [int(v) for v in f.readline().split()[1:9]]
        except (OSError, ValueError):
            return None
        idle, total = vals[3] + vals[4], sum(vals)
    prev, _cpu_prev = _cpu_prev, (idle, total)
    if not prev or total <= prev[1]:
        return None
    return round(100 * (1 - (idle - prev[0]) / (total - prev[1])))


_temps_lock = threading.Lock()


def _hwmon_temp(names, label_prefixes=("tctl", "package")):
    """Temperatura (C) da un sensore hwmon con uno dei nomi dati, oppure None."""
    import glob
    for d in sorted(glob.glob(os.path.join(app_buttons.HWMON_DIR, "hwmon*"))):
        try:
            with open(os.path.join(d, "name")) as f:
                if f.read().strip() not in names:
                    continue
        except OSError:
            continue
        inputs = sorted(glob.glob(os.path.join(d, "temp*_input")))
        # preferisci l'ingresso con etichetta Tctl / Package, altrimenti il primo
        def label(path):
            try:
                with open(path.replace("_input", "_label")) as f:
                    return f.read().strip().lower()
            except OSError:
                return ""
        inputs.sort(key=lambda p: not label(p).startswith(label_prefixes))
        for path in inputs:
            try:
                with open(path) as f:
                    return round(int(f.read().strip()) / 1000)
            except (OSError, ValueError):
                continue
    return None


def read_cpu_temp():
    if config.WINDOWS:                   # Windows (06/12/2026): dai sensori di LibreHardwareMonitor, se e' aperto
        return wintemp.cpu_temp()
    return _hwmon_temp(("k10temp", "zenpower", "coretemp"))


_gpu_temp = {"value": None, "at": 0.0, "use": None}


def _nvidia_reader():
    """Un solo nvidia-smi sempre aperto che scrive la temperatura ogni TEMP_EVERY secondi
    (prima ne partiva uno nuovo ogni volta)."""
    while True:
        try:
            proc = subprocess.Popen(["nvidia-smi", "--query-gpu=temperature.gpu,utilization.gpu",
                                     "--format=csv,noheader,nounits", "-l", str(app_buttons.TEMP_EVERY)],
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            for line in proc.stdout:
                try:
                    parts = [x.strip() for x in line.split(",")]
                    _gpu_temp.update(value=int(parts[0]), at=time.monotonic(),
                                     use=int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None)
                except ValueError:
                    pass
        except OSError:
            return
        time.sleep(5)


def read_gpu_temp():
    if shutil.which("nvidia-smi"):
        if time.monotonic() - _gpu_temp["at"] < app_buttons.TEMP_EVERY * 4:
            return _gpu_temp["value"]
        return None
    if config.WINDOWS:                   # GPU AMD / Intel: LibreHardwareMonitor
        return wintemp.gpu_temp()
    return _hwmon_temp(("amdgpu",), ("edge", "junction"))


def temps_status():
    with _temps_lock:
        out = dict(_temps)
    if config.WINDOWS and out.get("cpu") is None:
        # Windows: senza LibreHardwareMonitor (e il suo server web acceso) la temperatura della CPU non si legge;
        # se e' acceso ma non la da', gli manca il driver PawnIO (o e' una macchina virtuale)
        out["hint"] = ("LibreHardwareMonitor sees no CPU sensor" if wintemp.source()
                       else "open LibreHardwareMonitor, web server on")
    return out
