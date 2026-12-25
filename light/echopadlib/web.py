"""EchoPad: web (diviso da echopad.py l'01/12/2026)."""
import datetime
import base64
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


# La pagina e gli altri testi lunghi sono file veri in web/ (01/12/2026, prima stringhe dentro echopad.py).
# index.html contiene /*@include style.css*/ e /*@include js*/: la pagina servita e' identica a prima.
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


def _web(name):
    with open(os.path.join(WEB_DIR, name), encoding="utf-8") as f:
        return f.read()


def build_page():
    js_dir = os.path.join(WEB_DIR, "js")
    js = "".join(_web(os.path.join("js", n)) for n in sorted(os.listdir(js_dir)) if n.endswith(".js"))
    return _web("index.html").replace("/*@include style.css*/", _web("style.css")).replace("/*@include js*/", js)


def with_icon(page, path):
    """L'icona per la schermata Home dentro la pagina (12/12/2026): da un indirizzo http iPhone spesso non la scarica e al suo
    posto disegna la prima lettera del nome, cosi' le app sembravano tutte uguali."""
    try:
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode()
    except OSError:
        return page
    return re.sub(r'(<link rel="apple-touch-icon"[^>]* href=")[^"]*"', lambda m: m.group(1) + "data:image/png;base64," + data + '"', page)


# 19/12/2026: sull'iPhone l'icona di EchoPad e' nello stile di quelle di Security e Control (fondo colorato, segno bianco)
_ICON = os.path.join(WEB_DIR, "echopad-ios-180.png")
if not os.path.exists(_ICON):
    _ICON = os.path.join(config.APP_DIR, "echopad-180.png")
PAGE = build_page()
PHONE_PAGE = with_icon(_web("phone.html"), _ICON)           # telefoni e tablet: il pannello in una cornice sempre orizzontale (12/12/2026)
YTM_SCRIPT = _web("echopad-ytm.user.js")
PAIR_PAGE = _web("pair.html")
CAMERA_PAGE = _web("camera.html")         # il telefono come webcam del PC (12/12/2026)
AWAY_PAGE = with_icon(_web("away.html"), _ICON)             # il pannello chiesto da fuori casa (15/12/2026)
CONTROL_PAGE = with_icon(_web("control.html"), os.path.join(WEB_DIR, "control-180.png"))       # EchoPad Control (01/12/2026)


def virtual_page(ui=None):
    """EchoPad simulato (16/12/2026): la pagina vera, con virtual.js al posto del PC. Va anche a PC spento, servito dall'Echo
    Show (hub.py). ui = le impostazioni dell'aspetto, per averlo uguale a quello vero."""
    js = _web("virtual.js").replace("/*UI*/{}", json.dumps(ui or {}).replace("</", "<\\/"))
    return PAGE.replace("<head>", "<head>\n<script>" + js + "</script>", 1)


DENIED_PAGE = _web("denied.html").replace("PORT_N", str(config.PORT))
