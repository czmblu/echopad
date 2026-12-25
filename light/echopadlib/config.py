"""EchoPad: config (diviso da echopad.py l'01/12/2026)."""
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


# ---------------------------------------------------------------------------
# Configurazione (23/11/2026, per il rilascio pubblico): tutto quello che cambia da un PC all'altro sta in
# ~/.config/echopad/config.json, creato al primo avvio con i valori predefiniti (le chiavi nuove vengono
# aggiunte da sole). ECHOPAD_HOME cambia la cartella, ECHOPAD_PORT la porta (utile per una seconda copia di prova).
# ---------------------------------------------------------------------------
# cartella di EchoPad: quella di echopad.py (il pacchetto echopadlib/ ci sta dentro)
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_DIR = os.path.expanduser(os.environ.get("ECHOPAD_HOME") or "~/.config/echopad")


# Demo (01/12/2026): ECHOPAD_DEMO=1 = EchoPad virtuale di EchoPad Control quando sul PC non c'e' EchoPad.
# Solo su questo PC (127.0.0.1), niente Echo, niente internet, e nessun comando ha effetto: musica,
# notifiche e temperature sono finte. Va avviato con una ECHOPAD_HOME temporanea (lo fa EchoPad Control).
DEMO = os.environ.get("ECHOPAD_DEMO") == "1"
# Copia di prova (01/12/2026, tools/check_page.py): solo su 127.0.0.1, non legge ne' comanda lettori, volume,
# notifiche, OBS, giochi o routine del PC, e ogni comando risponde senza fare niente (come la demo).
TEST = os.environ.get("ECHOPAD_TEST") == "1"


CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
CACHE_DIR = os.path.join(CONFIG_DIR, "cache") if os.environ.get("ECHOPAD_HOME") else os.path.expanduser("~/.cache/echopad")


TOKEN_FILE = os.path.join(CONFIG_DIR, "token")


CFG_DEFAULT = {
    "port": 8765,
    "assistant": "auto",            # "auto" = usa Echo se e' installato in assistant_dir; "on" / "off" per forzare
    "assistant_dir": "~/echo-voice",
    "weather_city": "",          # vuoto = trovata da sola dalla connessione (weather_auto) o da Settings -> Weather
    "weather_auto": True,        # senza citta': posizione approssimativa dalla connessione internet
    "weather_lat": None,
    "weather_lon": None,
    "offline": False,
    "panel_anywhere": False,     # il pannello anche fuori casa, coi dati via Tailscale (18/12/2026); di base solo il Wi-Fi di casa            # modalita' offline: EchoPad (ed Echo) non contattano nessun servizio su internet
    "echo_adb": False,           # Echo Show con LineageOS (o Android) con ADB in rete: luminosita', audio, info
    "echo_ip": "",               # IP del dispositivo per ADB; vuoto = quello da cui si apre la pagina
    "steam_dir": "",             # vuoto = cercata da sola
    "gdlauncher_dir": "",        # vuoto = cercata da sola
    "prism_dir": "",             # Prism Launcher (Minecraft); vuoto = cercata da sola
    "obs_conf": "",              # file con host/port/password di obs-websocket; vuoto = ~/.config/echopad/obs.conf
    "apps": [],                  # app del pannello EchoPad (max 6, dal catalogo APP_CATALOG); vuoto = le prime installate
    # scorciatoie di Discord per la chiamata (Discord -> User Settings -> Keybinds), es. "ctrl+shift+m";
    # "RALT" = Alt destro / AltGr. Vuota = quel pulsante non c'e'.
    "discord_keys": {"mute": "", "deafen": "", "leave": ""},
    "desk_space": "medium",      # secondo schermo vero: testi small (1280x640), medium (960x480), large (768x384)
    "desk_side": "right",        # dove sta l'Echo rispetto al monitor: right o below
    "desk_mouse": 1.2,           # quanto accelera il mouse del PC sull'Echo, per 960 punti di larghezza (1 = niente)
    "desk_games_off": True,      # secondo schermo spento mentre si gioca (con due schermi il G-Sync non va)
    "desk_scale": "medium",      # grandezza delle app sul desktop dell'Echo: small (1x), medium (1,25x), large (1,5x)
}


def load_config():
    os.makedirs(CONFIG_DIR, exist_ok=True)
    cfg = dict(CFG_DEFAULT)
    try:
        with open(CONFIG_FILE) as f:
            data = json.load(f)
        if isinstance(data, dict):
            cfg.update({k: v for k, v in data.items() if k in CFG_DEFAULT})
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict) or set(CFG_DEFAULT) - set(data):
        try:
            save_config(cfg)
        except OSError:
            pass
    return cfg


