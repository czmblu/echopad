"""EchoPad: settings (diviso da echopad.py l'01/12/2026)."""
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
# Impostazioni (schermata Settings, ingranaggio nella barra in basso)
# Interfaccia in ~/.config/echopad/settings.json (uguale per la pagina dell'Echo e quella del PC);
# la voce di Echo in ~/echo-voice/voce.json, che Echo rilegge da solo.
# ---------------------------------------------------------------------------
SETTINGS_FILE = os.path.join(config.CONFIG_DIR, "settings.json")


ASSISTANT_VOICE_FILE = os.path.join(config.ASSISTANT_DIR, "voce.json")


ASSISTANT_VOICES_DIR = os.path.join(config.ASSISTANT_DIR, "voices")


UI_TABS = ("pad", "music", "assistant", "notif", "timers", "weather", "info", "obs", "games", "pc", "routines",
           "play", "recs", "agenda", "desk", "security")


UI_THEMES = ("arc", "cobalt", "orange", "silver")


VIZ_STYLES = ("bars", "line", "twist", "dots", "blob")   # anello della musica (11/12/2026)
CORE_STYLES = ("halo", "reactor")      # centro: Halo (predefinito) o il vecchio reattore


REACTOR_BIG = ("time", "seconds", "date", "cpu", "none")


REACTOR_SMALL = ("none", "date", "day", "song", "temps", "modes")


# 10/12/2026: predefiniti nuovi: tema Cobalt che non cambia colore con le modalita', anello musica acceso
UI_DEFAULT = {"theme": "cobalt", "modeColors": False, "themeReactive": False, "order": list(UI_TABS),
              "reactorBig": "time", "reactorSmall": "none", "coreStyle": "halo",
              # Echo di notte: orologio scuro dopo nightIdle minuti senza tocchi e luminosita' nightBri (%)
              "nightOn": False, "nightFrom": "23:00", "nightTo": "07:00", "nightIdle": 3, "nightBri": 3,
              "playAuto": True,       # la scheda di gioco si apre da sola quando parte un gioco
              "animSpeed": 1,         # velocita' di tutte le transizioni: 1x, 2x o 3x
              "hidden": [],           # schede nascoste dall'hub (restano accese; si rimostrano da Settings -> Tabs)
              "viz": "on",            # musica intorno al centro: off, on, intense (pulsa a tempo)
              "vizStyle": "bars",     # disegno dell'anello: bars, line, twist, dots, blob
              "vizColor": "theme",    # colore: theme (del tema), prism (iridescente), reactive (prisma col volume)
              "momentPage": False,    # all'accensione l'hub apre la pagina "del momento" (meteo la mattina, musica la sera)
              "vizSpin": False,       # l'anello gira piano (piu' veloce con la musica); spento = fermo
              "vizBass": "bottom",    # dove stanno i bassi nell'anello: bottom (in basso, predefinito) o top
              "beatSync": 130,        # ms di anticipo dei battiti previsti (cattura, analisi, rete e schermo)
              "layout": "minimal",    # minimal (solo il centro) o detailed (dati dal vivo intorno)
              "appUpdate": "auto",    # app Android: auto (da sola), ask (chiede), off
              "pcUpdate": "auto"}     # EchoPad sul PC (e Echo) dalle release di GitHub: auto, ask, off


VOICE_DEFAULT = {"voice": "en_GB-northern_english_male-medium", "speaker": None, "speed": 0.9, "effect": 1.0}


