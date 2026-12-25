"""EchoPad: pairing (diviso da echopad.py l'01/12/2026)."""
import datetime
import hashlib
import ipaddress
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

from . import config, web


# ---------------------------------------------------------------------------
# Collegare un dispositivo col QR code (23/11/2026). L'indirizzo con il codice si legge inquadrando un QR:
#  - pagina /pair, solo dal PC stesso (127.0.0.1), che si apre da sola al primo avvio;
#  - QR nel terminale all'avvio;
#  - Settings -> Connect sulla pagina (per aggiungere un telefono inquadrando lo schermo dell'Echo).
# Il QR lo disegna il modulo python3-qrcode, se c'e'; senza, si vede solo l'indirizzo da scrivere a mano.
# ---------------------------------------------------------------------------
def pair_url(where="home", page="panel"):
    """where: "home" = la rete di casa, "away" = l'indirizzo della VPN (va anche con i dati del cellulare);
    page: "panel" = EchoPad, "control" = EchoPad Control per il telefono. None se quell'indirizzo non c'e'.
    Control sta sull'Echo Show, se c'e' (hub.py): li' si apre anche a PC spento."""
    if page == "control":
        from . import hub                                      # qui e non in cima: hub usa questo modulo
        there = hub.address(where == "away")
        if there:
            return f"http://{there}/control?k={config.TOKEN}"
    host = vpn_ip() if where == "away" else local_ip()
    return host and f"http://{host}:{config.PORT}/{'control' if page == 'control' else ''}?k={config.TOKEN}"


def pair_info(where="home", page="panel"):
    url = pair_url(where, page)
    return {"url": url, "svg": qr_svg(url) if url else None, "where": where, "page": page, "vpn": bool(url) if where == "away" else bool(vpn_ip())}


# EchoPad da fuori casa (12/12/2026): la porta non si apre mai su internet. Con Tailscale sul PC e sul telefono
# il PC ha anche un indirizzo 100.x, raggiungibile solo dai dispositivi dello stesso account, da qualunque rete.
_vpn = {"at": 0.0, "ip": None}


def is_vpn(ip):
    """100.64.0.0/10, gli indirizzi di Tailscale."""
    p = (ip or "").removeprefix("::ffff:").split(".")
    return len(p) == 4 and p[0] == "100" and p[1].isdigit() and 64 <= int(p[1]) <= 127


def _tailscale():
    exe = shutil.which("tailscale")
    if not exe and config.WINDOWS:
        p = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Tailscale", "tailscale.exe")
        exe = p if os.path.exists(p) else None
    return exe


# Il pannello solo da casa (15/12/2026): chi arriva dall'indirizzo di Tailscale puo' essere sul Wi-Fi di casa o in giro.
# Lo dice "tailscale ping": in casa il dispositivo risponde da un indirizzo della rete locale, fuori da internet o da un relay.
HOME_FRESH = 45
_home = {}                 # indirizzo 100.x -> {"at", "home", "lock"}
_home_lock = threading.Lock()


def _in_lan(host):
    try:
        a = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return False
    if a.version == 4 or a.is_private or a.is_link_local:
        return a.is_private or a.is_link_local
    s = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)      # IPv6 pubblico: in casa ha lo stesso prefisso di questo PC
    try:
        s.connect(("2001:4860:4860::8888", 80))                # non invia nulla
        return a in ipaddress.ip_network(s.getsockname()[0] + "/64", strict=False)
    except (OSError, ValueError):
        return False
    finally:
        s.close()