def save_config(cfg):
    tmp = CONFIG_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=1)
    os.replace(tmp, CONFIG_FILE)


CFG = load_config()


if DEMO:
    CFG.update(assistant="off", offline=True, echo_adb=False, echo_ip="", weather_auto=False)


PORT = int(os.environ.get("ECHOPAD_PORT") or CFG["port"])


ASSISTANT_DIR = os.path.expanduser(CFG["assistant_dir"] or "~/echo-voice")


# Echo (assistente vocale, pacchetto completo) e' facoltativo: senza, le schede e le impostazioni che
# passano da lui (Echo, Timers, Agenda, voce, modalita') spariscono dalla pagina.
HAS_ASSISTANT = CFG["assistant"] == "on" or (CFG["assistant"] == "auto" and os.path.isfile(os.path.join(ASSISTANT_DIR, "echo_voice.py")))


ASSISTANT_TABS = ("assistant", "timers", "agenda")


def _first_dir(*cands):
    for c in cands:
        c = os.path.expanduser(c)
        if c and os.path.isdir(c):
            return c
    return os.path.expanduser(cands[-1])


# ---------------------------------------------------------------------------
# Sicurezza: un codice segreto casuale, salvato al primo avvio.
# Solo chi conosce l'indirizzo completo (con il codice) puo' usare il pannello.
# ---------------------------------------------------------------------------
def load_token():
    os.makedirs(CONFIG_DIR, exist_ok=True)
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE) as f:
            token = f.read().strip()
        if token:
            return token
    token = secrets.token_urlsafe(12)
    with open(TOKEN_FILE, "w") as f:
        f.write(token)
    os.chmod(TOKEN_FILE, 0o600)
    FIRST_RUN[0] = True                  # primo avvio: si apre da sola la pagina col QR code (vedi main)
    return token


FIRST_RUN = [False]


TOKEN = load_token()


def run(cmd, timeout=3):
    """Esegue un comando breve e ne restituisce l'output (o None se fallisce)."""
    try:
        # errors="replace": su Windows l'output dei comandi non e' sempre UTF-8 (es. ping in italiano, codepage 850),
        # e un carattere strano faceva fallire tutta la lettura; OSError: anche "non e' un programma valido" (19/12/2026)
        out = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)
        if out.returncode != 0:
            return None
        return out.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None


def launch(cmd):
    """Avvia un'app staccata dal pannello, cosi' resta aperta anche se EchoPad si chiude."""
    extra = ({"creationflags": 0x00000008 | 0x00000200} if os.name == "nt"     # DETACHED_PROCESS | NEW_PROCESS_GROUP
             else {"start_new_session": True})
    subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **extra,
    )


VERSION = "0.1.0"           # versione di EchoPad (crediti, /api/status)


# Windows (01/12/2026): le parti che su Linux usano programmi del sistema (playerctl, pactl, wmctrl, /proc...)
# su Windows passano da winsys.py (librerie di Windows via ctypes) o si spengono.
WINDOWS = os.name == "nt"
if WINDOWS:
    from . import winsys  # noqa: F401  (config.winsys negli altri moduli)

    # 06/12/2026: EchoPad gira con pythonw (senza console), e ogni programma a riga di comando che avvia
    # (nvidia-smi, adb, ffmpeg, ping...) apriva una finestra nera sua, nvidia-smi per sempre. Se chi chiama non
    # sceglie, nessuna finestra (CREATE_NO_WINDOW). Vale per subprocess.run e Popen di tutto EchoPad.
    _popen_init = subprocess.Popen.__init__

    def _popen_no_window(self, *args, **kw):
        if not kw.get("creationflags"):
            kw["creationflags"] = 0x08000000
        _popen_init(self, *args, **kw)
    subprocess.Popen.__init__ = _popen_no_window


def ffmpeg():
    """Percorso di ffmpeg (anteprime, durata e clip da 30 s), o None. Su Linux quello del sistema; su Windows, dove
    di solito non c'e', quello del pacchetto imageio-ffmpeg (requirements-windows.txt)."""
    p = shutil.which("ffmpeg")
    if not p and WINDOWS:
        try:
            import imageio_ffmpeg
            p = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            p = None
    return p


# Wayland (30/11/2026): wmctrl e xdotool vedono solo le finestre XWayland. Quello che non si puo' fare
# (portare davanti una finestra Wayland, mostrare il desktop) ripiega su altro o lo dice chiaro.
WAYLAND = os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))


def panel_anywhere():
    return bool(CFG.get("panel_anywhere"))


def offline():
    """Modalita' offline (28/11/2026, Settings -> Privacy): niente meteo, testi, posizione, durata da YouTube,
    ping. Il pannello parla solo col PC e il PC con nessun servizio esterno."""
    return bool(CFG.get("offline"))
