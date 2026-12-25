"""EchoPad: icons (diviso da echopad.py l'01/12/2026)."""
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

from . import config


# ---------------------------------------------------------------------------
# Icone delle app, prese da quelle gia' installate sul PC
#   "app:<id>"    -> icona di un pulsante (vedi APP_ICONS)
#   "site:<host>" -> icona di un sito, presa dalla cache delle icone di Firefox
#   "player:<n>"  -> icona di sistema di un lettore (spotify, vlc, ...)
# ---------------------------------------------------------------------------
APP_ICONS = {
    "firefox":  ["firefox"],
    "ytmusic":  "site:music.youtube.com",
    "discord":  ["discord", "com.discordapp.Discord"],
    "obs":      ["com.obsproject.Studio", "obs"],
    "zapzap":   ["site:web.whatsapp.com", "com.rtosta.zapzap"],
    "spotify":  ["spotify-client", "spotify", "com.spotify.Client"],
    "chrome":   ["google-chrome"],
    "code":     ["code", "com.visualstudio.code", "visual-studio-code"],
    "terminal": ["utilities-terminal", "org.gnome.Terminal"],
    "files":    ["folder"],   # la cartella del tema di icone di Mint
    "thunderbird": ["thunderbird", "org.mozilla.Thunderbird"],
    "steam":    ["steam"],
    "claude":   ["claude-desktop", "com.anthropic.Claude"],
    "telegram": ["telegram", "org.telegram.desktop", "telegram-desktop"],
    "signal":   ["signal-desktop", "org.signal.Signal"],
    "matrix":   ["mintchat", "webapp-OnlineChat4519", "im.riot.Riot", "element"],
    "system":   ["preferences-system", "applications-system", "cinnamon-preferences-system"],
    "other":    ["preferences-desktop-notification", "dialog-information"],
}


HOME = os.path.expanduser("~")


ICON_DIRS = [
    os.path.join(HOME, ".local/share/icons/hicolor"),
    os.path.join(HOME, ".local/share/flatpak/exports/share/icons/hicolor"),
    "/var/lib/flatpak/exports/share/icons/hicolor",
    "/usr/share/icons/hicolor",
]


ICON_SIZES = ["256x256", "512x512", "128x128", "scalable", "96x96", "64x64", "48x48"]


FIREFOX_DIRS = [
    os.path.join(HOME, ".mozilla/firefox"),
    os.path.join(HOME, "snap/firefox/common/.mozilla/firefox"),
    os.path.join(HOME, ".var/app/org.mozilla.firefox/.mozilla/firefox"),
]


SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,80}$")


SAFE_HOST = re.compile(r"^[a-z0-9.-]{1,120}$")


_icon_cache = {}            # id -> (scadenza, (bytes, tipo) o None)


_icon_lock = threading.Lock()


def _mime(data):
    head = data[:64].lstrip()
    if data.startswith(b"\x89PNG"):
        return "image/png"
    if data.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"\x00\x00\x01\x00"):
        return "image/x-icon"
    if head.startswith(b"<svg") or head.startswith(b"<?xml"):
        return "image/svg+xml"
    return None


_theme_dirs_cache = None


def _theme_dirs():
    """Cartelle del tema di icone attivo (es. Mint-Y-Blue) e dei temi da cui eredita."""
    global _theme_dirs_cache
    if _theme_dirs_cache is not None:
        return _theme_dirs_cache
    theme = None
    for schema in ("org.cinnamon.desktop.interface", "org.gnome.desktop.interface"):
        out = config.run(["gsettings", "get", schema, "icon-theme"])
        if out:
            theme = out.strip().strip("'\"")
            break
    queue, dirs, seen = [theme or "Mint-Y"], [], set()
    while queue and len(seen) < 6:
        name = queue.pop(0)
        if not name or name in seen or not SAFE_NAME.match(name):
            continue
        seen.add(name)
        for root in (os.path.join(HOME, ".icons"), os.path.join(HOME, ".local/share/icons"),
                     "/usr/share/icons"):
            path = os.path.join(root, name)
            if not os.path.isdir(path):
                continue
            dirs.append(path)
            try:
                with open(os.path.join(path, "index.theme")) as f:
                    for line in f:
                        if line.startswith("Inherits="):
                            queue += [t.strip() for t in line[9:].split(",")]
            except OSError:
                pass
    _theme_dirs_cache = dirs
    return dirs


