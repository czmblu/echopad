"""EchoPad: updates (diviso da echopad.py l'01/12/2026)."""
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

from . import config, echo_service, settings


# ---------------------------------------------------------------------------
# Aggiornamenti di EchoPad sul PC (01/12/2026). Una volta al giorno chiede a GitHub l'ultima release; se e' piu'
# nuova (e Settings -> Updates e' su Automatic) scarica echopad-X.Y.Z.tar.gz e SHA256SUMS.txt, controlla la
# somma, sostituisce i file installati (EchoPad, EchoPad Control, icone, app Android; con il pacchetto full anche
# i file di Echo, che poi riparte) e si riavvia. EchoPad Control si riavvia da solo quando il suo file cambia.
# Solo per le copie installate in ~/.local/share/echopad: una copia di sviluppo non si tocca mai.
# Niente controlli con la modalita' offline, con Updates su Off e nella demo.
# ---------------------------------------------------------------------------
UPDATE_URL = os.environ.get("ECHOPAD_UPDATE_URL") or "https://api.github.com/repos/czmblu/echopad/releases/latest"


INSTALL_DIR = (os.path.join(os.environ.get("LOCALAPPDATA", ""), "EchoPad") if config.WINDOWS      # install.ps1
               else os.path.expanduser("~/.local/share/echopad"))


INSTALLED = os.path.realpath(config.APP_DIR) == os.path.realpath(INSTALL_DIR)


UPDATE_EVERY = 24 * 3600


_upd = {"latest": None, "asset": None, "sums": None, "page": "", "checked": 0.0, "state": "", "error": ""}


_upd_lock = threading.Lock()


def _ver(v):
    try:
        return tuple(int(x) for x in str(v).lstrip("v").split(".")[:3])
    except ValueError:
        return (0,)


def update_status():
    newer = bool(_upd["latest"]) and _ver(_upd["latest"]) > _ver(config.VERSION)
    return {"installed": INSTALLED, "version": config.VERSION, "latest": _upd["latest"], "available": newer,
            "state": _upd["state"], "error": _upd["error"], "checked": _upd["checked"]}


