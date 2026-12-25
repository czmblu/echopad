"""EchoPad: windowing (diviso da echopad.py l'01/12/2026)."""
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

from . import app_buttons, config, icons, obs, tabs


# ---------------------------------------------------------------------------
# Finestre gia' aperte (X11, tramite wmctrl)
# ---------------------------------------------------------------------------
WC_PATH = "/org/gnome/Shell/Extensions/Windows"   # estensione GNOME "Window Calls"


def _wayland_windows():
    """Finestre Wayland (30/11/2026). GNOME non lascia vedere ne' attivare le finestre ai programmi: serve
    l'estensione "Window Calls" (window-calls@domandoman.xyz). Su KDE si usa kdotool, se c'e'.
    Restituisce [(id, classi, titolo)]; gli id cominciano con "wc:" o "kd:"."""
    out = config.run(["gdbus", "call", "--session", "--dest", "org.gnome.Shell", "--object-path", WC_PATH,
               "--method", "org.gnome.Shell.Extensions.Windows.List"], timeout=3)
    if out and "'" in out:
        try:
            items = json.loads(out[out.index("'") + 1:out.rindex("'")])
            return [("wc:%d" % int(w["id"]), {str(w.get(k) or "").lower() for k in ("wm_class", "wm_class_instance")} - {""},
                     str(w.get("title") or "")) for w in items]
        except (ValueError, KeyError, TypeError):
            pass
    if shutil.which("kdotool"):
        wins = []
        for wid in (config.run(["kdotool", "search", "--class", "."], timeout=3) or "").split():
            cls = (config.run(["kdotool", "getwindowclassname", wid], timeout=2) or "").lower()
            wins.append(("kd:" + wid, set(cls.split(".")) | {cls}, config.run(["kdotool", "getwindowname", wid], timeout=2) or ""))
        return wins
    return []


def wayland_can_raise():
    """Su Wayland c'e' un modo per portare davanti le finestre (Window Calls o kdotool)?"""
    out = config.run(["gdbus", "introspect", "--session", "--dest", "org.gnome.Shell", "--object-path", WC_PATH],
              timeout=3) or ""
    return "org.gnome.Shell.Extensions.Windows" in out or bool(shutil.which("kdotool"))


# ---- Windows (01/12/2026) ----
def _win_run_options(app_id):
    """Modi di avviare l'app su Windows, solo quelli installati: [("cmd", lista, cartella) | ("url", indirizzo)]."""
    out = []
    for opt in app_buttons.WIN_APPS.get(app_id, {}).get("run", []):
        if isinstance(opt, str):                                    # indirizzo: steam://, whatsapp:, https://
            if opt.startswith("http") or _win_protocol(opt.split(":")[0]):
                out.append(("url", opt, None))
            continue
        cmd, cwd = (opt["cmd"], opt.get("cwd")) if isinstance(opt, dict) else (opt, None)
        cmd = [os.path.expandvars(c) for c in cmd]
        if os.path.isfile(cmd[0]) or (not os.path.dirname(cmd[0]) and shutil.which(cmd[0])):
            out.append(("cmd", cmd, os.path.expandvars(cwd) if cwd else None))
    return out


def _win_protocol(name):
    """Un'app ha registrato il suo tipo di indirizzo (steam:, spotify:, whatsapp:)?"""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, name) as k:
            winreg.QueryValueEx(k, "URL Protocol")
        return True
    except OSError:
        return False


def _win_find(app_id):
    spec = app_buttons.WIN_APPS.get(app_id, {})
    if not spec.get("exe"):
        return None
    wins = [w for w in config.winsys.windows() if w["exe"] in spec["exe"]]
    if "title" in spec:
        wins = [w for w in wins if spec["title"].lower() in w["title"].lower()]
    if "avoid" in spec:
        wins = [w for w in wins if spec["avoid"].lower() not in w["title"].lower()] or wins
    return wins[0]["id"] if wins else None


def win_open_app(app_id):
    """Windows: porta davanti la finestra dell'app, o la avvia."""
    hwnd = _win_find(app_id)
    if hwnd:
        config.winsys.activate(hwnd)
        return
    opts = _win_run_options(app_id)
    if not opts:
        raise RuntimeError(f"{app_buttons.APP_CATALOG[app_id][0]} is not installed")
    kind, what, cwd = opts[0]
    if kind == "url":
        config.winsys.open_path(what)
    else:
        # un terminale (powershell, cmd) vuole la sua console (CREATE_NEW_CONSOLE), le app grafiche niente
        console = os.path.basename(what[0]).lower() in ("powershell.exe", "cmd.exe", "pwsh.exe")
        subprocess.Popen(what, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=0x00000010 if console else 0x00000008 | 0x00000200)


def activate_window(wid):
    """Porta davanti una finestra trovata da list_windows (X11, XWayland, Window Calls o kdotool)."""
    if wid.startswith("wc:"):
        return config.run(["gdbus", "call", "--session", "--dest", "org.gnome.Shell", "--object-path", WC_PATH,
                    "--method", "org.gnome.Shell.Extensions.Windows.Activate", wid[3:]], timeout=3) is not None
    if wid.startswith("kd:"):
        return config.run(["kdotool", "windowactivate", wid[3:]], timeout=3) is not None
    return config.run(["wmctrl", "-i", "-a", wid]) is not None