def _theme_icon_paths(name):
    """File <name>.png/.svg del tema attivo: prima il tema scelto (es. Mint-Y-Blue),
    poi quelli da cui eredita; dentro ogni tema, prima SVG o la misura piu' grande."""
    result = []
    for base in _theme_dirs():
        found = []
        for dirpath, _, files in os.walk(base):
            for ext in (".svg", ".png"):
                if name + ext in files:
                    sizes = [int(n) for n in re.findall(r"\d+", dirpath[len(base):])] or [0]
                    score = 10_000 if ext == ".svg" else max(sizes)
                    found.append((score, os.path.join(dirpath, name + ext)))
        result += [p for _, p in sorted(found, reverse=True)]
    return result


def _system_icon(names):
    """Cerca un'icona di sistema (PNG o SVG): icone ufficiali delle app, poi il tema attivo."""
    for name in names:
        if not SAFE_NAME.match(name):
            continue
        candidates = []
        for base in ICON_DIRS:
            for size in ICON_SIZES:
                candidates += [os.path.join(base, size, "apps", name + ext)
                               for ext in (".png", ".svg")]
        candidates += [os.path.join("/usr/share/pixmaps", name + ext) for ext in (".png", ".svg")]
        # prima le icone ufficiali; il tema si esplora solo se servono
        for group in (candidates, None):
            for path in (group if group is not None else _theme_icon_paths(name)):
                if not os.path.isfile(path):
                    continue
                try:
                    with open(path, "rb") as f:
                        data = f.read()
                except OSError:
                    continue
                mime = _mime(data)
                if mime:
                    return data, mime
    return None


DESKTOP_DIRS = [
    os.path.join(HOME, ".local/share/applications"),
    os.path.join(HOME, ".local/share/flatpak/exports/share/applications"),
    "/var/lib/flatpak/exports/share/applications",
    "/usr/local/share/applications",
    "/usr/share/applications",
]


def _desktop_icon(player):
    """Icona dal file .desktop del lettore (07/12/2026): nome del file, Name= o StartupWMClass=."""
    if config.WINDOWS or len(player) < 3:
        return None
    best = []                            # (bonta', icona): 0 = nome del file uguale, 1 = Name=, 2 = solo contiene
    for base in DESKTOP_DIRS:
        try:
            names = os.listdir(base)
        except OSError:
            continue
        for fname in names:
            if not fname.endswith(".desktop"):
                continue
            stem = fname[:-8].lower()
            try:
                with open(os.path.join(base, fname), encoding="utf-8", errors="replace") as f:
                    text = f.read(20000)
            except OSError:
                continue
            entry = text.split("[Desktop Entry]", 1)[-1].split("\n[", 1)[0]
            fields = dict(line.split("=", 1) for line in entry.splitlines() if "=" in line and not line.startswith("#"))
            icon, wm = fields.get("Icon", "").strip(), fields.get("StartupWMClass", "").strip().lower()
            if not icon:
                continue
            if stem == player or stem.endswith("." + player):
                rank = 0
            elif fields.get("Name", "").strip().lower() == player or wm == player or wm.endswith("." + player):
                rank = 1
            elif player in stem or player in wm:
                rank = 2
            else:
                continue
            best.append((rank, icon))
    for _, icon in sorted(best):
        if icon.startswith("/"):
            try:
                if os.path.getsize(icon) < 4_000_000:
                    with open(icon, "rb") as f:
                        data = f.read()
                    if _mime(data):
                        return data, _mime(data)
            except OSError:
                pass
        else:
            found = _system_icon([icon])
            if found:
                return found
    return None


