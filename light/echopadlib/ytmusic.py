"""EchoPad: ytmusic (diviso da echopad.py l'01/12/2026)."""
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

from . import media


# ---------------------------------------------------------------------------
# YouTube Music dall'interno della pagina (userscript di Violentmonkey, vedi YTM_SCRIPT)
# Dal 17/11 (Firefox 160) la pausa via MPRIS non arriva piu' a YouTube Music; inoltre MPRIS
# non da' una posizione affidabile. Lo script, dentro la pagina, manda ogni secondo lo stato vero
# (posizione e durata dal <video>, play/pausa, titolo, copertina...) e preme i pulsanti veri della
# pagina quando gli arriva un comando. Se lo script tace, si torna a MPRIS e alla stima.
# ---------------------------------------------------------------------------
YTM_VERSION = "2.1"


YTM_FRESH = 4.0                   # secondi: oltre, lo stato dello script e' considerato vecchio


_ytm = {"state": None, "at": 0.0, "tid": None, "cmds": [], "debug": None}


_ytm_cond = threading.Condition()


def ytm_push(st):
    now = time.monotonic()
    with _ytm_cond:
        cur, tid = _ytm["state"], st.get("tid")
        stale = not cur or now - _ytm["at"] > YTM_FRESH
        # con piu' schede aperte vale quella che suona (o l'ultima rimasta)
        if stale or tid == _ytm["tid"] or (st.get("playing") and not cur.get("playing")):
            if tid != _ytm["tid"]:
                _ytm["cmds"] = []
                media._queue["rev"] += 1           # cambia scheda: la pagina dell'Echo ricarica la coda
            _ytm.update(state=st, at=now, tid=tid)
            _ytm_cond.notify_all()
            ok = True
        else:
            ok = False
    if ok and st.get("has_track"):
        media.lyrics_for(st)
    return ok


def ytm_state():
    """Stato fresco dello script (con la posizione portata a adesso), oppure None."""
    with _ytm_cond:
        st, at = _ytm["state"], _ytm["at"]
    if not st or time.monotonic() - at > YTM_FRESH or not st.get("has_track"):
        return None
    st = dict(st)
    if st.get("playing") and st.get("pos") is not None:
        st["pos"] = st["pos"] + (time.monotonic() - at)
        if st.get("dur"):
            st["pos"] = min(st["pos"], st["dur"])
    return st
