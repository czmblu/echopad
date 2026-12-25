"""EchoPad: notifications (diviso da echopad.py l'01/12/2026)."""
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

from . import app_buttons, config, icons, tabs, windowing

if config.WINDOWS:
    from . import winmedia


# ---------------------------------------------------------------------------
# Notifiche: Thunderbird, Discord, ZapZap (WhatsApp), Steam
# Si ascoltano le notifiche desktop sul D-Bus di sessione (lo stesso sistema che usa Cinnamon per i
# popup): un "monitor" Gio riceve ogni chiamata Notify con app, titolo e testo gia' separati.
# Le ultime NOTIF_KEEP restano in ~/.cache/echopad/notifications.json, cosi' sopravvivono ai riavvii.
# ---------------------------------------------------------------------------
NOTIF_FILE = os.path.join(config.CACHE_DIR, "notifications.json")


NOTIF_KEEP = 50          # oltre 50 le piu' vecchie si cancellano da sole (22/11/2026, prima 100)


# chiave: (nome mostrato, pezzi del nome dell'app che la riconoscono, comando, finestra)
# L'ordine conta: si prova dall'alto. "system" e "other" sono le ultime due: nel sistema finiscono
# aggiornamenti, Bluetooth, rete, batteria, file...; in "other" tutto il resto (col nome vero dell'app).
NOTIF_APPS = {
    "thunderbird": ("Thunderbird", ("thunderbird",), ["thunderbird"], {"class": "thunderbird"}),
    "discord":     ("Discord", ("discord",), app_buttons.APP_CATALOG["discord"][2], app_buttons.APP_CATALOG["discord"][3]),
    "zapzap":      ("WhatsApp", ("zapzap", "whatsapp"), app_buttons.APP_CATALOG["zapzap"][2], app_buttons.APP_CATALOG["zapzap"][3]),
    "steam":       ("Steam", ("steam",), [["steam", "steam://open/friends"]], {"class": "steam"}),
    "claude":      ("Claude", ("claude", "anthropic"), ["claude-desktop"], {"class": "claude"}),
    "telegram":    ("Telegram", ("telegram",), [["telegram-desktop"], ["flatpak", "run", "org.telegram.desktop"]],
                    {"class": "telegramdesktop"}),
    # Signal Desktop (26/11/2026, apt): app "Signal", desktop-entry "signal-desktop", finestra di classe "signal"
    "signal":      ("Signal", ("signal",), app_buttons.APP_CATALOG["signal"][2], app_buttons.APP_CATALOG["signal"][3]),
    "matrix":      ("Matrix", ("onlinechat", "mintchat", "matrix", "element"), ["mintchat"],
                    {"class": "webapp-onlinechat4519"}),
    "system":      ("System", ("cinnamon", "csd-", "mintupdate", "mintinstall", "update", "blueman", "bluetooth",
                               "networkmanager", "nm-applet", "network", "power", "battery", "nemo", "udisk",
                               "disk", "timeshift", "printer", "system", "warpinator", "screenshot", "driver",
                               # Windows: Impostazioni, Sicurezza di Windows, Esplora file, Windows Update
                               "windows.", "microsoft.windows", "immersivecontrolpanel", "defender",
                               "securitycenter", "explorer"),
                    None, None),
    "other":       ("Other", (), None, None),
}


NOTIF_IGNORE = {"assistant", "echopad"}


_notif_lock = threading.Lock()


_notif = {"items": [], "next": 1, "others": []}   # others: app sconosciute viste (per capire i nomi)


TAG_RE = re.compile(r"<[^>]+>")


def _notif_load():
    try:
        with open(NOTIF_FILE) as f:
            data = json.load(f)
        items = [i for i in data.get("items", []) if i.get("app") in NOTIF_APPS][-NOTIF_KEEP:]
        _notif.update(items=items, next=max([i["id"] for i in items] + [0]) + 1)
    except (OSError, ValueError, KeyError, TypeError):
        pass


def _notif_save():
    try:
        os.makedirs(os.path.dirname(NOTIF_FILE), exist_ok=True)
        tmp = NOTIF_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"items": _notif["items"]}, f)
        os.replace(tmp, NOTIF_FILE)
    except OSError:
        pass


def _notif_app(app_name, desktop=""):
    """Categoria della notifica, guardando il nome dell'app e il suo file .desktop (piu' affidabile)."""
    a = ((app_name or "") + " " + (desktop or "")).lower()
    if (app_name or "").strip().lower() in NOTIF_IGNORE:
        return None
    for key, (_, parts, _, _) in NOTIF_APPS.items():
        if any(p in a for p in parts):
            return key
    return "other"