def _firefox_favicon(host):
    """Icona di un sito dalla cache di Firefox (favicons.sqlite), la piu' grande."""
    import glob
    import sqlite3
    import tempfile
    dbs = []
    for base in FIREFOX_DIRS:
        dbs += glob.glob(os.path.join(base, "*", "favicons.sqlite"))
    dbs.sort(key=os.path.getmtime, reverse=True)
    for db in dbs:
        # Firefox tiene il file bloccato: si legge una copia
        with tempfile.TemporaryDirectory() as tmp:
            try:
                for suffix in ("", "-wal"):
                    if os.path.exists(db + suffix):
                        shutil.copy(db + suffix, os.path.join(tmp, "f.sqlite" + suffix))
                con = sqlite3.connect(os.path.join(tmp, "f.sqlite"))
                rows = con.execute(
                    "SELECT i.data FROM moz_icons i "
                    "JOIN moz_icons_to_pages ip ON ip.icon_id = i.id "
                    "JOIN moz_pages_w_icons p ON p.id = ip.page_id "
                    "WHERE p.page_url LIKE ? AND i.data IS NOT NULL "
                    "ORDER BY i.width DESC", (f"https://{host}/%",)).fetchall()
                if not rows:
                    rows = con.execute(
                        "SELECT data FROM moz_icons WHERE icon_url LIKE ? AND data IS NOT NULL "
                        "ORDER BY width DESC", (f"https://{host}/%",)).fetchall()
                con.close()
            except (OSError, sqlite3.Error):
                continue
        for (data,) in rows:
            mime = _mime(data)
            if mime:
                return data, mime
    return None


CUSTOM_ICONS = os.path.join(config.CONFIG_DIR, "icons")


def _custom_icon(app_id):
    """Immagine scelta da te: ~/.config/echopad/icons/<app>.png (o .svg, .jpg, .webp)."""
    for ext in (".png", ".svg", ".jpg", ".webp"):
        path = os.path.join(CUSTOM_ICONS, app_id + ext)
        if os.path.isfile(path):
            try:
                with open(path, "rb") as f:
                    data = f.read()
            except OSError:
                continue
            mime = _mime(data)
            if mime:
                return data, mime
    return None


def get_icon(icon_id):
    """(bytes, tipo) dell'icona, oppure None. I risultati restano in memoria."""
    now = time.monotonic()
    with _icon_lock:
        hit = _icon_cache.get(icon_id)
        if hit and hit[0] > now:
            return hit[1]
    kind, _, value = icon_id.partition(":")
    result = None
    if kind == "app" and value in APP_ICONS:
        result = _custom_icon(value)  # un'immagine tua ha sempre la precedenza
        spec = APP_ICONS[value]
        for item in ([spec] if isinstance(spec, str) else spec):
            if result:
                break
            # "site:..." = icona di un sito; altrimenti nome di un'icona di sistema
            result = get_icon(item) if ":" in item else _system_icon([item])
    elif kind == "site" and SAFE_HOST.match(value):
        result = _firefox_favicon(value)
    elif kind == "player" and SAFE_NAME.match(value):
        # il lettore puo' chiamare la sua icona in un altro modo (Mornye: "mornye" -> com.zarz.mornye)
        result = _system_icon([value, value.lower()]) or _desktop_icon(value.lower())
    # trovata: tienila 10 minuti; non trovata: riprova tra 1 minuto
    with _icon_lock:
        _icon_cache[icon_id] = (now + (600 if result else 60), result)
    return result


def icon_url(icon_id):
    found = get_icon(icon_id)
    if not found:
        return None
    # "v" cambia quando cambia l'immagine: cosi' l'Echo non usa una vecchia copia
    import hashlib
    return f"/icon?id={icon_id}&v={hashlib.md5(found[0]).hexdigest()[:8]}"


def source_icon(player_name, url):
    """Icona di chi sta riproducendo: il sito (se e' il browser) o il lettore."""
    player = player_name.split(".")[0].lower()
    if player in ("firefox", "chromium", "chrome", "brave") and url:
        host = urlparse(url).hostname or ""
        if SAFE_HOST.match(host):
            found = icon_url("site:" + host)
            if found:
                return found
        return icon_url("app:firefox") if player == "firefox" else None
    return icon_url("player:" + player) if player else None
