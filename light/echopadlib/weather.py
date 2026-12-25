"""EchoPad: weather (diviso da echopad.py l'01/12/2026)."""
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

from . import config, tabs


# ---------------------------------------------------------------------------
# Scheda Weather (20/11/2026): Open-Meteo (gratis, senza chiave) per la citta' scelta nelle impostazioni.
# A Open-Meteo vanno solo le coordinate. Si chiede al massimo ogni 10 minuti.
# ---------------------------------------------------------------------------
# il luogo si sceglie da Settings -> Weather (ricerca con il geocoding di Open-Meteo) e si salva in config.json
WEATHER_EVERY = 600


_weather = {"at": 0.0, "data": None, "error": None}


_weather_lock = threading.Lock()


def weather_search(name):
    """Citta' per nome (geocoding di Open-Meteo, gratis e senza chiave): a Open-Meteo va solo il nome cercato."""
    import urllib.request
    if config.offline():
        raise RuntimeError("Offline mode is on (Settings → Privacy)")
    name = " ".join(str(name).split())[:60]
    if len(name) < 2:
        return []
    url = "https://geocoding-api.open-meteo.com/v1/search?count=8&language=en&format=json&name=" + urllib.parse.quote(name)
    req = urllib.request.Request(url, headers={"User-Agent": "EchoPad/1.0"})
    with urllib.request.urlopen(req, timeout=8) as r:
        res = json.loads(r.read().decode("utf-8")).get("results") or []
    return [{"name": x.get("name"), "lat": x.get("latitude"), "lon": x.get("longitude"),
             "area": ", ".join(v for v in (x.get("admin1"), x.get("country")) if v)} for x in res]


def weather_locate():
    """Posizione approssimativa dalla connessione internet (il browser del tablet non da' il GPS a una pagina
    http locale). Prima ipapi.co, poi ipwho.is: gratis e senza chiave; vedono solo l'IP pubblico."""
    import urllib.request
    if config.offline():
        raise RuntimeError("Offline mode is on (Settings → Privacy)")
    for url, keys in (("https://ipapi.co/json/", ("city", "latitude", "longitude")),
                      ("https://ipwho.is/", ("city", "latitude", "longitude"))):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "EchoPad/1.0"})
            with urllib.request.urlopen(req, timeout=8) as r:
                d = json.loads(r.read().decode("utf-8"))
            city, lat, lon = (d.get(k) for k in keys)
            if lat is not None and lon is not None:
                return weather_set(city or "My location", lat, lon)
        except Exception:
            continue
    raise RuntimeError("Could not find your location: search your city instead")


def weather_set(name, lat, lon):
    config.CFG.update(weather_city=" ".join(str(name).split())[:60], weather_lat=round(float(lat), 4),
               weather_lon=round(float(lon), 4))
    config.save_config(config.CFG)
    with _weather_lock:
        _weather.update(at=0.0, data=None, error=None)
    return {"city": config.CFG["weather_city"]}


def weather_data(force=False):
    import urllib.request
    if not tabs._mods["weather"]:
        return {"ok": False, "error": "Weather is off"}
    if config.offline():
        return {"ok": False, "offline": True, "error": "Offline mode: no weather (Settings → Privacy)"}
    if (config.CFG.get("weather_lat") is None or config.CFG.get("weather_lon") is None) and config.CFG.get("weather_auto") \
            and time.time() - _weather.get("located", 0) > WEATHER_EVERY:
        _weather["located"] = time.time()          # un tentativo ogni 10 minuti al massimo
        try:
            weather_locate()
        except RuntimeError:
            pass
    if config.CFG.get("weather_lat") is None or config.CFG.get("weather_lon") is None:
        return {"ok": False, "nocity": True, "error": "Choose your city in Settings → Weather"}
    with _weather_lock:
        if force or not _weather["data"] or time.time() - _weather["at"] > WEATHER_EVERY:
            url = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s" % (config.CFG["weather_lat"], config.CFG["weather_lon"]) +
                   "&current=temperature_2m,apparent_temperature,weather_code,wind_speed_10m,wind_direction_10m,"
                   "relative_humidity_2m,is_day,precipitation"
                   "&hourly=temperature_2m,weather_code,precipitation_probability,is_day&forecast_hours=25"
                   "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
                   "sunrise,sunset&forecast_days=7&timezone=auto")
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "EchoPad/1.0"})
                with urllib.request.urlopen(req, timeout=8) as r:
                    _weather["data"] = json.loads(r.read().decode("utf-8"))
                _weather["at"] = time.time()
                _weather["error"] = None
            except Exception as e:
                _weather["error"] = str(e)
                _weather["at"] = time.time() - WEATHER_EVERY + 60     # riprova tra un minuto
        d = _weather["data"]
        out = {"ok": d is not None, "city": config.CFG["weather_city"], "age": round(time.time() - _weather["at"]),
               "error": _weather["error"]}
        if d:
            out.update(current=d.get("current"), hourly=d.get("hourly"), daily=d.get("daily"))
        return out
