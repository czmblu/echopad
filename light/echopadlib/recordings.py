"""EchoPad: recordings (diviso da echopad.py l'01/12/2026)."""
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

from . import config, obs


# ---------------------------------------------------------------------------
# Scheda Recordings (22/11/2026): registrazioni e clip di OBS con anteprima e durata. Da li' si aprono col
# lettore, si mostrano nella cartella (Nemo), si aprono in Kdenlive o Audacity (Flatpak) o si mettono nel cestino.
# ---------------------------------------------------------------------------
REC_EXT = (".mp4", ".mkv", ".mov", ".flv", ".webm")


THUMB_DIR = os.path.join(config.CACHE_DIR, "thumbs")


_rec_meta = {}          # percorso -> (mtime, durata)


EDITORS = {"kdenlive": ("Kdenlive", "org.kde.kdenlive", "kdenlive"),
           "audacity": ("Audacity", "org.audacityteam.Audacity", "audacity")}


# Windows (12/12/2026): dove si installano di solito
WIN_EDITORS = {"kdenlive": (r"%ProgramFiles%\kdenlive\bin\kdenlive.exe", r"%LOCALAPPDATA%\Programs\kdenlive\bin\kdenlive.exe"),
               "audacity": (r"%ProgramFiles%\Audacity\Audacity.exe", r"%ProgramFiles(x86)%\Audacity\Audacity.exe")}


def _editor_cmd(k):
    """Comando per aprire un file con l'editor (lista), o None se non e' installato."""
    _, fid, binary = EDITORS[k]
    if config.WINDOWS:
        p = next((p for p in map(os.path.expandvars, WIN_EDITORS[k]) if os.path.isfile(p)), None) or shutil.which(binary)
        return [p] if p else None
    if shutil.which(binary):
        return [binary]
    if any(os.path.isdir(os.path.join(d, fid)) for d in
           ("/var/lib/flatpak/app", os.path.expanduser("~/.local/share/flatpak/app"))):
        return ["flatpak", "run", fid]
    return None


def rec_dir():
    if obs._obs["ws"]:                       # OBS aperto: la cartella la dice lui (vale per ogni modalita' di uscita)
        try:
            p = obs.obs_request("GetRecordDirectory", timeout=2).get("recordDirectory")
            if p and os.path.isdir(p):
                return os.path.normpath(p)
        except Exception:
            pass                             # OBS vecchio: dal file del profilo
    try:
        name, d = obs._obs_profile_dir() if obs._obs["ws"] else (None, None)
    except Exception:
        d = None
    dirs = [d] if d else []
    try:
        dirs += [os.path.join(obs.OBS_PROFILES, x) for x in sorted(os.listdir(obs.OBS_PROFILES))]
    except OSError:
        pass
    for prof in dirs:
        p = _ini_rec_dir(os.path.join(prof, "basic.ini"))
        if p:
            return p
    if config.WINDOWS:
        return os.path.expanduser(r"~\Videos")
    xdg = config.run(["xdg-user-dir", "VIDEOS"])
    return xdg if xdg and os.path.isdir(xdg) else os.path.expanduser("~/Videos")


def _ini_rec_dir(path):
    """Cartella delle registrazioni da basic.ini: RecFilePath in modalita' Avanzata, FilePath in quella Semplice
    (la predefinita di OBS). OBS scrive "\\\\" al posto di "\\" (percorsi di Windows)."""
    ini, sec = {}, ""
    try:
        for line in open(path, encoding="utf-8-sig"):
            line = line.strip()
            if line.startswith("["):
                sec = line.strip("[]")
            elif "=" in line:
                k, v = line.split("=", 1)
                ini[sec, k] = v.replace("\\\\", "\\")
    except OSError:
        return None
    adv, simple = ini.get(("AdvOut", "RecFilePath")), ini.get(("SimpleOutput", "FilePath"))
    p = (adv or simple) if ini.get(("Output", "Mode")) == "Advanced" else (simple or adv)
    return os.path.normpath(p) if p else None


def _rec_path(name):
    d = rec_dir()
    name = os.path.basename(str(name or ""))
    p = os.path.join(d, name)
    if not name or not name.lower().endswith(REC_EXT) or not os.path.isfile(p):
        raise RuntimeError("File not found")
    return p