def _ask_home(ip):
    """True in casa, False fuori, None se il dispositivo non risponde (telefono bloccato, VPN che si sta svegliando)."""
    exe = _tailscale()
    if not exe:
        return True                                           # 100.x senza Tailscale: e' la rete locale di chi lo usa
    try:                                                      # non config.run: con il solo relay "ping" risponde ma esce con errore
        out = subprocess.run([exe, "ping", "-c", "6", "--timeout", "1s", ip], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        out = getattr(e, "stdout", None) or ""
        out = out.decode(errors="replace") if isinstance(out, bytes) else out
    via = re.findall(r" via \[?([0-9a-fA-F.:%a-z]+?)\]?:\d+ in ", out)
    return _in_lan(via[-1]) if via else False if "pong" in out else None


def known_home(ip):
    """L'ultima risposta su questo dispositivo, se e' ancora buona (True/False), altrimenti None. Non aspetta."""
    if config.DEMO or config.panel_anywhere() or not is_vpn(ip) or ip.removeprefix("::ffff:") == vpn_ip():
        return True
    h = _home.get(ip)
    return h["home"] if h and time.monotonic() - h["at"] < HOME_FRESH else None


def at_home(ip):
    """True se il dispositivo e' sulla rete di casa. Puo' aspettare qualche secondo."""
    if config.DEMO or config.panel_anywhere() or not is_vpn(ip) or ip.removeprefix("::ffff:") == vpn_ip():
        return True
    with _home_lock:
        h = _home.setdefault(ip, {"at": -1e9, "home": False, "lock": threading.Lock()})
    asked = time.monotonic()
    with h["lock"]:
        if h["at"] < asked - (HOME_FRESH / 2 if h["home"] else 0):     # fuori si richiede sempre: puo' essere appena tornato
            home = _ask_home(ip)                                # senza risposta resta quello che si sapeva
            h.update(home=h["home"] if home is None else home, at=time.monotonic())
        return h["home"]


def left_home(ip):
    """Per un pannello gia' aperto: True se ora e' fuori casa. Non aspetta: quando la risposta e' vecchia la rifa' di lato."""
    known = known_home(ip)
    if known is None and not (ip in _home and _home[ip]["lock"].locked()):
        threading.Thread(target=at_home, args=(ip,), daemon=True).start()
    return known is False


def vpn_ip():
    """L'indirizzo Tailscale del PC, o None se Tailscale manca o e' spento. Si richiede al massimo ogni 15 s."""
    if config.DEMO:
        return None
    if time.monotonic() - _vpn["at"] < 15 and _vpn["at"]:
        return _vpn["ip"]
    exe, ip = _tailscale(), None
    if exe:
        first = (config.run([exe, "ip", "-4"]) or "").split()
        ip = first[0] if first and is_vpn(first[0]) else None
    _vpn.update(at=time.monotonic(), ip=ip)
    return ip


def _qr(text):
    try:
        import qrcode
    except ImportError:
        return None
    qr = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(text)
    qr.make(fit=True)
    return qr


def qr_svg(text):
    qr = _qr(text)
    if not qr:
        return None
    m = qr.get_matrix()
    n = len(m)
    path = "".join(f"M{x} {y}h1v1h-1z" for y, row in enumerate(m) for x, v in enumerate(row) if v)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges">'
            f'<rect width="{n}" height="{n}" fill="#fff"/><path d="{path}" fill="#000"/></svg>')


def qr_terminal(text):
    qr = _qr(text)
    if not qr:
        print("(Install python3-qrcode to see a QR code here.)")
        return
    if (getattr(sys.stdout, "encoding", "") or "").lower().replace("-", "") not in ("utf8", "utf8sig"):
        print("(Open the QR code from EchoPad Control or the /pair page.)")   # la console non sa i mezzi blocchi
        return
    m = qr.get_matrix()
    # due righe del QR per riga di testo, con i mezzi blocchi: chiaro su scuro, si legge anche dai terminali neri
    for y in range(0, len(m), 2):
        top, bot = m[y], (m[y + 1] if y + 1 < len(m) else [False] * len(m[y]))
        print("".join(" " if a and b else "▀" if not a and b else "▄" if a and not b else "█" for a, b in zip(top, bot)))


def pair_page(where="home", page="panel"):
    if where == "away" and not pair_url(where, page):
        where = "home"
    url = pair_url(where, page)
    def link(w, p, text):
        return f'<a class="{"on" if (w, p) == (where, page) else ""}" href="/pair?where={w}&amp;page={p}">{text}</a>'
    tabs = link("home", "panel", "EchoPad") + link("home", "control", "Control for phones")
    if vpn_ip():
        tabs += link("away", "panel", "EchoPad, home Wi-Fi with Tailscale") + link("away", "control", "Control, anywhere")
    first = ("Turn on <b>Tailscale</b> on the phone or tablet, with the same account as this PC."
             if where == "away" else "Put the tablet, phone or Echo Show on the <b>same Wi-Fi</b> as this PC.")
    svg = qr_svg(url) or '<div class="noqr" style="height:100%">QR code not available.<br>Install python3-qrcode<br>or type the address.</div>'
    return web.PAIR_PAGE.replace("__QR__", svg).replace("__URL__", url).replace("__TOKEN__", config.TOKEN) \
        .replace("__TABS__", tabs).replace("__FIRST__", first)


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.1.1", 80))  # non invia nulla, serve solo a trovare l'IP locale
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()
