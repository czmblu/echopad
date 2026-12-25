"""Mornye nella scheda Music (12/12/2026): coda, playlist, casuale e ripetizione.

Via MPRIS Mornye da' solo play/pausa, avanti, indietro e volume. Il resto arriva da due parti:
- dai suoi file (sola lettura): la coda, le playlist, casuale e ripetizione si VEDONO subito;
- da Mornye Link, il collegamento che Mornye offre al telefono: serve per COMANDARLI. Si abbina una volta con il
  codice di 6 cifre che Mornye mostra (Settings -> Mornye on your phone -> Pair a phone).
EchoPad parla solo con il Mornye di questo PC (127.0.0.1) e controlla sempre il suo certificato.
Protocollo: lib/services/link/ in github.com/mornyeapp/Mornye (LGPL-3.0; qui non c'e' codice suo).
"""
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import socket
import sqlite3
import ssl
import threading
import time
import urllib.parse
import urllib.request
import zlib

from . import config

HOST, PORTS = "127.0.0.1", range(47710, 47730)
API = "/mornye/v1/"
FILE = os.path.join(config.CONFIG_DIR, "mornye.json")      # abbinamento: chiave data da Mornye, leggibile solo da te
HOW = "In Mornye on the PC: Settings → Mornye on your phone → Pair a phone"

_lock = threading.RLock()
_link = {"loaded": False, "data": None, "port": None}
_live = {"state": None, "at": 0.0}
_wanted = [0.0]
_wake = threading.Event()
_thread = [None]
_db = {"stamp": None, "session": None}
_playing_list = {"id": "", "songs": frozenset()}


class LinkError(RuntimeError):
    pass


def data_dir():
    if config.WINDOWS:
        base = os.environ.get("APPDATA", "")
        places = [os.path.join(base, "zarz", "Mornye"), os.path.join(base, "com.zarz.mornye")]
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
        places = [os.path.join(base, "com.zarz.mornye")]
    return next((p for p in places if os.path.isdir(p)), None)


# ---- i file di Mornye (sola lettura) ------------------------------------------------------------

def _query(name, sql, args=()):
    folder = data_dir()
    path = os.path.join(folder, name) if folder else ""
    if not path or not os.path.exists(path):
        return []
    uri = "file:" + urllib.request.pathname2url(path) + "?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True, timeout=0.5)
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return []


def _stamp(name):
    folder, out = data_dir(), []
    for end in ("", "-wal"):
        try:
            st = os.stat(os.path.join(folder or "", name + end))
            out.append((st.st_mtime_ns, st.st_size))
        except OSError:
            out.append(None)
    return out


def _session():
    """La coda salvata da Mornye: {"items", "index", "shuffle", "repeat"} o None."""
    with _lock:
        stamp = _stamp("app_state.db")
        if stamp == _db["stamp"]:
            return _db["session"]
        rows = _query("app_state.db", "SELECT media_json, current_index, shuffle, repeat_mode FROM playback_session "
                                      "WHERE id = 1")
        out = None
        if rows:
            try:
                raw = rows[0][0]
                media = json.loads(raw if isinstance(raw, str) else bytes(raw).decode("utf-8"))
                out = {"items": [{"title": str(m.get("title") or ""), "artist": str(m.get("artist") or ""),
                                  "ms": m.get("durationMs") or 0, "art": str(m.get("artUri") or "")}
                                 for m in media if isinstance(m, dict)],
                       "index": int(rows[0][1] or 0), "shuffle": bool(rows[0][2]), "repeat": str(rows[0][3] or "none")}
            except (ValueError, TypeError, UnicodeDecodeError):
                out = None
        _db.update(stamp=stamp, session=out)
        return out


def playlists():
    rows = _query("library_collections.db",
                  "SELECT p.id, p.name, (SELECT COUNT(*) FROM playlist_tracks t WHERE t.playlist_id = p.id) "
                  "FROM playlists p ORDER BY p.created_at DESC, p.rowid DESC")
    return [{"list": "mornye-" + str(i), "name": str(n)[:80], "src": f"{c} song" + ("" if c == 1 else "s")}
            for i, n, c in rows if c]