def _duration(p, mtime):
    m = _rec_meta.get(p)
    if m and m[0] == mtime:
        return m[1]
    out = config.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p], timeout=10)
    try:
        dur = float(out)
    except (TypeError, ValueError):
        dur = _ffmpeg_duration(p)
    _rec_meta[p] = (mtime, dur)
    return dur


def _ffmpeg_duration(p):
    """Senza ffprobe (il pacchetto per Windows ha solo ffmpeg): "Duration: 00:05:00.12" tra le sue informazioni."""
    ff = config.ffmpeg()
    if not ff or shutil.which("ffprobe"):
        return None
    try:
        r = subprocess.run([ff, "-hide_banner", "-i", p], capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(rb"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else None


def recs_list():
    d = rec_dir()
    items = []
    try:
        names = os.listdir(d)
    except OSError:
        return {"dir": d, "items": [], "error": "Folder not found"}
    for n in names:
        p = os.path.join(d, n)
        if not n.lower().endswith(REC_EXT) or not os.path.isfile(p):
            continue
        st = os.stat(p)
        items.append({"name": n, "size": st.st_size, "mtime": int(st.st_mtime), "clip": n.lower().startswith("replay"),
                      "dur": _duration(p, int(st.st_mtime))})
    items.sort(key=lambda x: -x["mtime"])
    free = shutil.disk_usage(d).free if os.path.isdir(d) else None
    return {"dir": d, "items": items, "free": free,
            "editors": {k: bool(_editor_cmd(k)) for k in EDITORS}}


def rec_thumb(name):
    p = _rec_path(name)
    st = os.stat(p)
    key = hashlib.sha1(f"{p}|{int(st.st_mtime)}".encode()).hexdigest()[:16]
    os.makedirs(THUMB_DIR, exist_ok=True)
    out = os.path.join(THUMB_DIR, key + ".jpg")
    ff = config.ffmpeg()
    if not os.path.exists(out) and ff:
        dur = _duration(p, int(st.st_mtime)) or 0
        at = min(5.0, dur / 3) if dur else 1.0
        subprocess.run([ff, "-y", "-loglevel", "error", "-ss", f"{at:.1f}", "-i", p, "-frames:v", "1",
                        "-vf", "scale=360:-2", "-q:v", "5", out], capture_output=True, timeout=20)
    if not os.path.exists(out):
        raise RuntimeError("No preview")
    with open(out, "rb") as f:
        return f.read()


def _open_folder(d):
    if config.WINDOWS:
        config.winsys.open_path(d, front=True)
    else:
        config.launch(["nemo" if shutil.which("nemo") else "xdg-open", d])


def rec_command(cmd, name=None):
    if cmd == "folder_open":
        d = rec_dir()
        if not os.path.isdir(d):
            raise RuntimeError("Folder not found")
        _open_folder(d)
        return "Folder opened on the PC"
    p = _rec_path(name)
    if cmd == "play":
        if config.WINDOWS:
            config.winsys.open_path(p, front=True)
        else:
            config.launch(["xdg-open", p])
        return "Playing on the PC"
    if cmd == "show" and config.WINDOWS:
        config.winsys.show_in_folder(p)
        return "Shown in the folder"
    if cmd == "show":
        # Nemo implementa org.freedesktop.FileManager1: apre la cartella col file gia' selezionato
        uri = "file://" + urllib.parse.quote(p)
        r = subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.FileManager1",
                            "--object-path", "/org/freedesktop/FileManager1",
                            "--method", "org.freedesktop.FileManager1.ShowItems", f"['{uri}']", ""],
                           capture_output=True, timeout=8)
        if r.returncode != 0:
            _open_folder(os.path.dirname(p))
        return "Shown in the folder"
    if cmd in EDITORS:
        label, ed = EDITORS[cmd][0], _editor_cmd(cmd)
        if not ed:
            raise RuntimeError(f"{label} is not installed")
        config.launch(ed + [p])
        return f"Opening in {label}…"
    if cmd == "trash" and config.WINDOWS:
        config.winsys.recycle(p)
        return "Moved to the Recycle Bin"
    if cmd == "trash":
        r = subprocess.run(["gio", "trash", p], capture_output=True, text=True, timeout=10)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or "Couldn't move it to the trash")
        return "Moved to the trash"
    raise KeyError(cmd)