def _clean_ui(d):
    out = dict(UI_DEFAULT)
    if d.get("theme") in UI_THEMES:
        out["theme"] = d["theme"]
    if isinstance(d.get("themeReactive"), bool):     # tema che diventa Prism con la musica (solo con Intense)
        out["themeReactive"] = d["themeReactive"]
    if isinstance(d.get("modeColors"), bool):
        out["modeColors"] = d["modeColors"]
    order = [t for t in (d.get("order") or []) if t in UI_TABS]
    order = list(dict.fromkeys(order))
    out["order"] = order + [t for t in UI_TABS if t not in order]   # schede nuove in fondo
    if d.get("viz") in ("off", "on", "intense"):
        out["viz"] = d["viz"]
    if d.get("vizStyle") in VIZ_STYLES:
        out["vizStyle"] = d["vizStyle"]
    if d.get("vizColor") in ("theme", "prism", "reactive"):
        out["vizColor"] = d["vizColor"]
    if d.get("appUpdate") in ("auto", "ask", "off"):
        out["appUpdate"] = d["appUpdate"]
    if d.get("pcUpdate") in ("auto", "ask", "off"):
        out["pcUpdate"] = d["pcUpdate"]
    if d.get("layout") in ("minimal", "detailed"):
        out["layout"] = d["layout"]
    out["hidden"] = list(dict.fromkeys(t for t in (d.get("hidden") or []) if t in UI_TABS))
    if d.get("coreStyle") in CORE_STYLES:
        out["coreStyle"] = d["coreStyle"]
    if d.get("reactorBig") in REACTOR_BIG:
        out["reactorBig"] = d["reactorBig"]
    if d.get("reactorSmall") in REACTOR_SMALL:
        out["reactorSmall"] = d["reactorSmall"]
    if isinstance(d.get("nightOn"), bool):
        out["nightOn"] = d["nightOn"]
    if d.get("vizBass") in ("top", "bottom"):
        out["vizBass"] = d["vizBass"]
    if isinstance(d.get("momentPage"), bool):
        out["momentPage"] = d["momentPage"]
    if isinstance(d.get("vizSpin"), bool):
        out["vizSpin"] = d["vizSpin"]
    if isinstance(d.get("playAuto"), bool):
        out["playAuto"] = d["playAuto"]
    if d.get("animSpeed") in (1, 2, 3):
        out["animSpeed"] = d["animSpeed"]
    for k in ("nightFrom", "nightTo"):
        if isinstance(d.get(k), str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", d[k]):
            out[k] = d[k]
    for k, lo, hi in (("nightIdle", 1, 60), ("nightBri", 0, 100), ("beatSync", -300, 400)):
        try:
            out[k] = max(lo, min(hi, int(d.get(k, out[k]))))
        except (TypeError, ValueError):
            pass
    return out


def _load_ui():
    try:
        with open(SETTINGS_FILE) as f:
            return _clean_ui(json.load(f))
    except (OSError, ValueError, AttributeError):
        return dict(UI_DEFAULT)


_ui = {"cfg": _load_ui(), "rev": int(time.time())}


_settings_lock = threading.Lock()


def assistant_voices():
    """Voci inglesi di Piper in ~/echo-voice/voices (Echo parla solo inglese); per le voci con piu'
    parlanti, una voce per parlante."""
    out = []
    try:
        names = sorted(f[:-10] for f in os.listdir(ASSISTANT_VOICES_DIR) if f.endswith(".onnx.json"))
    except OSError:
        names = []
    for name in names:
        if not name.startswith("en_") or not os.path.exists(os.path.join(ASSISTANT_VOICES_DIR, name + ".onnx")):
            continue
        try:
            with open(os.path.join(ASSISTANT_VOICES_DIR, name + ".onnx.json")) as f:
                meta = json.load(f)
        except (OSError, ValueError):
            continue
        parts = name.split("-")
        base = parts[1].replace("_", " ").title() if len(parts) > 1 else name
        accent = parts[0].split("_")[-1] if parts else ""
        quality = parts[2] if len(parts) > 2 else ""
        spk = meta.get("speaker_id_map") or {}
        if spk and int(meta.get("num_speakers") or 1) > 1:
            for who, sid in sorted(spk.items(), key=lambda kv: kv[1]):
                out.append({"voice": name, "speaker": int(sid), "label": who.replace("_", " ").title(),
                            "sub": base + " · " + accent})
        else:
            out.append({"voice": name, "speaker": None, "label": base, "sub": accent + " · " + quality})
    for v in out:
        nice = VOICE_NAMES.get((v["voice"], v["speaker"]))
        if nice:
            v["label"], v["sub"] = nice
    return out


# nomi piu' chiari per le voci gia' installate (le altre prendono il nome dal file)
VOICE_NAMES = {
    ("en_GB-northern_english_male-medium", None): ("Northern", "male · original"),
    ("en_GB-alan-medium", None): ("Alan", "male · Scottish"),
    ("en_GB-semaine-medium", 1): ("Spike", "male · gruff"),
    ("en_GB-semaine-medium", 2): ("Obadiah", "male · gloomy"),
    ("en_GB-semaine-medium", 0): ("Prudence", "female · calm"),
    ("en_GB-semaine-medium", 3): ("Poppy", "female · cheerful"),
}


def assistant_voice_cfg():
    d = dict(VOICE_DEFAULT)
    try:
        with open(ASSISTANT_VOICE_FILE) as f:
            d.update({k: v for k, v in json.load(f).items() if k in VOICE_DEFAULT})
    except (OSError, ValueError, AttributeError):
        pass
    return d


def settings_all():
    return {"ui": _ui["cfg"], "rev": _ui["rev"], "voice": assistant_voice_cfg(), "voices": assistant_voices()}


def save_settings(data):
    if not isinstance(data, dict):          # "null", "[]", "5": prima la connessione si chiudeva senza risposta
        raise ValueError("Bad settings")
    with _settings_lock:
        if isinstance(data.get("ui"), dict):
            cfg = _clean_ui(dict(_ui["cfg"], **data["ui"]))
            os.makedirs(config.CONFIG_DIR, exist_ok=True)
            tmp = SETTINGS_FILE + ".tmp"
            with open(tmp, "w") as f:
                json.dump(cfg, f, indent=1)
            os.replace(tmp, SETTINGS_FILE)
            _ui["cfg"] = cfg
            _ui["rev"] += 1
        v = data.get("voice")
        if isinstance(v, dict):
            cur = assistant_voice_cfg()
            if "voice" in v:
                known = {(x["voice"], x["speaker"]) for x in assistant_voices()}
                if (v.get("voice"), v.get("speaker")) not in known:
                    raise ValueError("Unknown voice")
                cur["voice"], cur["speaker"] = v["voice"], v.get("speaker")
            if "speed" in v:
                cur["speed"] = round(min(1.6, max(0.5, float(v["speed"]))), 3)
            if "effect" in v:
                cur["effect"] = round(min(1.0, max(0.0, float(v["effect"]))), 2)
            tmp = ASSISTANT_VOICE_FILE + ".tmp"
            with open(tmp, "w") as f:
                json.dump(cur, f, indent=1)
            os.replace(tmp, ASSISTANT_VOICE_FILE)
    return settings_all()


def watch_obs():
    import asyncio
    try:
        import websockets  # noqa: F401
    except ImportError:
        return
    while True:
        try:
            asyncio.run(obs._obs_session())
        except Exception:
            pass
        obs._obs.update(rec=None, since=0.0, replay=None, paused=False, scene=None, scenes=[], ws=None, loop=None)
        for slot in list(obs._obs_pending.values()):
            slot["ev"].set()
        obs._obs_pending.clear()
        time.sleep(5)