def _playlist_refs(pid):
    refs = []
    for (raw,) in _query("library_collections.db", "SELECT track_json FROM playlist_tracks WHERE playlist_id = ? "
                                                   "ORDER BY added_at ASC, rowid ASC", (pid,)):
        try:
            t = json.loads(raw)
        except ValueError:
            continue
        if not t.get("name"):
            continue
        ref = {"title": t["name"], "artist": t.get("artistName") or ""}
        if t.get("albumName"):
            ref["album"] = t["albumName"]
        if t.get("duration"):
            ref["durationMs"] = int(t["duration"]) * 1000
        if t.get("isrc"):
            ref["isrc"] = t["isrc"]
        refs.append(ref)
    return refs


# ---- Mornye Link ----------------------------------------------------------------------------------

def _saved():
    with _lock:
        if not _link["loaded"]:
            _link["loaded"] = True
            try:
                with open(FILE, encoding="utf-8") as f:
                    d = json.load(f)
                if all(isinstance(d.get(k), str) and d[k] for k in ("device", "key", "fingerprint")):
                    _link["data"] = d
            except (OSError, ValueError):
                pass
        return _link["data"]


def linked():
    return _saved() is not None


def _save(data):
    with _lock:
        _link.update(loaded=True, data=data, port=None)
        _live.update(state=None, at=0.0)
        if data is None:
            try:
                os.remove(FILE)
            except OSError:
                pass
            return
        os.makedirs(os.path.dirname(FILE), exist_ok=True)
        fd = os.open(FILE + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(FILE + ".tmp", FILE)


def _http(port, method, op, body=None, key=None, fingerprint=None, timeout=4):
    """Una richiesta a Mornye: (codice, risposta JSON, impronta del certificato)."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE         # certificato fatto in casa da Mornye: qui sotto se ne controlla l'impronta
    con = http.client.HTTPSConnection(HOST, port, timeout=timeout, context=ctx)
    try:
        con.connect()
        seen = hashlib.sha256(con.sock.getpeercert(binary_form=True) or b"").hexdigest()
        if fingerprint and not hmac.compare_digest(seen, fingerprint):
            raise LinkError("This isn't the Mornye you connected")
        headers = {"Accept": "application/json"}
        if key:
            headers["Authorization"] = "Bearer " + key
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        con.request(method, API + op, body=data, headers=headers)
        r = con.getresponse()
        raw = r.read(8_000_000)
        try:
            answer = json.loads(raw) if raw else None
        except ValueError:
            answer = None
        return r.status, answer, seen
    finally:
        con.close()


def _open_ports():
    for port in ([_link["port"]] if _link["port"] else []) + [p for p in PORTS if p != _link["port"]]:
        try:
            socket.create_connection((HOST, port), 0.5).close()
        except OSError:
            continue
        yield port


def _call(method, op, body=None, timeout=4):
    """Una richiesta al Mornye abbinato."""
    d = _saved()
    if not d:
        raise LinkError("Connect Mornye first: tap Up next")
    for port in _open_ports():
        try:
            code, answer, _ = _http(port, method, op, body, d["key"], d["fingerprint"], timeout)
        except (LinkError, ssl.SSLError):
            continue                        # su quella porta c'e' altro: si prova la prossima
        except (OSError, http.client.HTTPException):
            raise LinkError("Mornye isn't answering")
        _link["port"] = port
        if code == 401:
            _save(None)                     # tolto da Mornye (Settings -> Mornye on your phone)
            raise LinkError("Mornye doesn't know EchoPad any more: connect it again")
        if not 200 <= code < 300:
            msg = answer.get("message") if isinstance(answer, dict) else None
            raise LinkError(str(msg or f"Mornye said no ({code})")[:120])
        return answer
    raise LinkError("Can't reach Mornye: is “Mornye on your phone” on in its settings?")


def pair(pin):
    """Abbina EchoPad con il codice di 6 cifre mostrato da Mornye."""
    if not re.fullmatch(r"[0-9]{6}", pin or ""):
        raise LinkError("The code has 6 digits")
    for port in _open_ports():
        try:
            code, info, seen = _http(port, "GET", "info")
        except (OSError, ssl.SSLError, http.client.HTTPException):
            continue
        if code != 200 or not isinstance(info, dict) or not info.get("serverId"):
            continue
        fp = str(info.get("fingerprint", "")).lower()
        if fp != seen:
            raise LinkError("Mornye's certificate doesn't match: not connected")
        if info.get("protocol") != 1:
            raise LinkError("This version of Mornye isn't supported yet")
        device = secrets.token_hex(16)
        proof = hmac.new(pin.encode(), f"mornye-link-pair-v1:{fp}:{device}".encode(), hashlib.sha256).hexdigest()
        try:
            code, answer, _ = _http(port, "POST", "pair", {"deviceId": device, "name": "EchoPad",
                                                           "platform": "windows" if config.WINDOWS else "linux",
                                                           "proof": proof}, fingerprint=fp, timeout=10)
        except (OSError, http.client.HTTPException):
            raise LinkError("Mornye isn't answering")
        error = answer.get("error") if isinstance(answer, dict) else ""
        if code == 429:
            raise LinkError("Too many tries: wait a moment, then ask Mornye for a new code")
        if error == "bad_proof":
            raise LinkError("Wrong code")
        if error == "pairing_closed":
            raise LinkError("Mornye isn't showing a code. " + HOW)
        if not 200 <= code < 300 or not isinstance(answer, dict) or not answer.get("apiKey"):
            raise LinkError(f"Mornye said no ({code})")
        _save({"device": device, "key": answer["apiKey"], "fingerprint": fp})
        _refresh()
        return
    raise LinkError("Can't reach Mornye: open it and turn on Settings → Mornye on your phone")


def _refresh():
    state = _call("GET", "state")
    if isinstance(state, dict):
        _live.update(state=state, at=time.monotonic())
    return _live["state"]


def _watch():
    """Tiene aggiornato lo stato mentre qualcuno guarda EchoPad e il lettore e' Mornye; poi si ferma."""
    wait = 1.5
    while time.monotonic() - _wanted[0] < 20:
        try:
            if linked():
                _refresh()
            wait = 1.5
        except LinkError:
            wait = min(wait * 2, 15)
        except Exception:
            wait = 15
        _wake.wait(wait)
        _wake.clear()
    with _lock:
        _thread[0] = None


def _watching():
    _wanted[0] = time.monotonic()
    with _lock:
        if linked() and _thread[0] is None:
            _thread[0] = threading.Thread(target=_watch, daemon=True)
            _thread[0].start()


def _state():
    """Lo stato vero da Mornye Link, se e' fresco."""
    return _live["state"] if linked() and time.monotonic() - _live["at"] < 8 else None


# ---- per la scheda Music --------------------------------------------------------------------------

def _items():
    """(brani, indice del brano in corso): dal collegamento, altrimenti dalla coda salvata."""
    live, saved = _state(), _session()
    if live is None:
        return (saved["items"], saved["index"]) if saved else ([], -1)
    arts = {}
    for it in (saved or {}).get("items", []):
        arts.setdefault((it["title"], it["artist"]), it["art"])
    out = [{"title": t.get("title", ""), "artist": t.get("artist", ""), "ms": t.get("durationMs") or 0,
            "art": arts.get((t.get("title", ""), t.get("artist", "")), "")} for t in live.get("queue") or []]
    return out, live.get("index", -1)


def _current(items, index, title):
    """L'indice salvato puo' essere indietro di un brano: vale il titolo che sta suonando."""
    if not title or (0 <= index < len(items) and items[index]["title"] == title):
        return index
    same = [i for i, it in enumerate(items) if it["title"] == title]
    return min(same, key=lambda i: abs(i - index)) if same else index


def queue(title, art_url):
    """La coda come la vuole la pagina. `art_url` trasforma un file:// in un indirizzo che l'Echo puo' aprire."""
    items, index = _items()
    index = _current(items, index, title)
    out = []
    for i, it in enumerate(items):
        if abs(i - max(index, 0)) > 200:
            continue
        sec = int(it["ms"] / 1000)
        out.append({"i": i, "title": it["title"], "artist": it["artist"], "sel": i == index,
                    "dur": f"{sec // 60}:{sec % 60:02d}" if sec else "",
                    "thumb": art_url(it["art"]) if it["art"].startswith("file://") else
                    it["art"] if it["art"].startswith("https://") and not config.offline() else ""})
    return out


def media_extra(title):
    """Quello che MPRIS non dice, da aggiungere a media_status()."""
    _watching()
    live, saved = _state(), _session()
    if live is None and saved is None:
        return {"caps": ["queue", "lists"] if data_dir() else ["queue"], "qrev": "m", "connect": not linked()}
    items, index = _items()
    src = live or saved
    mode = str(src.get("repeat") or "none")
    rev = zlib.crc32(json.dumps([[(i["title"], i["artist"]) for i in items], _current(items, index, title)]).encode())
    return {"caps": ["queue", "lists"] + (["shuffle", "repeat"] if linked() else []),
            "shuffle": bool(src.get("shuffle")), "repeat": {"one": "ONE", "all": "ALL"}.get(mode, "NONE"),
            "qrev": "m%d" % rev, "connect": not linked()}


def current_list():
    """La playlist fatta partire da EchoPad, finche' in coda ci sono i suoi brani."""
    songs = {(i["title"], i["artist"]) for i in _items()[0]}
    return _playing_list["id"] if songs and songs == _playing_list["songs"] else ""


def _command(action, **args):
    _call("POST", "command", {"action": action, "args": args})
    try:
        _refresh()
    except LinkError:
        pass


def shuffle():
    _command("shuffle", enabled=not _refresh().get("shuffle"))


def repeat():
    """Come in YouTube Music: niente -> tutta la coda -> un brano -> niente."""
    _command("repeat", mode={"none": "all", "all": "one"}.get(_refresh().get("repeat"), "none"))


def jump(i):
    """Fa partire un brano della coda. La coda puo' essere cambiata da quando la pagina l'ha disegnata."""
    shown = _items()[0]
    if not 0 <= i < len(shown):
        raise LinkError("That song is no longer in the queue")
    want = (shown[i]["title"], shown[i]["artist"])
    now = [(t.get("title", ""), t.get("artist", "")) for t in _refresh().get("queue") or []]
    same = [n for n, t in enumerate(now) if t == want]
    if not same:
        raise LinkError("That song is no longer in the queue")
    _command("jump", index=min(same, key=lambda n: abs(n - i)))
    if not _refresh().get("playing"):
        _command("play")


def open_playlist(lid):
    """Fa partire una playlist di Mornye (`mornye-<id>`)."""
    refs = _playlist_refs(lid[len("mornye-"):])
    if not refs:
        raise LinkError("This playlist is empty")
    start = secrets.randbelow(len(refs)) if _refresh().get("shuffle") else 0
    # stesso titolo e artista ma durata diversa (un'altra edizione del brano): Mornye lo salta, se gliela si dice
    check = _call("POST", "handoff/play", {"queue": refs, "check": True}, timeout=30) or {}
    for i in check.get("missing") or []:
        if isinstance(i, int) and 0 <= i < len(refs):
            refs[i].pop("durationMs", None)
    answer = _call("POST", "handoff/play", {"queue": refs, "index": start, "positionMs": 0, "playing": True},
                   timeout=30) or {}
    if not answer.get("resolved"):
        raise LinkError("None of these songs are on this PC")
    try:
        state = _refresh() or {}
        _playing_list.update(id=lid, songs=frozenset((t.get("title", ""), t.get("artist", ""))
                                                     for t in state.get("queue") or []))
    except LinkError:
        pass
