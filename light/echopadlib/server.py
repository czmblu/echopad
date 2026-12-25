"""EchoPad: server (diviso da echopad.py l'01/12/2026)."""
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

from . import android, app_buttons, assistant, camera, config, control, demo, deskvideo, discord, echo_service, echodesk, games, hub, icons, info_tab, media, mornye, night_mode, notifications, obs, pairing, pc, procs, recordings, routines, sensors, settings, speech, tabs, updates, viz, weather, web, windowing, ytmusic


def status():
    ytm = media.ytm_use()
    if ytm and ytm.get("vol") is not None:
        vol, muted = ytm["vol"] / 100, bool(ytm.get("muted"))
    else:
        vol, muted = media.music_volume()
    return {
        "media": media.media_status(),
        "volume": None if vol is None else round(vol * 100),
        "muted": bool(muted),
        "call": discord.in_discord_call(),
        "temps": sensors.temps_status(),
        "obs": obs._obs["rec"],
        "obsx": {"since": obs._obs["since"], "replay": obs._obs["replay"], "paused": obs._obs["paused"]},
        "rtauto": routines._rt.get("auto"),
        "playing": games.playing_now(),
        "modules": tabs.modules_status(),
        "assistant_installed": config.HAS_ASSISTANT,
        "discord_keys": sorted(app_buttons.DISCORD_KEYS),
        "echo_adb": bool(config.CFG["echo_adb"]),
        "offline": config.offline(),
        "anywhere": config.panel_anywhere(),
        "demo": config.DEMO,
        "pc_update": updates.update_status(),
        "notif": notifications.notif_status(),
        "desk": echodesk.impl().brief(),
        "cam_ask": camera.asking(),
        "ver": PAGE_VER,
        "build": BUILD,
        "version": config.VERSION,
        "wayland": config.WAYLAND,
        "settings": {"ui": settings._ui["cfg"], "rev": settings._ui["rev"]},
    }


# versione della pagina: se EchoPad viene aggiornato e riavviato, l'Echo se ne accorge e si ricarica da solo
def phone_frame(ua, url):
    """Telefoni e tablet aprono phone.html, che tiene il pannello orizzontale. Non l'app Android: e' gia' orizzontale."""
    q = parse_qs(url.query)
    if "inside" in q:
        return False
    return "phone" in q or (bool(re.search(r"iPhone|iPod|iPad|Android", ua or "")) and "EchoPadApp/" not in ua)


PAGE_VER = hashlib.sha1((web.PAGE + web.PHONE_PAGE).encode()).hexdigest()[:10]
CONTROL_VER = hashlib.sha1(web.CONTROL_PAGE.encode()).hexdigest()[:10]


# build mostrata nella barra in basso: data e ora dell'ultima modifica di echopad.py
def _newest_mtime():
    """Ultima modifica fra echopad.py e i file del pacchetto (Python e pagina)."""
    pkg = os.path.dirname(os.path.abspath(__file__))
    files = [os.path.join(config.APP_DIR, "echopad.py")]
    for root, dirs, names in os.walk(pkg):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        files += [os.path.join(root, n) for n in names if n.endswith((".py", ".html", ".css", ".js"))]
    return max(os.path.getmtime(f) for f in files if os.path.exists(f))


BUILD = time.strftime("%d/%m %H:%M", time.localtime(_newest_mtime()))


def pair_args(url):
    q = parse_qs(url.query)
    return ("away" if q.get("where") == ["away"] else "home", "control" if q.get("page") == ["control"] else "panel")