def _clean(text, limit):
    import html
    text = html.unescape(TAG_RE.sub("", text or "")).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def add_notification(app_name, summary, body, icon="", desktop=""):
    key = _notif_app(app_name, desktop)
    title, text = _clean(summary, 120), _clean(body, 400)
    with _notif_lock:
        if key in ("other", "system"):   # per capire come si chiamano le app nuove
            name = "%s [%s]" % ((app_name or "?")[:40], (desktop or "")[:40])
            if name not in _notif["others"]:
                _notif["others"] = (_notif["others"] + [name])[-15:]
        if not key or not tabs._mods["notif"] or not (title or text):
            return                       # ignorata, scheda spenta dall'hub, o notifica vuota
        item = {"id": _notif["next"], "app": key, "title": title, "body": text, "t": time.time(), "seen": False}
        if key in ("other", "system"):
            item["name"] = (app_name or desktop or "?")[:40]
            # icona dell'app: dal nome dell'icona della notifica o dal file .desktop
            item["icons"] = [n for n in (icon, desktop, app_name) if n and icons.SAFE_NAME.match(n)][:3]
        _notif["items"].append(item)
        _notif["next"] += 1
        del _notif["items"][:-NOTIF_KEEP]
        _notif_save()


def watch_notifications():
    if config.WINDOWS:            # Windows: il centro notifiche (winmedia.py)
        if winmedia.AVAILABLE:
            winmedia.watch_notifications(add_notification)
        return
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
    except (ImportError, ValueError):
        return

    def on_message(conn, msg, incoming):
        # le chiamate in arrivo sono quelle spiate: si leggono e si scartano (un monitor non deve
        # rispondere). Tutto il resto (la richiesta BecomeMonitor e la sua risposta) deve passare.
        if not incoming or msg.get_message_type() != Gio.DBusMessageType.METHOD_CALL:
            return msg
        try:
            if msg.get_member() == "Notify" and msg.get_body() is not None:
                args = msg.get_body().unpack()
                hints = args[6] if isinstance(args[6], dict) else {}
                desktop = hints.get("desktop-entry") if isinstance(hints.get("desktop-entry"), str) else ""
                add_notification(args[0], args[3], args[4], args[2], desktop)
        except Exception:
            pass
        return None

    while True:
        try:
            addr = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
            conn = Gio.DBusConnection.new_for_address_sync(
                addr, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
                Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
            conn.add_filter(on_message)
            rule = "type='method_call',interface='org.freedesktop.Notifications',member='Notify'"
            conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus.Monitoring",
                           "BecomeMonitor", GLib.Variant("(asu)", ([rule], 0)), None,
                           Gio.DBusCallFlags.NONE, -1, None)
            loop = GLib.MainLoop()
            conn.connect("closed", lambda *a: loop.quit())
            loop.run()
        except Exception:
            pass
        time.sleep(5)


def notif_status():
    with _notif_lock:
        items = _notif["items"]
        return {"unread": 0 if not tabs._mods["notif"] else sum(1 for i in items if not i["seen"]),
                "last": items[-1]["id"] if items else 0, "count": len(items)}


def notif_list():
    with _notif_lock:
        items = [dict(i) for i in reversed(_notif["items"])]
        others = list(_notif["others"])
    for i in items:                      # "Sistema" e "Altro": l'icona della singola app, se si trova
        for name in i.pop("icons", []):
            url = icons.icon_url("player:" + name)
            if url:
                i["img"] = url
                break
    apps = {k: {"label": v[0], "img": icons.icon_url("app:" + k)} for k, v in NOTIF_APPS.items()}
    access = winmedia.notif_access if config.WINDOWS and winmedia.AVAILABLE else None
    return {"items": items, "apps": apps, "others": others, "access": access}


def notif_seen():
    with _notif_lock:
        changed = False
        for i in _notif["items"]:
            if not i["seen"]:
                i["seen"] = changed = True
        if changed:
            _notif_save()


def notif_clear(nid=None):
    with _notif_lock:
        _notif["items"] = [i for i in _notif["items"] if nid is not None and i["id"] != nid]
        _notif_save()


def notif_open(nid):
    with _notif_lock:
        item = next((i for i in _notif["items"] if i["id"] == nid), None)
        if item:
            item["seen"] = True
            _notif_save()
    if not item:
        raise KeyError(nid)
    label, _, cmd, rule = NOTIF_APPS[item["app"]]
    if config.WINDOWS:
        _win_open(item, label)
        return
    if cmd:
        windowing.open_app(label, cmd, rule)
        return
    # "Sistema" e "Altro": se l'app ha una finestra aperta la porta in primo piano
    name = item.get("name", "")
    for cls in {name.lower(), name.lower().split()[0] if name.strip() else ""} - {""}:
        wid = windowing.find_window({"class": cls})
        if wid:
            windowing.activate_window(wid)
            return
    raise RuntimeError(f"No window to open for {name or label}")


def _win_open(item, label):
    """Windows: l'app della notifica in primo piano (o avviata, se e' nel catalogo del pannello)."""
    key = item["app"]
    if key in app_buttons.WIN_APPS:
        windowing.win_open_app(key)
        return
    name = (item.get("name") or label).lower()
    words = [w for w in name.replace(".", " ").split() if len(w) > 2]
    for w in config.winsys.windows():
        if w["exe"] and (w["exe"] in name or any(x in w["exe"] for x in words)):
            config.winsys.activate(w["id"])
            return
    raise RuntimeError(f"No window to open for {item.get('name') or label}")


_notif_load()