def list_windows():
    """Elenco di (id, classi, titolo) delle finestre aperte (su Wayland anche quelle native, se si puo')."""
    out = config.run(["wmctrl", "-l", "-x"]) if shutil.which("wmctrl") else None
    wins = _wayland_windows() if config.WAYLAND else []
    native = list(wins)
    if not out:
        return wins
    for line in out.splitlines():
        # formato: <id> <desktop> <istanza.classe> <host> <titolo>
        parts = line.split(None, 4)
        if len(parts) < 4:
            continue
        classes = set(parts[2].lower().split("."))
        title = parts[4] if len(parts) > 4 else ""
        if not any(classes & c and title == t for _, c, t in native):   # Window Calls vede anche le XWayland
            wins.append((parts[0], classes, title))
    return wins


def find_window(rule):
    matches = []
    for wid, classes, title in list_windows():
        if rule["class"] not in classes:
            continue
        if "title" in rule and rule["title"].lower() not in title.lower():
            continue
        matches.append((wid, title))
    if not matches:
        return None
    if "avoid" in rule:
        preferred = [m for m in matches if rule["avoid"].lower() not in m[1].lower()]
        if preferred:
            return preferred[0][0]
    return matches[0][0]


def raise_media(host):
    """Se un lettore sta riproducendo da `host` (anche in una scheda dietro),
    gli chiede di portarsi in primo piano (MPRIS Raise): Firefox passa a quella scheda."""
    if not shutil.which("playerctl") or not shutil.which("gdbus"):
        return False
    out = config.run(["playerctl", "-l"])
    if not out:
        return False
    for name in out.splitlines():
        name = name.strip()
        if not icons.SAFE_NAME.match(name):
            continue
        url = config.run(["playerctl", "-p", name, "metadata", "xesam:url"]) or ""
        if (urlparse(url).hostname or "") != host:
            continue
        done = config.run(["gdbus", "call", "--session",
                    "--dest", "org.mpris.MediaPlayer2." + name,
                    "--object-path", "/org/mpris/MediaPlayer2",
                    "--method", "org.mpris.MediaPlayer2.Raise"])
        if done is not None:
            return True
    return False


def pick_command(cmd):
    """Restituisce il primo comando installato (cmd puo' essere una lista di alternative)."""
    options = cmd if isinstance(cmd[0], list) else [cmd]
    for option in options:
        if "flatpak" in option and "run" in option:
            app = option[option.index("run") + 1] if option.index("run") + 1 < len(option) else ""
            if shutil.which("flatpak") and any(os.path.isdir(os.path.join(d, app)) for d in
                                               ("/var/lib/flatpak/app", os.path.expanduser("~/.local/share/flatpak/app"))):
                return option
            continue
        if shutil.which(option[0]):
            return option
    return None


def app_installed(app_id):
    if config.WINDOWS:
        return app_id in app_buttons.APP_CATALOG and bool(_win_run_options(app_id))
    return app_id in app_buttons.APP_CATALOG and pick_command(app_buttons.APP_CATALOG[app_id][2]) is not None


def set_apps(ids=None):
    """Sceglie le app del pannello (al massimo 6): quelle della config o le prime installate."""
    ids = [i for i in (config.CFG.get("apps") if ids is None else ids) or [] if i in app_buttons.APP_CATALOG]
    if not ids:
        ids = [i for i in app_buttons.APP_DEFAULT_ORDER if app_installed(i)][:6]
    app_buttons.APPS.clear()
    app_buttons.APPS.update((i, app_buttons.APP_CATALOG[i]) for i in list(dict.fromkeys(ids))[:6])


def save_apps(ids):
    ids = [i for i in dict.fromkeys(ids or []) if i in app_buttons.APP_CATALOG][:6]
    config.CFG["apps"] = ids
    config.save_config(config.CFG)
    set_apps()
    return list(app_buttons.APPS)


set_apps()


MULTI_WINDOW_APPS = {"firefox", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "nemo",
                     "nautilus", "dolphin", "thunar", "caja", "pcmanfm", "gnome-terminal", "konsole",
                     "x-terminal-emulator", "code"}


def open_app(label, cmd, rule):
    """Porta in primo piano la finestra dell'app, o la avvia se non e' aperta."""
    if rule:
        if not shutil.which("wmctrl") and not config.WAYLAND:
            raise RuntimeError("wmctrl missing: sudo apt install wmctrl")
        wid = find_window(rule)
        if wid:
            activate_window(wid)  # porta la finestra in primo piano
            return
        if rule.get("media_host") and raise_media(rule["media_host"]):
            return  # era in una scheda dietro: Firefox ci e' passato da solo
    chosen = pick_command(cmd)
    if not chosen:
        raise RuntimeError(f"{label} is not installed")
    # Wayland senza Window Calls/kdotool: le finestre native non si vedono. Browser, file e terminale gia'
    # aperti si aprirebbero un'altra volta (finestra doppia): meglio dirlo. Le altre app (Discord, Steam,
    # Telegram...) se rilanciate mostrano da sole la finestra che hanno.
    if config.WAYLAND and chosen and os.path.basename(chosen[0]) in MULTI_WINDOW_APPS and not wayland_can_raise() \
            and config.run(["pgrep", "-x", os.path.basename(chosen[0])[:15]]):
        raise RuntimeError(f"{label} is already open. On Wayland EchoPad can't bring windows to the front: "
                           "see the README (Window Calls on GNOME, kdotool on KDE)")
    config.launch(chosen)


def do_action(action_id):
    if not tabs._mods["pad"]:
        raise RuntimeError("EchoPad is off")
    if config.WINDOWS and action_id in app_buttons.APP_CATALOG:
        win_open_app(action_id)
        return
    if action_id in app_buttons.APP_CATALOG:
        label, _, cmd, rule = app_buttons.APP_CATALOG[action_id]
        open_app(label, cmd, rule)
        return
    if action_id in obs.MEDIA_ACTIONS:
        obs.MEDIA_ACTIONS[action_id]()
        return
    raise KeyError(action_id)