class Handler(BaseHTTPRequestHandler):
    server_version = "EchoPad"

    def log_message(self, fmt, *args):
        pass  # niente log a ogni tocco

    def handle_one_request(self):
        """Un errore imprevisto in una richiesta: risposta 500 in JSON invece della connessione chiusa senza niente
        (es. corpo "null" o "[]" dove serve un oggetto), e una riga sola nel terminale invece del traceback (19/12/2026)."""
        self._started = False
        try:
            super().handle_one_request()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception as e:
            self.close_connection = True
            print(f"EchoPad: error in {getattr(self, 'command', '?')} {urlparse(getattr(self, 'path', '')).path}: {e!r}",
                  file=sys.stderr)
            if not self._started:
                try:
                    self._json(500, {"ok": False, "error": "Internal error"})
                except OSError:
                    pass

    def send_response(self, *args, **kwargs):
        self._started = True
        super().send_response(*args, **kwargs)

    def parse_request(self):
        """Con "tailscale serve" (https, 12/12/2026) le richieste degli altri dispositivi arrivano da 127.0.0.1: non vanno prese
        per questo PC, che vede di piu' (la pagina /pair mostra il codice). Le riconoscono l'intestazione e il nome chiesto."""
        if not super().parse_request():
            return False
        if self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            real = self.headers.get("X-Forwarded-For", "").split(",")[-1].strip()
            host = re.sub(r":\d+$", "", self.headers.get("Host", "127.0.0.1")).lower()
            if real or host not in ("127.0.0.1", "localhost", "[::1]", "::1"):
                self.client_address = (real if re.fullmatch(r"[0-9a-fA-F.:]{3,45}", real) else "0.0.0.0", self.client_address[1])
        return True

    def _asker(self):
        """Chi usa Control: di solito chi chiede; se passa dall'Echo Show (hub.py, 16/12/2026) lo dice lui, col codice di EchoPad."""
        ip = self.headers.get("X-Hub-Phone", "")
        return ip if re.fullmatch(r"[0-9a-fA-F.:]{3,45}", ip) and self._authorized() else self.client_address[0]

    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj))

    def _echodesk_post(self, url):
        """Desktop dell'Echo (06/12/2026): tocchi, tastiera, finestre, app, spostamenti tra PC ed Echo."""
        what = url.path[len("/api/echodesk/"):]
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        local = self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")
        if not tabs._mods["desk"]:
            self._json(200, {"ok": False, "error": "The Desktop tab is off"})
            return
        desk = echodesk.impl()                     # secondo monitor vero (screen2) o desktop separato (echodesk)
        try:
            if what == "start":
                desk.ensure()
                self._json(200, {"ok": True})
            elif what == "stop" and desk is not echodesk:
                desk.turn_off()
                self._json(200, {"ok": True})
            elif what == "side" and desk is not echodesk:
                desk.set_side(q.get("v", ""))
                self._json(200, {"ok": True})
            elif what == "mouse" and desk is not echodesk:
                desk.set_mouse(q.get("step", "0"))
                self._json(200, {"ok": True})
            elif what == "games" and desk is not echodesk:
                desk.set_games(q.get("on") == "1")
                self._json(200, {"ok": True})
            elif what == "pointer":
                desk.pointer(q.get("t", "click"), float(q.get("x", 0)), float(q.get("y", 0)),
                                 int(q.get("b", 1)), int(q.get("dx", 0)), int(q.get("dy", 0)))
                self._json(200, {"ok": True})
            elif what == "type":
                size = min(int(self.headers.get("Content-Length", "0")), 8000)
                body = json.loads(self.rfile.read(size) or b"{}")
                desk.type_text(body.get("text"), body.get("key"))
                self._json(200, {"ok": True})
            elif what.startswith("win/"):
                desk.window_command(what[4:], q.get("id", "0"))
                self._json(200, {"ok": True})
            elif what == "launch":
                self._json(200, {"ok": True, "text": desk.launch(q.get("app", ""))})
            elif what == "to_pc":
                self._json(200, {"ok": True, "id": echodesk.job(desk.to_pc, q.get("id", "0"))})
            elif what == "to_echo":
                if not local:                      # lo chiede l'estensione di Cinnamon, dal PC
                    self._json(403, {"ok": False})
                    return
                if q.get("wait") == "1":
                    self._json(200, {"ok": True, "text": desk.to_echo(q.get("xid", "0"))})
                else:
                    self._json(200, {"ok": True, "id": echodesk.job(desk.to_echo, q.get("xid", "0"))})
            elif what == "button":
                self._json(200, {"ok": True, "button": echodesk.set_button(q.get("on") == "1")})
            elif what == "scale":
                self._json(200, {"ok": True, "reopen": desk.set_scale(q.get("v", ""))})
            else:
                self._json(404, {"ok": False, "error": "Unknown command"})
        except KeyError:
            self._json(404, {"ok": False, "error": "Unknown command"})
        except (ValueError, TypeError):
            self._json(400, {"ok": False, "error": "Bad request"})
        except Exception as e:
            self._json(200, {"ok": False, "error": str(e)})

    def _camera_post(self, url):
        """Telecamera e webcam del PC (12/12/2026)."""
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 <= size <= 3_000_000:
                raise ValueError("Too big")
            body, ip = self.rfile.read(size), self.client_address[0]
            if url.path == "/api/camera/frame":
                self._json(200, camera.phone_frame(ip, body))
                return
            if url.path == "/api/camera/stop":
                camera.phone_stop()
            elif url.path == "/api/camera/link":
                self._json(200, {"ok": camera.link(ip, json.loads(body or b"{}"))})
                return
            else:
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                camera.command(q.get("do"), q)
            self._json(200, {"ok": True})
        except (ValueError, RuntimeError, AttributeError) as e:
            self._json(200, {"ok": False, "error": str(e)})

    def _authorized(self):
        given = self.headers.get("X-Token", "")
        return secrets.compare_digest(given, config.TOKEN)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/pair":
            if self.client_address[0] not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
                self._send(403, "<h1>Open this page on the PC where EchoPad runs</h1>", "text/html")
                return
            self._send(200, pairing.pair_page(*pair_args(url)), "text/html")
            return
        local = self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")
        # EchoPad Control (01/12/2026): pagina e API col codice; dal 12/12/2026 anche dal telefono, che il codice ce l'ha gia'
        if url.path == "/control":
            if not secrets.compare_digest(parse_qs(url.query).get("k", [""])[0], config.TOKEN):
                self._send(403, web.DENIED_PAGE, "text/html")
                return
            self._send(200, web.CONTROL_PAGE, "text/html")
            return
        if url.path in ("/virtual", "/virtual.html"):      # EchoPad simulato (16/12/2026)
            if not secrets.compare_digest(parse_qs(url.query).get("k", [""])[0], config.TOKEN):
                self._send(403, web.DENIED_PAGE, "text/html")
                return
            self._send(200, hub.page("phone.html" if url.path == "/virtual" else "virtual.html"), "text/html")
            return
        if url.path == "/api/hub" or url.path.startswith("/api/hub/"):      # l'Echo Show che serve Control anche a PC spento
            if not self._authorized():
                self._json(403, {"ok": False})
                return
            if url.path == "/api/hub":
                hub.note(self.headers.get("X-Hub", ""))
                self._json(200, hub.info())
                return
            data = hub.page(url.path[len("/api/hub/"):])
            self._send(200 if data else 404, data or b"", "application/octet-stream")
            return
        if url.path == "/camera":              # il telefono come webcam del PC (12/12/2026)
            ok = secrets.compare_digest(parse_qs(url.query).get("k", [""])[0], config.TOKEN)
            self._send(200 if ok else 403, web.CAMERA_PAGE if ok else web.DENIED_PAGE, "text/html")
            return
        if url.path == "/apple-touch-icon.png":
            with open(os.path.join(config.APP_DIR, "echopad-180.png"), "rb") as f:
                self._send(200, f.read(), "image/png")
            return
        if url.path.startswith("/api/control/"):
            if not self._authorized():
                self._json(403, {"ok": False})
                return
            what = url.path[len("/api/control/"):]
            if what == "state":
                ip = self._asker()
                if not local:
                    info_tab.note_client(ip, self.headers.get("User-Agent", ""), control=True)
                home = pairing.known_home(ip)
                if home is not True:
                    pairing.left_home(ip)                  # la risposta vecchia si rifa' di lato, per la prossima volta
                self._json(200, dict(control.state(background=parse_qs(url.query).get("bg", [""])[0] == "1", local=local), ver=CONTROL_VER,
                                     home=home, lan=pairing.local_ip(), vpn=pairing.vpn_ip()))
            elif what == "camera":
                self._json(200, camera.state())
            elif what == "camera/live.jpg":
                try:
                    got = camera.picture(parse_qs(url.query).get("after", ["-1"])[0])
                except ValueError:
                    got = None
                if not got:
                    self._json(503, {"ok": False})
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(got[0])))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Frame", got[1])
                self.end_headers()
                try:
                    self.wfile.write(got[0])
                except OSError:                # pagina chiusa mentre arrivava l'immagine
                    pass
            elif what == "meter":
                self._json(200, {"meter": control.meter()})
            elif what == "reply":
                try:
                    self._json(200, {"text": control.reply(int(parse_qs(url.query).get("id", ["0"])[0]))})
                except ValueError:
                    self._json(400, {"ok": False})
            elif what == "pair":
                self._json(200, control.pair(*pair_args(url)))
            else:
                self._json(404, {"ok": False})
            return
        if url.path == "/":
            key = parse_qs(url.query).get("k", [""])[0]
            if not secrets.compare_digest(key, config.TOKEN):
                self._send(403, web.DENIED_PAGE, "text/html")
                return
            if not pairing.known_home(self.client_address[0]):       # da Tailscale: prima si guarda se e' in casa
                self._send(200, web.AWAY_PAGE, "text/html")
                return
            self._send(200, web.PHONE_PAGE if phone_frame(self.headers.get("User-Agent", ""), url) else web.PAGE, "text/html")
            return
        if url.path == "/api/viz":
            if not secrets.compare_digest(parse_qs(url.query).get("k", [""])[0], config.TOKEN):
                self._send(403, "denied", "text/plain")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            with viz._viz_cond:
                viz._viz["clients"] += 1
                viz._viz_cond.notify_all()
            seq, ping = viz._viz["seq"], time.monotonic()
            try:
                while True:
                    with viz._viz_cond:
                        viz._viz_cond.wait_for(lambda: viz._viz["seq"] != seq, timeout=5)
                        fr, cur = viz._viz["frame"], viz._viz["seq"]
                    if cur != seq and fr:
                        self.wfile.write(f"data: {fr}\n\n".encode())
                        seq = cur
                    elif time.monotonic() - ping > 10:
                        self.wfile.write(b": ping\n\n")        # tiene viva la connessione (e scopre se e' chiusa)
                        ping = time.monotonic()
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                with viz._viz_cond:
                    viz._viz["clients"] -= 1
            return
        if url.path == "/api/echodesk/video":
            # il secondo schermo come video a 60 fps (13/12/2026); senza un encoder la pagina torna alle immagini
            desk = echodesk.impl()
            if not secrets.compare_digest(parse_qs(url.query).get("k", [""])[0], config.TOKEN) \
                    or not tabs._mods["desk"] or desk is echodesk or not desk.current():
                self._send(403, "denied", "text/plain")
                return
            self.close_connection = True

            def start(codec):
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("X-Video", f'video/mp4; codecs="{codec}"')
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
            try:
                if not deskvideo.stream(desk.grab, start, self.wfile.write, self.connection,
                                        "raw" in parse_qs(url.query)):
                    self._send(503 if deskvideo.encoder() else 501, "no video", "text/plain")   # 503 = riprova
            except OSError:
                pass
            return
        if url.path == "/api/echodesk/stream":
            # desktop dell'Echo (06/12/2026): immagine MJPEG per un <img>, che non puo' mandare l'X-Token
            if not secrets.compare_digest(parse_qs(url.query).get("k", [""])[0], config.TOKEN) \
                    or not tabs._mods["desk"] or not echodesk.impl().current():
                self._send(403, "denied", "text/plain")
                return
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

            def write(data):
                self.wfile.write(data)
                self.wfile.flush()
            try:
                echodesk.stream(write)
            except OSError:
                pass
            return
        if url.path == "/manifest.webmanifest":
            # web app (24/11/2026): "Aggiungi alla schermata Home" su iPhone e Android apre EchoPad a tutto schermo
            key = parse_qs(url.query).get("k", [""])[0]
            if not secrets.compare_digest(key, config.TOKEN):
                self._send(403, "{}", "application/manifest+json")
                return
            self._send(200, json.dumps({
                "name": "EchoPad", "short_name": "EchoPad", "start_url": f"/?k={config.TOKEN}", "scope": "/",
                "display": "fullscreen", "orientation": "landscape",
                "background_color": "#0f1115", "theme_color": "#0f1115",
                "icons": [{"src": f"/icon-{n}.png", "sizes": f"{n}x{n}", "type": "image/png", "purpose": "any"}
                          for n in (192, 512)]}), "application/manifest+json")
            return
        if url.path == "/control.webmanifest":
            # EchoPad Control come icona sulla schermata Home del telefono (12/12/2026)
            if not secrets.compare_digest(parse_qs(url.query).get("k", [""])[0], config.TOKEN):
                self._send(403, "{}", "application/manifest+json")
                return
            self._send(200, json.dumps({
                "id": "/control", "name": "Control", "short_name": "Control", "start_url": f"/control?k={config.TOKEN}",
                "scope": "/", "display": "standalone", "background_color": "#070b10", "theme_color": "#070b10",
                "icons": [{"src": f"/control-{n}.png", "sizes": f"{n}x{n}", "type": "image/png", "purpose": "any"}
                          for n in (192, 512)]}), "application/manifest+json")
            return
        m = re.fullmatch(r"/control-(180|192|512)\.png", url.path)
        if m:
            with open(os.path.join(web.WEB_DIR, f"control-{m.group(1)}.png"), "rb") as f:
                self._send(200, f.read(), "image/png")
            return
        m = re.fullmatch(r"/icon-(180|192|512)\.png", url.path)
        if m:
            try:
                with open(os.path.join(config.APP_DIR, f"echopad-{m.group(1)}.png"), "rb") as f:
                    self._send(200, f.read(), "image/png")
            except OSError:
                self._send(404, "", "text/plain")
            return
        if url.path.startswith("/ytm/") and url.path.endswith("/echopad-ytm.user.js"):
            # installazione dello userscript: il codice sta nel percorso (Violentmonkey vuole ".user.js" in fondo)
            key = url.path[len("/ytm/"):-len("/echopad-ytm.user.js")]
            if not secrets.compare_digest(key, config.TOKEN):
                self._send(403, "// access denied", "text/plain")
                return
            base = f"http://127.0.0.1:{config.PORT}"
            body = (web.YTM_SCRIPT.replace("__BASE__", base).replace("__TOKEN__", config.TOKEN)
                    .replace("__VERSION__", ytmusic.YTM_VERSION))
            self._send(200, body, "application/javascript")
            return
        if url.path == "/icon":
            # le immagini non possono mandare l'intestazione: il codice e' nell'indirizzo
            q = parse_qs(url.query)
            if not secrets.compare_digest(q.get("k", [""])[0], config.TOKEN):
                self._send(403, b"", "text/plain")
                return
            found = icons.get_icon(q.get("id", [""])[0])
            if not found:
                self._send(404, b"", "text/plain")
                return
            data, mime = found
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=600")
            self.end_headers()
            self.wfile.write(data)
            return
        if url.path == "/media-art":           # copertina del brano: Windows (winmedia) o file:// di un lettore
            q = parse_qs(url.query)
            ok = secrets.compare_digest(q.get("k", [""])[0], config.TOKEN)
            if not config.WINDOWS:
                found = media.local_art(q.get("v", [""])[0]) if ok else None
            else:
                found = media.winmedia.art(q.get("v", [""])[0]) if media.winmedia.AVAILABLE else None
            if not ok or not found:
                self._send(404, b"", "text/plain")
                return
            data, mime = found
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(data)
            return
        if url.path == "/rec-thumb":
            q = parse_qs(url.query)
            if not secrets.compare_digest(q.get("k", [""])[0], config.TOKEN):
                self._send(403, b"", "text/plain")
                return
            try:
                data = recordings.rec_thumb(q.get("f", [""])[0])
            except Exception:
                self._send(404, b"", "text/plain")
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(data)
            return
        if url.path == "/game-cover":
            q = parse_qs(url.query)
            gid = q.get("id", [""])[0]
            hero = q.get("kind", [""])[0] == "hero"
            path = (games._hero_path(gid) if hero else games._cover_path(gid)) if re.fullmatch(r"\d+", gid) else None
            if not secrets.compare_digest(q.get("k", [""])[0], config.TOKEN) or not path:
                self._send(404, b"", "text/plain")
                return
            with open(path, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(data)
            return
        if url.path == "/app/echopad.apk":
            # l'APK piu' nuovo, per l'aggiornamento dall'app stessa (sui dispositivi senza ADB)
            q = parse_qs(url.query)
            latest = android.app_latest()
            if not secrets.compare_digest(q.get("k", [""])[0], config.TOKEN) or not latest:
                self._send(404, b"", "text/plain")
                return
            with open(latest["path"], "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.android.package-archive")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Disposition", 'attachment; filename="EchoPad-%s.apk"' % latest["version"])
            self.end_headers()
            self.wfile.write(data)
            return
        if url.path == "/alarm-sound":
            # i suoni delle sveglie (li scrive Echo all'avvio): la pagina dell'Echo li tiene in memoria
            # per suonare da sola se all'ora della sveglia il PC e' spento
            q = parse_qs(url.query)
            kind = q.get("type", [""])[0]
            if not secrets.compare_digest(q.get("k", [""])[0], config.TOKEN) or kind not in ("normal", "priority"):
                self._send(403, b"", "text/plain")
                return
            try:
                with open(os.path.expanduser(f"~/.cache/echo-voice/alarm_{kind}.wav"), "rb") as f:
                    data = f.read()
            except OSError:
                self._send(404, b"", "text/plain")
                return
            self._send(200, data, "audio/wav")
            return
        if url.path == "/speech":
            q = parse_qs(url.query)
            if not secrets.compare_digest(q.get("k", [""])[0], config.TOKEN):
                self._send(403, b"", "text/plain")
                return
            try:
                found = speech.get_speech(int(q.get("id", ["0"])[0]))
            except ValueError:
                found = None
            if not found:
                self._send(404, b"", "text/plain")
                return
            data, mime = found
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        if not self._authorized():
            self._json(403, {"ok": False, "error": "Invalid code"})
            return
        if url.path == "/api/home":                # il pannello si puo' usare da qui? (15/12/2026)
            away = pairing.vpn_ip()
            self._json(200, {"home": pairing.at_home(self.client_address[0]),
                             "control": f"http://{away}:{config.PORT}/control?k={config.TOKEN}" if away else None})
            return
        if url.path == "/api/speech":
            try:
                after = int(parse_qs(url.query).get("after", ["-1"])[0])
            except ValueError:
                after = -1
            self._json(200, {"id": speech.wait_speech(after) if after >= 0 else speech.SPEECH["id"], "from": speech.first_speech()})
            return
        if url.path == "/api/live":
            try:
                after = int(parse_qs(url.query).get("after", ["-1"])[0])
            except ValueError:
                after = -1
            self._json(200, speech.wait_live(after))
            return
        if url.path == "/api/nav":
            try:
                after = int(parse_qs(url.query).get("after", ["-1"])[0])
            except ValueError:
                after = -1
            self._json(200, speech.wait_nav(after))
            return
        if url.path == "/api/config":
            apps = [{"id": k, "label": v[0], "icon": v[1],
                     "img": icons.icon_url("app:" + k) if k in icons.APP_ICONS else None}
                    for k, v in app_buttons.APPS.items()]
            self._json(200, {"apps": apps})
        elif url.path == "/api/status":
            info_tab.note_client(self.client_address[0], self.headers.get("User-Agent", ""))
            latest = android.app_latest()
            self._json(200, dict(status(), speaker=speech.is_speaker(self.client_address[0]),
                                 away=pairing.left_home(self.client_address[0]),
                                 app_latest=latest["version"] if latest else None))
        elif url.path == "/api/clients":
            self._json(200, {"clients": info_tab.clients_list()})
        elif url.path == "/api/info":
            self._json(200, android.info_status())
        elif url.path == "/api/obs":
            self._json(200, obs.obs_status())
        elif url.path == "/api/games":
            self._json(200, games.games_list())
        elif url.path == "/api/pc":
            self._json(200, pc.pc_status())
        elif url.path == "/api/procs":
            self._json(200, procs.proc_usage())
        elif url.path == "/api/play":
            self._json(200, games.play_status())
        elif url.path == "/api/recs":
            self._json(200, recordings.recs_list())
        elif url.path == "/api/echodesk":
            self._json(200, echodesk.impl().state())
        elif url.path == "/api/echodesk/job":
            try:
                self._json(200, {"done": echodesk.job_result(parse_qs(url.query).get("id", ["0"])[0])})
            except ValueError:
                self._json(400, {"ok": False})
        elif url.path == "/api/routines":
            self._json(200, {"routines": routines.routines_load(), "run": dict(routines._rt),
                             "apps": [{"id": k, "label": v[0]} for k, v in app_buttons.APP_CATALOG.items() if windowing.app_installed(k)]})
        elif url.path == "/api/assistant":
            self._json(200, speech.assistant_status())
        elif url.path == "/api/notifications":
            self._json(200, notifications.notif_list())
        elif url.path == "/api/ytm/cmd":
            q = parse_qs(url.query)
            try:
                wait = max(0.0, min(float(q.get("wait", ["20"])[0]), 25.0))
            except ValueError:
                wait = 20.0
            self._json(200, {"cmds": media.ytm_wait_cmds(q.get("tid", [""])[0], wait)})
        elif url.path == "/api/music/lyrics":
            self._json(200, media.music_lyrics())
        elif url.path == "/api/music/playlists":
            self._json(200, media.music_lists_now())
        elif url.path == "/api/music/queue":
            self._json(200, media.music_queue())
        elif url.path == "/api/ytm/debug":
            with ytmusic._ytm_cond:
                self._json(200, {"debug": ytmusic._ytm["debug"], "state": ytmusic._ytm["state"],
                                 "age": round(time.monotonic() - ytmusic._ytm["at"], 1)})
        elif url.path == "/api/settings":
            self._json(200, settings.settings_all())
        elif url.path == "/api/assistant/mode/result":
            try:
                cid = int(parse_qs(url.query).get("id", ["0"])[0])
            except ValueError:
                cid = 0
            self._json(200, assistant.mode_result(cid))
        elif url.path == "/api/weather":
            self._json(200, weather.weather_data(force=parse_qs(url.query).get("force", ["0"])[0] == "1"))
        elif url.path == "/api/apps/catalog":
            self._json(200, {"apps": [{"id": k, "label": v[0], "icon": v[1]} for k, v in app_buttons.APP_CATALOG.items()
                                      if windowing.app_installed(k)], "on": list(app_buttons.APPS)})
        elif url.path == "/api/pair":
            self._json(200, pairing.pair_info(*pair_args(url)))
        elif url.path == "/api/weather/search":
            try:
                self._json(200, {"ok": True, "results": weather.weather_search(parse_qs(url.query).get("q", [""])[0])})
            except Exception as e:
                self._json(502, {"ok": False, "error": "Search failed: " + str(e)})
        elif url.path == "/api/clock/result":
            try:
                cid = int(parse_qs(url.query).get("id", ["0"])[0])
            except ValueError:
                cid = 0
            self._json(200, assistant.clock_result(cid))
        else:
            self._json(404, {"ok": False, "error": "Not found"})

    def do_POST(self):
        url = urlparse(self.path)
        if not self._authorized():
            self._json(403, {"ok": False, "error": "Invalid code"})
            return
        if url.path == "/api/qr":
            # QR code di un testo breve (scheda Security: indirizzo e codice per il telefono)
            size = int(self.headers.get("Content-Length") or 0)
            text = self.rfile.read(size).decode("utf-8", "replace") if 0 < size <= 400 else ""
            self._json(200 if text else 400, {"ok": bool(text), "svg": pairing.qr_svg(text) if text else None})
            return
        if not config.DEMO and url.path in ("/api/camera/link", "/api/camera/frame", "/api/camera/stop", "/api/control/camera"):
            self._camera_post(url)
            return
        if (config.DEMO or config.TEST) and demo.demo_post(self, url):
            return
        if url.path.startswith("/api/control/"):
            what = url.path[len("/api/control/"):]
            try:
                if what == "say":
                    size = min(int(self.headers.get("Content-Length", "0")), 2000)
                    body = json.loads(self.rfile.read(size) or b"{}")
                    text = body.get("text") if isinstance(body, dict) else None
                    self._json(200, {"ok": True, "id": control.say(text if isinstance(text, str) else "")})
                elif what == "restart_echo":
                    control.restart_echo()
                    self._json(200, {"ok": True})
                elif what == "restart":
                    self._json(200, {"ok": True})
                    control.restart_server()
                elif what == "power":
                    do = parse_qs(url.query).get("do", [""])[0]
                    if do not in ("lock", "suspend", "reboot", "poweroff"):
                        raise ValueError("Unknown command")
                    self._json(200, {"ok": True, "text": pc.pc_command(do)})
                    control.add_log({"lock": "Screen locked", "suspend": "Sleep", "reboot": "Restart", "poweroff": "Shut down"}[do] + " from Control")
                elif what == "autoupdate":
                    control.set_autoupdate(parse_qs(url.query).get("on", ["1"])[0] == "1")
                    self._json(200, {"ok": True})
                elif what == "adb":
                    self._json(200, {"ok": True, "text": control.adb_reconnect()})
                elif what == "adb_usb":
                    control.adb_confirm(parse_qs(url.query).get("serial", [""])[0])
                    self._json(200, {"ok": True})
                else:
                    self._json(404, {"ok": False})
            except (RuntimeError, ValueError) as e:
                self._json(200, {"ok": False, "error": str(e)})
            return
        if url.path in ("/api/update/check", "/api/update/apply"):
            if url.path.endswith("check"):
                self._json(200, {"ok": True, "update": updates.update_check()})
            else:
                threading.Thread(target=updates.update_apply, daemon=True).start()
                self._json(200, {"ok": True})
            return
        if url.path == "/api/seek":
            try:
                pos = float(parse_qs(url.query).get("pos", [""])[0])
            except ValueError:
                self._json(400, {"ok": False, "error": "Invalid position"})
                return
            try:
                media.seek(pos)
                self._json(200, {"ok": True})
            except Exception as e:
                self._json(200, {"ok": False, "error": str(e)})
            return
        if url.path == "/api/nav":
            # solo il pannello del PC (127.0.0.1) fa da telecomando
            mode = parse_qs(url.query).get("mode", [""])[0]
            if not self.client_address[0].startswith("127.") or not speech.NAV_MODES.match(mode):
                self._json(403, {"ok": False})
                return
            speech.set_nav(mode)
            self._json(200, {"ok": True})
            return
        if url.path == "/api/live":
            try:
                size = min(int(self.headers.get("Content-Length", "0")), 1000)
                body = json.loads(self.rfile.read(size) or b"{}")
                state, dur = body.get("state"), float(body.get("dur", 0))
            except (ValueError, TypeError, AttributeError):
                state, dur = None, 0
            if state not in speech.LIVE_STATES:
                self._json(400, {"ok": False, "error": "Unknown state"})
                return
            speech.set_live(state, max(0.0, min(dur, 120.0)))
            self._json(200, {"ok": True})
            return
        if url.path == "/api/assistant/mic":
            # tocco sul reattore: accende / spegne l'ascolto di "Hey Echo"
            os.makedirs(os.path.dirname(speech.ASSISTANT_MIC_OFF), exist_ok=True)
            if os.path.exists(speech.ASSISTANT_MIC_OFF):
                os.remove(speech.ASSISTANT_MIC_OFF)
            else:
                open(speech.ASSISTANT_MIC_OFF, "w").close()
            self._json(200, {"ok": True, "off": os.path.exists(speech.ASSISTANT_MIC_OFF)})
            return
        if url.path.startswith("/api/notifications/"):
            what = url.path[len("/api/notifications/"):]
            try:
                raw = parse_qs(url.query).get("id", [""])[0]
                nid = int(raw) if raw else None
                if what == "seen":
                    notifications.notif_seen()
                elif what == "clear":
                    notifications.notif_clear(nid)
                elif what == "open" and nid is not None:
                    notifications.notif_open(nid)
                else:
                    raise KeyError(what)
                self._json(200, {"ok": True})
            except (KeyError, ValueError):
                self._json(404, {"ok": False, "error": "Notification not found"})
            except Exception as e:
                self._json(200, {"ok": False, "error": str(e)})
            return
        if url.path == "/api/music/cmd":
            # comandi del player che passano dallo script di YouTube Music
            q = parse_qs(url.query)
            cmd = q.get("cmd", [""])[0]
            if cmd not in media.MUSIC_CMDS:
                self._json(404, {"ok": False, "error": "Unknown command"})
                return
            if cmd == "openlist":
                try:
                    media.open_playlist(q.get("list", [""])[0])
                    self._json(200, {"ok": True})
                except ValueError:
                    self._json(400, {"ok": False, "error": "Bad playlist"})
                except RuntimeError as e:
                    self._json(200, {"ok": False, "error": str(e)})
                return
            if cmd == "playqueue" and media.mornye_title() is not None:
                try:
                    mornye.jump(int(q.get("index", ["-1"])[0]))
                    self._json(200, {"ok": True})
                except (ValueError, RuntimeError) as e:
                    self._json(200, {"ok": False, "error": str(e)})
                return
            kw = {}
            for k in ("value", "index"):
                if k in q:
                    try:
                        kw[k] = float(q[k][0]) if k == "value" else int(q[k][0])
                    except ValueError:
                        self._json(400, {"ok": False, "error": "Bad " + k})
                        return
            if media.ytm_command(cmd, **kw):
                self._json(200, {"ok": True})
                return
            try:                       # Spotify, Mornye e gli altri lettori: MPRIS e PipeWire
                media.mpris_music_cmd(cmd, kw.get("value"))
                self._json(200, {"ok": True})
            except RuntimeError as e:
                self._json(200, {"ok": False, "error": str(e)})
            return
        if url.path == "/api/music/mornye":     # abbinamento con Mornye: il codice di 6 cifre (12/12/2026)
            try:
                size = min(int(self.headers.get("Content-Length", "0")), 1000)
                data = json.loads(self.rfile.read(size) or b"{}")
                mornye.pair(str(data.get("code", "")) if isinstance(data, dict) else "")
                self._json(200, {"ok": True})
            except ValueError:
                self._json(400, {"ok": False, "error": "Bad JSON"})
            except RuntimeError as e:
                self._json(200, {"ok": False, "error": str(e)})
            return
        if url.path == "/api/music/random":
            try:
                self._json(200, {"ok": True, "name": media.music_random()})
            except RuntimeError as e:
                self._json(200, {"ok": False, "error": str(e)})
            return
        if url.path == "/api/ytm/report":
            # chiede allo script un rapporto nuovo sulla pagina (per controlli e debug)
            self._json(200, {"ok": media.ytm_command("debug")})
            return
        if url.path == "/api/ytm/playlists":
            try:
                size = min(int(self.headers.get("Content-Length", "0")), 200000)
                data = json.loads(self.rfile.read(size) or b"{}")
                if not isinstance(data, dict):          # "null", "[]", "5" (19/12/2026)
                    raise ValueError("Expected a JSON object")
                media._ytm_lists["items"] = [x for x in (data.get("items") or []) if isinstance(x, dict)][:100]
                self._json(200, {"ok": True})
            except (ValueError, TypeError):
                self._json(400, {"ok": False, "error": "Bad JSON"})
            return
        if url.path in ("/api/ytm/queue", "/api/ytm/lyrics"):
            try:
                size = min(int(self.headers.get("Content-Length", "0")), 500000)
                data = json.loads(self.rfile.read(size) or b"{}")
                if not isinstance(data, dict):          # "null", "[]", "5" (19/12/2026)
                    raise ValueError("Expected a JSON object")
            except (ValueError, TypeError):
                self._json(400, {"ok": False, "error": "Bad JSON"})
                return
            if url.path == "/api/ytm/lyrics":
                media.lyrics_from_ytm(data)
            else:
                bt = media._queue["by_tid"]
                items = data.get("items")
                bt[str(data.get("tid", ""))] = items[:80] if isinstance(items, list) else []
                while len(bt) > 4:
                    bt.pop(next(iter(bt)))
                media._queue["rev"] += 1
            self._json(200, {"ok": True})
            return
        if url.path in ("/api/ytm/state", "/api/ytm/debug"):
            try:
                size = min(int(self.headers.get("Content-Length", "0")), 300000)
                data = json.loads(self.rfile.read(size) or b"{}")
                if not isinstance(data, dict):          # "null", "[]", "5" (19/12/2026)
                    raise ValueError("Expected a JSON object")
            except (ValueError, TypeError):
                self._json(400, {"ok": False, "error": "Bad JSON"})
                return
            if url.path == "/api/ytm/state":
                active = ytmusic.ytm_push(data)
                need = []
                if active and data.get("tid") not in media._queue["by_tid"]:
                    need.append("queue")
                if active and not media._ytm_lists["items"]:
                    need.append("lists")
                self._json(200, {"ok": True, "active": active, "need": need})
            else:
                with ytmusic._ytm_cond:
                    ytmusic._ytm["debug"] = data
                self._json(200, {"ok": True})
            return
        if url.path == "/api/apps":
            try:
                size = min(int(self.headers.get("Content-Length", "0")), 2000)
                self._json(200, {"ok": True, "apps": windowing.save_apps(json.loads(self.rfile.read(size) or b"{}").get("apps"))})
            except (ValueError, TypeError, AttributeError) as e:
                self._json(400, {"ok": False, "error": str(e)})
            return
        if url.path == "/api/anywhere":          # il pannello anche coi dati del cellulare (18/12/2026)
            on = parse_qs(url.query).get("on", [""])[0] == "1"
            config.CFG["panel_anywhere"] = on
            config.save_config(config.CFG)
            self._json(200, {"ok": True, "anywhere": on})
            return
        if url.path == "/api/privacy":
            # modalita' offline: si salva nel config di EchoPad (lo legge anche Echo)
            on = parse_qs(url.query).get("offline", [""])[0] == "1"
            config.CFG["offline"] = on
            config.save_config(config.CFG)
            with weather._weather_lock:
                weather._weather.update(at=0.0, data=None, error=None)
            self._json(200, {"ok": True, "offline": on})
            return
        if url.path == "/api/weather/locate":
            try:
                self._json(200, dict(weather.weather_locate(), ok=True))
            except RuntimeError as e:
                self._json(200, {"ok": False, "error": str(e)})
            return
        if url.path == "/api/weather/set":
            try:
                size = min(int(self.headers.get("Content-Length", "0")), 2000)
                d = json.loads(self.rfile.read(size) or b"{}")
                self._json(200, dict(weather.weather_set(d["name"], d["lat"], d["lon"]), ok=True))
            except (ValueError, TypeError, KeyError) as e:
                self._json(400, {"ok": False, "error": "Bad city: " + str(e)})
            return
        if url.path == "/api/settings":
            try:
                size = min(int(self.headers.get("Content-Length", "0")), 20000)
                self._json(200, dict(settings.save_settings(json.loads(self.rfile.read(size) or b"{}")), ok=True))
            except (ValueError, TypeError) as e:
                self._json(400, {"ok": False, "error": str(e) or "Bad settings"})
            return
        if url.path.startswith("/api/assistant/mode/"):
            try:
                self._json(200, {"ok": True, "id": assistant.mode_command(url.path[len("/api/assistant/mode/"):])})
            except KeyError:
                self._json(404, {"ok": False, "error": "Unknown mode"})
            except Exception as e:
                self._json(200, {"ok": False, "error": str(e)})
            return
        if url.path.startswith("/api/echodesk/"):
            self._echodesk_post(url)
            return
        if url.path.startswith("/api/recs/"):
            if not tabs._mods["recs"]:
                self._json(200, {"ok": False, "error": "This tab is off"})
                return
            try:
                text = recordings.rec_command(url.path[len("/api/recs/"):], parse_qs(url.query).get("f", [None])[0])
                self._json(200, {"ok": True, "text": text})
            except KeyError:
                self._json(404, {"ok": False, "error": "Unknown command"})
            except Exception as e:
                self._json(200, {"ok": False, "error": str(e)})
            return
        if url.path in ("/api/games/launch",) or url.path.startswith(("/api/pc/", "/api/routines/")):
            q = parse_qs(url.query)
            mod = "games" if url.path.startswith("/api/games") else "pc" if url.path.startswith("/api/pc") else "routines"
            if not tabs._mods[mod]:
                self._json(200, {"ok": False, "error": "This tab is off"})
                return
            try:
                if url.path == "/api/games/launch":
                    text = games.launch_game(q.get("id", [""])[0])
                elif url.path in ("/api/pc/shutdown_in", "/api/pc/shutdown_cancel"):
                    intent = url.path.rsplit("/", 1)[1]
                    args = {"sec": int(q.get("sec", ["0"])[0])} if intent == "shutdown_in" else {}
                    ok, text = routines._wait_result(assistant.clock_result, assistant.clock_command(intent, args))
                    if not ok:
                        raise RuntimeError(text)
                elif url.path.startswith("/api/pc/"):
                    text = pc.pc_command(url.path[len("/api/pc/"):], q.get("name", [None])[0])
                elif url.path == "/api/routines/run":
                    text = routines.routine_run(q.get("id", [""])[0])
                elif url.path == "/api/routines/stop":
                    routines._rt["stop"] = True
                    text = "Stopping…"
                elif url.path == "/api/routines/save":
                    size = min(int(self.headers.get("Content-Length", "0")), 100000)
                    routines.routines_save(json.loads(self.rfile.read(size) or b"[]"))
                    text = "Routines saved"
                else:
                    raise KeyError(url.path)
                self._json(200, {"ok": True, "text": text})
            except KeyError:
                self._json(404, {"ok": False, "error": "Unknown command"})
            except Exception as e:
                self._json(200, {"ok": False, "error": str(e)})
            return
        if url.path.startswith("/api/obs/"):
            if not tabs._mods["obs"]:
                self._json(200, {"ok": False, "error": "OBS tab is off"})
                return
            try:
                arg = parse_qs(url.query).get("name", [None])[0]
                text = obs.obs_command(url.path[len("/api/obs/"):], arg)
                self._json(200, {"ok": True, "text": text})
            except KeyError:
                self._json(404, {"ok": False, "error": "Unknown command"})
            except Exception as e:
                self._json(200, {"ok": False, "error": str(e)})
            return
        if url.path == "/api/alarm/stop":
            # tocco su STOP: Echo ferma le cuffie, rimette il volume dell'Echo e non fa partire
            # una sveglia che stava per suonare (legge l'ora di questo file)
            try:
                os.makedirs(os.path.expanduser("~/.cache/echo-voice"), exist_ok=True)
                open(os.path.expanduser("~/.cache/echo-voice/alarm_stop"), "w").close()
                self._json(200, {"ok": True})
            except OSError as e:
                self._json(200, {"ok": False, "error": str(e)})
            return
        if url.path.startswith("/api/clock/"):
            try:
                size = min(int(self.headers.get("Content-Length", "0")), 2000)
                args = json.loads(self.rfile.read(size) or b"{}") if size else {}
                self._json(200, {"ok": True, "id": assistant.clock_command(url.path[len("/api/clock/"):], args)})
            except KeyError:
                self._json(404, {"ok": False, "error": "Unknown command"})
            except Exception as e:
                self._json(200, {"ok": False, "error": str(e)})
            return
        if url.path.startswith("/api/module/"):
            try:
                self._json(200, {"ok": True, "modules": tabs.toggle_module(url.path[len("/api/module/"):])})
            except KeyError:
                self._json(404, {"ok": False, "error": "Unknown module"})
            except Exception as e:
                self._json(200, {"ok": False, "error": str(e)})
            return
        if url.path == "/api/unlock-audio":
            try:
                speech.unlock_audio(self.client_address[0])
                self._json(200, {"ok": True})
            except Exception as e:
                self._json(200, {"ok": False, "error": str(e)})
            return
        if url.path == "/api/speak":
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            try:
                size = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                size = 0
            if ctype not in speech.SPEECH_TYPES or not 0 < size <= speech.SPEECH_MAX:
                self._json(400, {"ok": False, "error": "Send a wav/ogg/mp3 up to 8 MB"})
                return
            self._json(200, {"ok": True, "id": speech.set_speech(self.rfile.read(size), ctype)})
            return
        if not url.path.startswith("/api/action/"):
            self._json(404, {"ok": False, "error": "Not found"})
            return
        action_id = url.path[len("/api/action/"):]
        try:
            windowing.do_action(action_id)
            self._json(200, {"ok": True, "status": status()})
        except KeyError:
            self._json(404, {"ok": False, "error": "Unknown action"})
        except Exception as e:  # mostra l'errore sul pannello
            self._json(200, {"ok": False, "error": str(e), "status": status()})


class _Server(ThreadingHTTPServer):
    """Su Windows "riusa l'indirizzo" vuol dire che due EchoPad possono ascoltare sulla stessa porta (e risponde
    uno a caso: 02/12/2026, nella VM rispondeva la copia vecchia). Li' la porta si prende in esclusiva."""
    if config.WINDOWS:
        allow_reuse_address = False

        def server_bind(self):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()


def main():
    # Windows: con l'uscita in un file (o in una console vecchia) la codifica e' cp1252 e i caratteri del QR
    # (mezzi blocchi) facevano chiudere EchoPad (02/12/2026): al posto di quello che non si scrive, un "?"
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    os.makedirs(icons.CUSTOM_ICONS, exist_ok=True)
    if config.DEMO:
        demo.demo_setup()
        parent = os.getppid()

        def orphan_watch():                # EchoPad Control chiuso di colpo: la demo non resta accesa da sola
            while os.getppid() == parent:
                time.sleep(2)
            if os.path.basename(config.CONFIG_DIR).startswith("echopad-demo-"):   # la sua cartella temporanea
                shutil.rmtree(config.CONFIG_DIR, ignore_errors=True)
            os._exit(0)
        if os.environ.get("ECHOPAD_DEMO_PARENT") == str(parent):
            threading.Thread(target=orphan_watch, daemon=True).start()
        server = _Server(("127.0.0.1", config.PORT), Handler)
        print(f"EchoPad demo on http://127.0.0.1:{config.PORT}/?k={config.TOKEN} (nothing you press has any effect)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return
    if config.TEST:
        media.media_status = lambda: {"status": "none", "title": "", "artist": "", "position": None, "length": None,
                                      "source": None}
        media.music_volume = lambda: (None, False)
        discord.in_discord_call = lambda: False
        server = _Server(("127.0.0.1", config.PORT), Handler)
        print(f"EchoPad test copy on http://127.0.0.1:{config.PORT}/ (isolated from this PC's players and apps)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return
    try:
        server = _Server(("0.0.0.0", config.PORT), Handler)
    except OSError as e:
        print(f"EchoPad can't use port {config.PORT}: it's probably already running ({e}).", file=sys.stderr)
        sys.exit(1)
    print("EchoPad is running.")
    print(f"Open on your tablet / Echo:  {pairing.pair_url()}")
    pairing.qr_terminal(pairing.pair_url())
    print(f"QR code page on this PC:  http://127.0.0.1:{config.PORT}/pair")
    print("Stop with Ctrl+C.")
    pair = f"http://127.0.0.1:{config.PORT}/pair"
    if config.FIRST_RUN[0] and not os.environ.get("ECHOPAD_NO_OPEN"):
        if config.WINDOWS:
            threading.Timer(1.5, config.winsys.open_path, (pair,)).start()
        elif shutil.which("xdg-open"):
            threading.Timer(1.5, config.launch, (["xdg-open", pair],)).start()
    for tool in () if config.WINDOWS else ("playerctl", "wpctl", "wmctrl", "xdotool", "pactl"):
        if not shutil.which(tool):
            print(f"Warning: '{tool}' is missing.")
    threading.Thread(target=echodesk.startup, daemon=True).start()   # riprende il desktop dell'Echo se era acceso
    threading.Thread(target=media.track_player, daemon=True).start()
    threading.Thread(target=viz.watch_viz, daemon=True).start()
    threading.Thread(target=discord.watch_audio, daemon=True).start()
    if shutil.which("nvidia-smi"):
        threading.Thread(target=sensors._nvidia_reader, daemon=True).start()
    threading.Thread(target=viz.watch_temps, daemon=True).start()
    threading.Thread(target=settings.watch_obs, daemon=True).start()
    threading.Thread(target=notifications.watch_notifications, daemon=True).start()
    threading.Thread(target=echo_service.supervise, daemon=True).start()     # Windows: avvia e tiene acceso Echo
    threading.Thread(target=games.watch_playtime, daemon=True).start()
    threading.Thread(target=routines.watch_routine_times, daemon=True).start()
    threading.Thread(target=night_mode.watch_night, daemon=True).start()
    if updates.INSTALLED:
        threading.Thread(target=updates.watch_updates, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEchoPad chiuso.")
