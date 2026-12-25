"""echo_config.py - i valori di Echo che dipendono da chi lo usa (24/11/2026).

Stanno in ~/.config/echo-voice/config.json (creato al primo avvio). Quelli lasciati vuoti si prendono da
EchoPad (~/.config/echopad/config.json): citta' del meteo, indirizzo del tablet/Echo Show con ADB.
Frasi in piu' (anche personali): ~/.config/echo-voice/lines.json, {"chiave": ["frase", ...]}, si aggiungono
a quelle di echo_lines.py.
"""
import json
import os

WINDOWS = os.name == "nt"                      # Echo su Windows (02/12/2026): vedi echo_win.py

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.expanduser(os.environ.get("ECHO_CONFIG_DIR", "~/.config/echo-voice"))
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
LINES_FILE = os.path.join(CONFIG_DIR, "lines.json")
ECHOPAD_CONFIG = os.path.expanduser("~/.config/echopad/config.json")

DEFAULTS = {
    "city": "", "lat": None, "lon": None,      # meteo; vuoti = quelli di EchoPad (Settings -> Weather)
    "mic": "",                                 # parte del nome del microfono ("" = quello predefinito)
    "device_ip": "",                           # tablet / Echo Show con ADB in rete ("" = quello di EchoPad)
    "device_adb": None,                        # None = come EchoPad ("echo_adb")
    "robot_host": "",                          # robot Narwal sulla rete di casa ("" = niente robot)
    "robot_device_id": "", "robot_product_key": "",
    "whisper_hint": "",                        # parole da suggerire a Whisper (es. i nomi dei tuoi giochi)
    "start_private": True,
    "whisper_gpu": "",                         # 18/12/2026: modello di Whisper sulla GPU ("" = distil-large-v3)                     # 10/12/2026: a ogni accensione del PC Echo parte in modalita' privata
}


def _read(path):
    try:
        with open(path) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return None


def load():
    d = _read(CONFIG_FILE)
    if d is None:                              # primo avvio: file con i valori vuoti, da riempire
        d = {}
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            with open(CONFIG_FILE, "w") as f:
                json.dump(DEFAULTS, f, indent=1)
        except OSError:
            pass
    cfg = dict(DEFAULTS, **{k: v for k, v in d.items() if k in DEFAULTS})
    pad = _read(ECHOPAD_CONFIG) or {}
    if not cfg["city"] and pad.get("weather_lat") is not None:
        cfg.update(city=pad.get("weather_city") or "", lat=pad.get("weather_lat"), lon=pad.get("weather_lon"))
    if not cfg["device_ip"]:
        cfg["device_ip"] = pad.get("echo_ip") or ""
    if cfg["device_adb"] is None:
        cfg["device_adb"] = bool(pad.get("echo_adb"))
    return cfg


CFG = load()


def offline():
    """Modalita' offline di EchoPad (Settings -> Privacy, 28/11/2026): se e' accesa Echo non contatta nessun
    servizio su internet (meteo, ping). Riletta a ogni domanda, cosi' vale subito senza riavvio."""
    return bool((_read(ECHOPAD_CONFIG) or {}).get("offline"))


def extra_lines():
    """Frasi aggiunte dall'utente: {chiave: [frasi]}."""
    d = _read(LINES_FILE) or {}
    return {k: [x for x in v if isinstance(x, str)] for k, v in d.items() if isinstance(v, list)}