def _http_get(url, limit, accept=None):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "EchoPad-updater/" + config.VERSION,
                                               **({"Accept": accept} if accept else {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("download too big")
    return data


def update_check():
    """Chiede a GitHub l'ultima release. Manda solo la richiesta (nessun dato personale)."""
    if config.DEMO or not INSTALLED or config.offline() or settings._ui["cfg"].get("pcUpdate") == "off":
        return update_status()
    try:
        d = json.loads(_http_get(UPDATE_URL, 2_000_000, "application/vnd.github+json"))
        if d.get("draft") or d.get("prerelease"):
            raise ValueError("not a final release")
        ver = str(d.get("tag_name", "")).lstrip("v")
        assets = {a.get("name"): a.get("browser_download_url") for a in d.get("assets") or []}
        _upd.update(latest=ver, asset=assets.get(f"echopad-{ver}.tar.gz"), sums=assets.get("SHA256SUMS.txt"),
                    page=d.get("html_url", ""), checked=time.time(), error="")
    except Exception as e:
        _upd.update(checked=time.time(), error="Couldn't check: " + str(e)[:120])
    return update_status()


def _full_installed():
    """Echo installato dal pacchetto full (servizio echo-voice e venv): i suoi file si aggiornano insieme."""
    return config.HAS_ASSISTANT and echo_service.installed()


def _copy_in(src, dst):
    """Copia sicura: prima un file temporaneo accanto, poi lo scambio (mai un file a meta')."""
    tmp = dst + ".new"
    shutil.copyfile(src, tmp)
    shutil.copymode(src, tmp)
    os.replace(tmp, dst)


def update_apply():
    """Scarica, controlla e installa l'ultima release; alla fine EchoPad si riavvia. Gira in un thread."""
    import tarfile, tempfile, py_compile
    if not _upd_lock.acquire(blocking=False):
        return
    tmp = tempfile.mkdtemp(prefix="echopad-update-")
    try:
        st = update_status()
        if not INSTALLED or not st["available"] or not _upd["asset"] or not _upd["sums"]:
            raise ValueError("nothing to install")
        ver = _upd["latest"]
        name = f"echopad-{ver}.tar.gz"
        _upd.update(state="downloading", error="")
        data = _http_get(_upd["asset"], 200_000_000)
        sums = _http_get(_upd["sums"], 100_000).decode(errors="replace")
        want = next((ln.split()[0] for ln in sums.splitlines() if ln.split()[-1:] == [name]), None)
        if not want or hashlib.sha256(data).hexdigest() != want.lower():
            raise ValueError("the download doesn't match its checksum")
        _upd["state"] = "installing"
        arc = os.path.join(tmp, name)
        with open(arc, "wb") as f:
            f.write(data)
        with tarfile.open(arc) as t:
            for m in t.getmembers():             # niente percorsi strani nell'archivio
                if m.name.startswith(("/", "..")) or ".." in m.name.split("/") or not (m.isfile() or m.isdir()):
                    raise ValueError("unexpected file in the download: " + m.name)
            t.extractall(tmp)
        root = os.path.join(tmp, f"echopad-{ver}")
        light, echo_src = os.path.join(root, "light"), os.path.join(root, "full", "echo-voice")
        # tutto il Python nuovo deve compilare prima di toccare quello installato
        for root, _, names in os.walk(light):
            for n in names:
                if n.endswith(".py"):
                    py_compile.compile(os.path.join(root, n), doraise=True, cfile=os.path.join(tmp, "x.pyc"))
        # Echo (pacchetto full): file .py, modello di "Hey Echo", librerie nuove se servono, poi riparte
        if _full_installed() and os.path.isdir(echo_src):
            # le librerie di Echo (su Windows anche requirements-windows.txt): pip solo se gli elenchi cambiano
            names = ["requirements.txt"] + (["requirements-windows.txt"] if config.WINDOWS else [])
            reqs = [(os.path.join(root, "full", n), os.path.join(config.ASSISTANT_DIR, n)) for n in names]
            reqs = [(new, old) for new, old in reqs if os.path.exists(new)]
            changed = [new for new, old in reqs
                       if not os.path.exists(old) or open(new).read() != open(old).read()]
            if changed:
                _upd["state"] = "installing Echo's libraries"
                py = os.path.join(config.ASSISTANT_DIR, "venv", *(("Scripts", "python.exe") if config.WINDOWS
                                                                   else ("bin", "python")))
                args = [a for new, _ in reqs for a in ("-r", new)]
                r = subprocess.run([py, "-m", "pip", "install", "-q"] + args, capture_output=True, text=True,
                                   timeout=1800, creationflags=0x08000000 if config.WINDOWS else 0)
                if r.returncode != 0:
                    raise ValueError("Echo's libraries didn't install: run the full installer again")
                for new, old in reqs:
                    _copy_in(new, old)
            for f in os.listdir(echo_src):
                if f.endswith(".py"):
                    _copy_in(os.path.join(echo_src, f), os.path.join(config.ASSISTANT_DIR, f))
            model = os.path.join(echo_src, "models", "hey_echo.onnx")
            if os.path.exists(model):
                os.makedirs(os.path.join(config.ASSISTANT_DIR, "models"), exist_ok=True)
                _copy_in(model, os.path.join(config.ASSISTANT_DIR, "models", "hey_echo.onnx"))
            echo_service.restart()
        # Windows: librerie nuove dall'elenco requirements-windows.txt (facoltative: se non si installano si va avanti)
        req_new, req_old = os.path.join(light, "requirements-windows.txt"), os.path.join(INSTALL_DIR, "requirements-windows.txt")
        if config.WINDOWS and os.path.exists(req_new):
            old_req = open(req_old).read() if os.path.exists(req_old) else None
            if open(req_new).read() != old_req:
                _upd["state"] = "installing libraries"
                py = os.path.join(os.path.dirname(sys.executable), "python.exe")
                r = subprocess.run([py if os.path.exists(py) else sys.executable, "-m", "pip", "install", "--user", "-q",
                                    "--disable-pip-version-check", "--no-warn-script-location", "-r", req_new],
                                   capture_output=True, text=True, timeout=900, creationflags=0x08000000)
                if r.returncode == 0:
                    _copy_in(req_new, req_old)
        # EchoPad: l'app Android nuova, icone, EchoPad Control (che si riavvia da solo), e per ultimo echopad.py
        for f in os.listdir(light):
            if f.startswith("EchoPad-") and f.endswith(".apk"):
                for old in os.listdir(INSTALL_DIR):
                    if old.startswith("EchoPad-") and old.endswith(".apk"):
                        os.remove(os.path.join(INSTALL_DIR, old))
        for f in os.listdir(light):
            if f in ("echopad-control.py", "echopad.svg", "echopad.ico") or (f.startswith("echopad-") and f.endswith(".png")) \
                    or (f.startswith("EchoPad-") and f.endswith(".apk")):
                _copy_in(os.path.join(light, f), os.path.join(INSTALL_DIR, f))
        # il pacchetto echopadlib/ (Python e pagina): cartella nuova accanto, poi lo scambio
        new_lib, cur_lib, old_lib = (os.path.join(INSTALL_DIR, n) for n in ("echopadlib.new", "echopadlib", "echopadlib.old"))
        shutil.rmtree(new_lib, ignore_errors=True)
        shutil.rmtree(old_lib, ignore_errors=True)
        shutil.copytree(os.path.join(light, "echopadlib"), new_lib, ignore=shutil.ignore_patterns("__pycache__"))
        if os.path.isdir(cur_lib):
            os.replace(cur_lib, old_lib)
        os.replace(new_lib, cur_lib)
        shutil.rmtree(old_lib, ignore_errors=True)
        _copy_in(os.path.join(light, "echopad.py"), os.path.join(INSTALL_DIR, "echopad.py"))
        _upd["state"] = "restarting"
        print(f"EchoPad {ver} installed: restarting")
        try:                                    # riavvio voluto: EchoPad Control non avvisa
            open(os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "echopad-quiet"), "w").close()
        except OSError:
            pass
        threading.Timer(1.5, lambda: os.execv(sys.executable, [sys.executable, os.path.join(INSTALL_DIR, "echopad.py")])).start()
    except Exception as e:
        _upd.update(state="", error="Update failed: " + str(e)[:160])
        print("Update failed:", e)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        _upd_lock.release()


def watch_updates():
    time.sleep(90)                           # non subito all'avvio
    while True:
        if settings._ui["cfg"].get("pcUpdate") != "off" and not config.offline() and time.time() - _upd["checked"] > UPDATE_EVERY - 60:
            st = update_check()
            if st["available"] and settings._ui["cfg"].get("pcUpdate") == "auto":
                update_apply()
        time.sleep(600)
