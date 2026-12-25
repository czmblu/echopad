"""EchoPad: media (diviso da echopad.py l'01/12/2026)."""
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

from . import app_buttons, config, icons, mornye, ytmusic

if config.WINDOWS:
    from . import winmedia, winvolume


# ---------------------------------------------------------------------------
# Audio (PipeWire tramite wpctl) e lettori multimediali (playerctl)
# ---------------------------------------------------------------------------
SINK = "@DEFAULT_AUDIO_SINK@"


_audio = {"vol": None, "muted": None, "call": False}


_audio_lock = threading.Lock()


def get_volume():
    """Volume dalla memoria (aggiornata a eventi da watch_audio)."""
    if config.WINDOWS:                   # Windows: nessun evento che la aggiorni, si legge ogni volta (e' veloce)
        return refresh_volume()
    with _audio_lock:
        if _audio["vol"] is not None:
            return _audio["vol"], _audio["muted"]
    return refresh_volume()


def refresh_volume():
    vol, muted = _read_volume()
    with _audio_lock:
        _audio.update(vol=vol, muted=muted)
    return vol, muted


def _read_volume():
    if config.WINDOWS:                   # Windows: Core Audio (winvolume.py)
        try:
            return winvolume.master()
        except Exception:
            return None, None
    out = config.run(["wpctl", "get-volume", SINK])
    if not out:
        return None, None
    m = re.search(r"Volume:\s*([\d.]+)", out)
    vol = float(m.group(1)) if m else None
    return vol, "[MUTED]" in out


def set_volume(delta):
    vol, _ = get_volume()
    if vol is None:
        raise RuntimeError("Cannot read the volume (wpctl)")
    new = max(0.0, min(app_buttons.VOLUME_MAX, vol + delta))
    if config.WINDOWS:
        winvolume.set_master(level=new)
    elif config.run(["wpctl", "set-volume", SINK, f"{new:.2f}"]) is None:
        raise RuntimeError("Cannot change the volume")
    refresh_volume()


def set_volume_abs(level):
    """Volume generale dell'uscita a `level` (0..1)."""
    level = max(0.0, min(app_buttons.VOLUME_MAX, level))
    if config.WINDOWS:
        winvolume.set_master(level=level)
    elif config.run(["wpctl", "set-volume", SINK, f"{level:.2f}"]) is None:
        raise RuntimeError("Cannot change the volume")
    refresh_volume()


# ---------------------------------------------------------------------------
# Volume della musica: i pulsanti di EchoPad cambiano solo il flusso audio del lettore
# (es. la scheda di YouTube Music in Firefox), non l'uscita di tutto il PC.
# Firefox non lascia cambiare il volume via MPRIS (dice sempre 1.0), quindi si agisce sul
# flusso in PipeWire con pactl. Nota: PipeWire ricorda il volume per app (Firefox).
# ---------------------------------------------------------------------------
def _pct(text):
    try:
        return float(str(text).rstrip("%")) / 100
    except ValueError:
        return None


def player_streams():
    """[(indice, volume 0..1, muto)] dei flussi audio del lettore che sta suonando."""
    with _media_lock:
        parts = _media["parts"]
    if not parts:
        return []
    if config.WINDOWS:                   # Windows (03/12/2026): le sessioni audio del programma del lettore
        try:
            return [(pid, vol, muted) for pid, _, vol, muted in winvolume.app_sessions(_win_exes(parts))]
        except Exception:
            return []
    name, title, url = (parts[5] or "").split(".")[0].lower(), parts[2] or "", parts[6] or ""
    out = config.run(["pactl", "-f", "json", "list", "sink-inputs"])
    try:
        streams = json.loads(out) if out else []
    except ValueError:
        return []
    mine, best = [], []
    for st in streams:
        pr = st.get("properties", {})
        app = (str(pr.get("application.name", "")) + " " + str(pr.get("application.process.binary", ""))).lower()
        if not name or name not in app:
            continue
        vols = [_pct(c.get("value_percent")) for c in (st.get("volume") or {}).values()]
        vols = [v for v in vols if v is not None]
        item = (st["index"], sum(vols) / len(vols) if vols else None, bool(st.get("mute")))
        mine.append(item)
        media = str(pr.get("media.name", ""))
        if (title and title in media) or ("music.youtube.com" in url and "YouTube Music" in media):
            best.append(item)
    return best or mine


def _win_exes(parts):
    """Windows: i programmi (senza .exe) che suonano l'audio del lettore mostrato."""
    return winvolume.player_exes((parts[5] or "").lower()) if parts else set()


def _win_set_music(level=None, mute=None):
    with _media_lock:
        parts = _media["parts"]
    if not parts or not winvolume.set_app(_win_exes(parts), level=level, mute=mute):
        raise RuntimeError("No music playing")


_pvol = {"t": 0.0, "inst": None, "v": None}


def player_volume(fresh=False):
    """Volume dentro il lettore (MPRIS "Volume", 0..1), se ce l'ha: Mornye, VLC, Spotify app...
    I browser no (dicono 1.0 e lo ignorano). Letto al massimo ogni 1,5 s. (07/12/2026)"""
    if config.WINDOWS:
        return None
    with _media_lock:
        parts, inst = _media["parts"], _media.get("player")
    if not parts or any(x in (parts[5] or "").lower() for x in BROWSERS):
        return None
    now = time.monotonic()
    if fresh or inst != _pvol["inst"] or now - _pvol["t"] > 1.5:
        out = (pctl("volume") or "").strip().replace(",", ".")
        try:
            v = float(out)
        except ValueError:
            v = None
        _pvol.update(t=now, inst=inst, v=v if v is not None and 0 <= v <= 1.5 else None)
    return _pvol["v"]


def _set_player_volume(value):
    """True se il lettore ha un volume suo e l'ha preso."""
    if player_volume() is None:
        return False
    value = max(0.0, min(1.0, value))
    if pctl("volume", f"{value:.3f}") is None:
        return False
    _pvol.update(t=time.monotonic(), v=value)
    return True


def music_volume():
    """(volume 0..1, muto) della musica, oppure (None, None) se non suona niente."""
    st = player_streams()
    own = player_volume()
    if own is not None:                  # il volume che si vede anche nel lettore; il muto resta del flusso
        return own, bool(st and st[0][2])
    if not st or st[0][1] is None:
        return None, None
    return st[0][1], st[0][2]


def set_music_volume(delta):
    own = player_volume(fresh=True)
    if own is not None and _set_player_volume(own + delta):
        return
    st = player_streams()
    if config.WINDOWS and not st:     # Windows senza sessione del lettore: il volume generale (come i tasti)
        set_volume(delta)
        return
    if not st or st[0][1] is None:
        raise RuntimeError("No music playing")
    new = max(0.0, min(app_buttons.VOLUME_MAX, st[0][1] + delta))
    if config.WINDOWS:
        _win_set_music(level=new)
        return
    for idx, _, _ in st:
        config.run(["pactl", "set-sink-input-volume", str(idx), f"{round(new * 100)}%"])


def set_music_volume_abs(value):
    if config.WINDOWS:
        _win_set_music(level=max(0.0, min(app_buttons.VOLUME_MAX, value)))
        return
    if _set_player_volume(value):
        return
    st = player_streams()
    if not st:
        raise RuntimeError("No music playing")
    for idx, _, _ in st:
        config.run(["pactl", "set-sink-input-volume", str(idx), f"{round(max(0.0, min(app_buttons.VOLUME_MAX, value)) * 100)}%"])


def toggle_music_mute():
    if config.WINDOWS:
        st = player_streams()
        if st:
            _win_set_music(mute=not st[0][2])
        else:
            config.winsys.keys("mute")    # nessuna sessione del lettore: il muto generale
        return
    st = player_streams()
    if not st:
        raise RuntimeError("No music playing")
    for idx, _, _ in st:
        config.run(["pactl", "set-sink-input-mute", str(idx), "0" if st[0][2] else "1"])


def pctl(*args):
    """playerctl sul lettore attivo (quello che EchoPad mostra), non sul primo che capita."""
    with _media_lock:
        inst = _media.get("player")
    return config.run(["playerctl"] + (["-p", inst] if inst else []) + list(args))


_WIN_KEYS = {"play-pause": "play_pause", "play": "play_pause", "pause": "play_pause", "next": "next",
             "previous": "prev", "stop": "stop"}


def _win_player():
    """Windows: l'app del lettore mostrato, se si puo' comandare direttamente (pacchetti winrt)."""
    if not (config.WINDOWS and winmedia.AVAILABLE):
        return None
    with _media_lock:
        return _media.get("player")


def player(command):
    if config.WINDOWS:            # Windows: il lettore mostrato; senza winrt i tasti multimediali
        inst = _win_player()
        if inst:
            if not winmedia.control(inst, command):
                raise RuntimeError(f"{music_platform(_media['parts'])[1]} didn't accept the command")
            return
        if command not in _WIN_KEYS:
            raise RuntimeError("Not available on Windows yet")
        config.winsys.keys(_WIN_KEYS[command])
        return
    if not shutil.which("playerctl"):
        raise RuntimeError("playerctl missing: sudo apt install playerctl")
    if pctl(command) is None:
        raise RuntimeError("No active player")


def _seconds(us):
    """Converte i microsecondi di playerctl in secondi (None se mancano)."""
    try:
        return round(int(float(us)) / 1_000_000, 1)
    except (TypeError, ValueError):
        return None


def _track_info():
    """(stato, chiave del brano, posizione, durata) del lettore attivo."""
    fmt = "{{status}}\t{{xesam:url}}\t{{title}}\t{{position}}\t{{mpris:length}}"
    out = pctl("metadata", "--format", fmt)
    if not out:
        return None
    p = (out.split("\t") + [""] * 5)[:5]
    return p[0].lower(), (p[1] or p[2]), _seconds(p[3]), _seconds(p[4])


# ---------------------------------------------------------------------------
# Stima della posizione nel brano
# ---------------------------------------------------------------------------
_est = {"key": None, "pos": 0.0, "at": 0.0, "playing": False,
        "length": None, "last_real": None}


_est_lock = threading.Lock()


def estimate(status, key, real_pos, length):
    """Aggiorna e restituisce la posizione stimata (secondi) del brano `key`."""
    now = time.monotonic()
    with _est_lock:
        if key != _est["key"]:  # canzone nuova: si riparte da zero
            _est.update(key=key, pos=0.0, at=now, length=None, last_real=None)
        elif _est["playing"]:
            _est["pos"] += now - _est["at"]
        _est["at"] = now
        _est["playing"] = status == "playing"
        if length:
            _est["length"] = length
        # posizione vera dal lettore: si usa solo se e' credibile (non ferma a ~0
        # e, durante la riproduzione, in movimento rispetto alla lettura precedente)
        if real_pos is not None and real_pos > 0.5:
            if status != "playing" or real_pos != _est["last_real"]:
                _est["pos"] = real_pos
            _est["last_real"] = real_pos
        total = _est["length"]
        if total and _est["pos"] > total + 1:  # canzone ripetuta: ricomincia
            _est["pos"] %= total
        return _est["pos"]


def estimate_set(pos):
    with _est_lock:
        _est["pos"] = max(0.0, pos)
        _est["at"] = time.monotonic()


def estimate_now():
    with _est_lock:
        pos = _est["pos"]
        if _est["playing"]:
            pos += time.monotonic() - _est["at"]
        return pos


def estimate_at_start():
    """All'avvio di EchoPad parte la stima della posizione del brano in corso. Mai toccare il lettore: fino
    all'01/12/2026 qui, se il lettore non diceva la posizione, lo si riportava a 0, e i video di Firefox
    ripartivano dall'inizio a ogni avvio di EchoPad (anche delle copie di prova)."""
    info = _track_info()
    if info:
        status, key, position, length = info
        estimate(status, key, position, length)


# campi: 0 stato, 1 artista, 2 titolo, 3 posizione, 4 durata, 5 nome, 6 url, 7 istanza, 8 album,
#        9 copertina, 10 casuale, 11 ripetizione
MEDIA_FMT = ("{{status}}\t{{artist}}\t{{title}}\t{{position}}\t{{mpris:length}}"
             "\t{{playerName}}\t{{xesam:url}}\t{{playerInstance}}\t{{album}}\t{{mpris:artUrl}}"
             "\t{{shuffle}}\t{{loop}}")


MEDIA_FIELDS = 12


_media = {"parts": None, "player": None}   # lettore mostrato (None = nessun lettore)


# tutti i lettori aperti (24/11/2026): istanza -> {"parts", "t" ultimo cambio, "since" da quando suona}.
# Si mostra quello che ha iniziato a suonare per ultimo; se nessuno suona, l'ultimo che e' cambiato.
_players = {}


_media_lock = threading.Lock()


def _pick_player():
    """Sceglie il lettore da mostrare tra quelli aperti (chiamata con _media_lock preso)."""
    if not _players:
        return None, None
    playing = [(v["since"], k) for k, v in _players.items() if v["parts"][0].lower() == "playing"]
    inst = max(playing)[1] if playing else max((v["t"], k) for k, v in _players.items())[1]
    return inst, _players[inst]["parts"]


def _media_update(parts, gone=None):
    now = time.monotonic()
    with _media_lock:
        if gone:
            _players.pop(gone, None)
        if parts:
            inst = parts[7] or parts[5]
            old = _players.get(inst)
            if old and old["parts"][:3] + old["parts"][4:] == parts[:3] + parts[4:]:
                old["parts"] = parts           # cambia solo la posizione (rilettura ogni 5 s): niente "ultimo cambio"
            else:
                was = old and old["parts"][0].lower() == "playing"
                since = old["since"] if was else now
                _players[inst] = {"parts": parts, "t": now, "since": since}
        _media["player"], parts = _pick_player()
        _media["parts"] = parts
    if parts:
        status, key = parts[0].lower(), parts[6] or parts[2]
        length = _seconds(parts[4])
        estimate(status, key, _seconds(parts[3]), length or youtube_length(parts[6]))


def track_player():
    """Segue il lettore a eventi: playerctl --follow scrive una riga solo quando
    cambia qualcosa (play/pausa, canzone, salto). Niente piu' domande ogni mezzo secondo."""
    if config.WINDOWS:            # Windows: le sessioni multimediali del sistema (winmedia.py)
        if winmedia.AVAILABLE:
            winmedia.watch_players(_media_update)
        return
    if shutil.which("playerctl"):
        estimate_at_start()
    threading.Thread(target=_prune_players, daemon=True).start()
    while True:
        if not shutil.which("playerctl"):
            time.sleep(10)
            continue
        try:
            # -a: tutti i lettori (Spotify, Firefox, Mornye...), una riga per lettore a ogni cambio
            proc = subprocess.Popen(["playerctl", "-a", "--follow", "metadata", "--format", MEDIA_FMT],
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            for line in proc.stdout:
                line = line.rstrip("\n")
                if line.strip():
                    _media_update((line.split("\t") + [""] * MEDIA_FIELDS)[:MEDIA_FIELDS])
        except OSError:
            pass
        with _media_lock:
            _players.clear()
        _media_update(None)
        time.sleep(2)             # playerctl si e' chiuso: lo riapro


def _read_all_players():
    """Stato di tutti i lettori aperti. Serve perche' "playerctl -a --follow" all'avvio ne descrive
    uno solo e degli altri scrive solo i cambiamenti successivi."""
    out = config.run(["playerctl", "-a", "metadata", "--format", MEDIA_FMT]) or ""
    seen = set()
    for line in out.splitlines():
        if line.strip():
            parts = (line.split("\t") + [""] * MEDIA_FIELDS)[:MEDIA_FIELDS]
            seen.add(parts[7] or parts[5])
            _media_update(parts)
    return seen


def _prune_players():
    """Ogni 5 s rilegge tutti i lettori e toglie quelli chiusi (--follow non sempre lo dice)."""
    while True:
        alive = _read_all_players() | set((config.run(["playerctl", "-l"]) or "").split())
        with _media_lock:
            dead = [k for k in _players if k not in alive]
        for k in dead:
            _media_update(None, gone=k)
        time.sleep(5)


# ---------------------------------------------------------------------------
# Durata da YouTube, quando Firefox non la comunica
# ---------------------------------------------------------------------------
YT_WATCH = "https://www.youtube.com/watch?v={}&hl=en"


VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{6,20}$")


_lengths = {}               # id video -> durata in secondi (None = non trovata / in corso)


_lengths_lock = threading.Lock()


def video_id(url):
    """Identificativo del video da un link di YouTube o YouTube Music."""
    u = urlparse(url or "")
    host = (u.hostname or "").lower()
    if host == "youtu.be":
        vid = u.path.strip("/")
    elif host == "youtube.com" or host.endswith(".youtube.com"):
        vid = parse_qs(u.query).get("v", [""])[0]
    else:
        return None
    return vid if VIDEO_ID.match(vid) else None


def parse_length(html):
    """Durata in secondi dalla pagina del video, oppure None."""
    m = re.search(r'"lengthSeconds"\s*:\s*"(\d+)"', html)
    if m:
        return float(m.group(1))
    m = re.search(r'"approxDurationMs"\s*:\s*"(\d+)"', html)
    if m:
        return round(int(m.group(1)) / 1000, 1)
    m = re.search(r'itemprop="duration"\s+content="PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?"', html)
    if m and any(m.groups()):
        h, mi, s = (int(x or 0) for x in m.groups())
        return float(h * 3600 + mi * 60 + s)
    return None


def _fetch_length(vid):
    import urllib.request
    if config.offline():
        return
    req = urllib.request.Request(YT_WATCH.format(vid), headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0",
        "Accept-Language": "en-US,en;q=0.9",
        "Cookie": "SOCS=CAI; CONSENT=YES+cb",  # evita la pagina dei cookie in Europa
    })
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            html = r.read(4_000_000).decode("utf-8", "replace")
    except Exception:
        html = ""
    secs = parse_length(html)
    with _lengths_lock:
        _lengths[vid] = secs


def youtube_length(url):
    """Durata del video (secondi) se gia' nota; altrimenti la chiede in background."""
    vid = video_id(url)
    if not vid:
        return None
    with _lengths_lock:
        if vid in _lengths:
            return _lengths[vid]
        _lengths[vid] = None  # richiesta in corso
    threading.Thread(target=_fetch_length, args=(vid,), daemon=True).start()
    return None


# ---------------------------------------------------------------------------
# Piattaforma di ascolto (24/11/2026): da nome del lettore e indirizzo
# ---------------------------------------------------------------------------
BROWSERS = ("firefox", "chromium", "chrome", "brave", "vivaldi", "opera", "edge", "librewolf", "zen")


def music_platform(parts):
    """(id, nome da mostrare) di quello che suona: ytmusic, spotify, spotify_web, youtube, mornye, ..."""
    if not parts:
        return None, ""
    name, url = (parts[5] or "").lower(), (parts[6] or "").lower()
    if "music.youtube.com" in url:
        return "ytmusic", "YouTube Music"
    if "open.spotify.com" in url:
        return "spotify_web", "Spotify Web"
    if name.startswith("spotify") or name.startswith("spotifyd") or name.startswith("spot"):
        return "spotify", "Spotify"
    if "mornye" in name:
        return "mornye", "Mornye"
    if "youtube.com" in url or "youtu.be" in url:
        return "youtube", "YouTube"
    if "soundcloud.com" in url:
        return "soundcloud", "SoundCloud"
    if any(b in name for b in BROWSERS):
        return "browser", name.split(".")[0].title()
    pretty = {"vlc": "VLC", "mpv": "mpv", "rhythmbox": "Rhythmbox", "strawberry": "Strawberry",
              "elisa": "Elisa", "audacious": "Audacious", "celluloid": "Celluloid", "lollypop": "Lollypop",
              # Windows (nomi da winmedia.player_name)
              "mediaplayer": "Media Player", "applemusic": "Apple Music", "itunes": "iTunes", "aimp": "AIMP",
              "musicbee": "MusicBee", "amazonmusic": "Amazon Music", "tidal": "TIDAL", "deezer": "Deezer"}
    base = name.split(".")[0]
    return base or "player", pretty.get(base, base.title() or "Player")


def mpris_loop_next(cur):
    """Ripetizione come in YouTube Music: niente -> tutta la lista -> un brano -> niente."""
    return {"None": "Playlist", "Playlist": "Track"}.get(cur or "None", "None")


def mpris_music_cmd(cmd, value=None):
    """I tasti della scheda Music per i lettori diversi da YouTube Music (via MPRIS e PipeWire)."""
    with _media_lock:
        parts = _media["parts"]
    if not parts:
        raise RuntimeError("Nothing is playing")
    label = music_platform(parts)[1]
    browser = any(x in (parts[5] or "").lower() for x in BROWSERS)
    if cmd in ("shuffle", "repeat") and music_platform(parts)[0] == "mornye":
        mornye.shuffle() if cmd == "shuffle" else mornye.repeat()
        return
    if cmd in ("shuffle", "repeat") and browser:
        raise RuntimeError(f"Shuffle and repeat aren't shared by {label} in the browser")
    if cmd in ("shuffle", "repeat") and _win_player():
        if not winmedia.control(_win_player(), cmd):
            raise RuntimeError(f"{label} doesn't share {cmd}")
    elif cmd == "shuffle":
        if parts[10] not in ("true", "false") or pctl("shuffle", "Toggle") is None:
            raise RuntimeError(f"{label} doesn't share shuffle")
    elif cmd == "repeat":
        if not parts[11] or pctl("loop", mpris_loop_next(parts[11])) is None:
            raise RuntimeError(f"{label} doesn't share repeat")
    elif cmd == "volume":
        set_music_volume_abs((value or 0) / 100)
    elif cmd == "mute":
        toggle_music_mute()
    elif cmd in ("playpause", "next", "prev"):
        {"playpause": lambda: player("play-pause"), "next": lambda: player("next"), "prev": previous_track}[cmd]()
    else:
        raise RuntimeError(f"Not available on {label}")


def ytm_use():
    """Lo stato dello script, se e' lui il lettore da mostrare e comandare."""
    st = ytmusic.ytm_state()
    if not st:
        return None
    with _media_lock:
        parts = _media["parts"]
    # sta suonando qualcos'altro (un video, un altro lettore) e YouTube Music e' fermo: vale MPRIS
    # sta suonando (o e' l'ultimo usato) un altro lettore e YouTube Music e' fermo: vale MPRIS
    if parts and "music.youtube.com" not in (parts[6] or "") and not st.get("playing"):
        return None
    return st


def ytm_command(cmd, **kw):
    """Manda un comando alla scheda di YouTube Music. False se lo script non c'e'."""
    if not ytm_use():
        return False
    with ytmusic._ytm_cond:
        ytmusic._ytm["cmds"].append(dict(cmd=cmd, **kw))
        ytmusic._ytm_cond.notify_all()
    return True


MUSIC_CMDS = ("like", "dislike", "shuffle", "repeat", "volume", "mute", "playqueue", "lyrics",
              "playpause", "next", "prev", "openlist")


LIST_RE = re.compile(r"^[\w-]{2,64}$")


ASSISTANT_PLAYLISTS = os.path.join(config.ASSISTANT_DIR, "playlists.txt")


_ytm_lists = {"items": []}


def mornye_title():
    """Il titolo che sta suonando se il lettore da mostrare e' Mornye, altrimenti None (12/12/2026)."""
    if ytm_use():
        return None
    with _media_lock:
        parts = _media["parts"]
    return (parts[2] or "") if parts and music_platform(parts)[0] == "mornye" else None


def music_queue():
    """La coda del lettore attivo: Mornye o la scheda di YouTube Music."""
    title = mornye_title()
    if title is not None:
        return {"items": mornye.queue(title, local_art_url), "rev": mornye.media_extra(title).get("qrev")}
    return {"items": _queue["by_tid"].get(ytmusic._ytm["tid"], []), "rev": _queue["rev"]}


def music_lists_now():
    """Le playlist del lettore attivo: quelle di Mornye, altrimenti Echo e YouTube Music."""
    if mornye_title() is not None:
        return {"items": mornye.playlists(), "current": mornye.current_list()}
    return music_playlists()


def music_playlists():
    """Playlist per la scheda Music: prima quelle di Echo (~/echo-voice/playlists.txt, sola lettura),
    poi quelle della libreria di YouTube Music lette dallo script; senza doppioni."""
    out, seen = [], set()
    try:
        for line in open(ASSISTANT_PLAYLISTS, errors="ignore"):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            name, sep, url = line.partition("|")
            m = re.search(r"[?&]list=([\w-]+)", url if sep else name)
            if m and m.group(1) not in seen:
                seen.add(m.group(1))
                out.append({"name": name.strip() if sep else "Playlist", "list": m.group(1), "src": "Echo"})
    except OSError:
        pass
    for it in _ytm_lists["items"]:
        lid = str(it.get("list", ""))
        if LIST_RE.match(lid) and lid not in seen and lid != "SE":     # SE = "Puntate per dopo" (podcast)
            seen.add(lid)
            out.append({"name": str(it.get("name", ""))[:80] or "Playlist", "list": lid, "src": "YouTube Music"})
    st = ytm_use() or {}
    return {"items": out, "current": st.get("list", "")}


def ytm_alive():
    """Lo script di YouTube Music risponde (anche se la pagina non ha ancora un brano o non e' il lettore attivo)."""
    with ytmusic._ytm_cond:
        return bool(ytmusic._ytm["state"]) and time.monotonic() - ytmusic._ytm["at"] <= ytmusic.YTM_FRESH


def ytm_send(cmd, **kw):
    """Come ytm_command, ma anche se in primo piano c'e' un altro lettore (es. un video su YouTube)."""
    if not ytm_alive():
        return False
    with ytmusic._ytm_cond:
        ytmusic._ytm["cmds"].append(dict(cmd=cmd, **kw))
        ytmusic._ytm_cond.notify_all()
    return True


# Comandi della musica per Echo (24/11/2026): prima "play/pause music" usavano playerctl sul primo lettore che
# capitava (e con Firefox la pausa via MPRIS non funziona), "play some music" apriva una finestra nuova di Firefox.
_last_list = [""]


def music_random():
    """Una playlist a caso tra quelle di Echo e quella della libreria di YouTube Music, mai la stessa di prima,
    aperta nella scheda di YouTube Music gia' aperta. Restituisce il nome."""
    items = music_playlists()["items"]
    if not items:
        raise RuntimeError("No playlists yet: open YouTube Music on the PC once")
    choices = [it for it in items if it["list"] != _last_list[0]] or items
    it = random.choice(choices)
    _last_list[0] = it["list"]
    open_playlist(it["list"])
    return it["name"]


def music_play():
    st = ytmusic.ytm_state()
    if st and not st.get("playing") and ytm_send("play"):
        return
    with _media_lock:
        parts = _media["parts"]
    if parts and parts[0].lower() == "paused":
        if "music.youtube.com" in (parts[6] or "") and ytm_send("play"):
            return
        player("play")
        return
    if not (st and st.get("playing")) and not (parts and parts[0].lower() == "playing"):
        music_random()                      # non c'e' niente da far ripartire: una playlist


def music_pause():
    """Mette in pausa tutto quello che suona: YouTube Music dallo script, gli altri lettori via MPRIS."""
    done = False
    st = ytmusic.ytm_state()
    if st and st.get("playing"):
        done = ytm_send("pause")
    with _media_lock:
        playing = [k for k, v in _players.items() if v["parts"][0].lower() == "playing"
                   and not ("music.youtube.com" in (v["parts"][6] or "") and done)]
    for inst in playing:
        if config.WINDOWS:
            try:
                done = winmedia.AVAILABLE and winmedia.control(inst, "pause") or done
            except Exception:
                pass
        elif config.run(["playerctl", "-p", inst, "pause"]) is not None:
            done = True
    if not done and not playing:
        raise RuntimeError("Nothing is playing")


def open_playlist(lid):
    if not LIST_RE.match(lid or ""):
        raise ValueError("Bad playlist")
    if lid.startswith("mornye-"):
        mornye.open_playlist(lid)
        return
    if not ytm_send("openlist", list=lid):
        # YouTube Music non e' aperto (o lo script non risponde): lo apre in Firefox
        config.launch(["firefox", f"https://music.youtube.com/watch?list={lid}"])


def ytm_wait_cmds(tid, wait):
    with ytmusic._ytm_cond:
        ytmusic._ytm_cond.wait_for(lambda: tid == ytmusic._ytm["tid"] and ytmusic._ytm["cmds"], timeout=wait)
        if tid == ytmusic._ytm["tid"] and ytmusic._ytm["cmds"]:
            out, ytmusic._ytm["cmds"] = ytmusic._ytm["cmds"], []
            return out
    return []


# ---------------------------------------------------------------------------
# Testi delle canzoni per il player: prima LRCLIB (sincronizzati riga per riga, scelta del
# 19/11: gli si mandano titolo, artista, album e durata), se non c'e' il testo di YouTube Music
# (LyricFind, non sincronizzato) letto dallo script. Cache su disco in ~/.cache/echopad/lyrics/.
# ---------------------------------------------------------------------------
LYRICS_DIR = os.path.join(config.CACHE_DIR, "lyrics")


LRCLIB = "https://lrclib.net/api"


LRCLIB_UA = "EchoPad/1.0 (lettore di testi locale)"


_lyr = {"key": None, "data": {"status": "none"}}


_lyr_lock = threading.Lock()


_queue = {"by_tid": {}, "rev": 0}       # coda di ogni scheda: si mostra quella della scheda attiva


LRC_RE = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")


def _lyrics_key(st):
    # id + titolo: al cambio di canzone l'id nell'indirizzo e il titolo non cambiano nello stesso istante,
    # e con il solo id si poteva salvare il testo della canzone di prima sotto l'id nuovo
    return (st.get("vid") or "") + "|" + (st.get("title") or "").strip().lower()


def _clean_title(t):
    t = re.sub(r"\s*[\(\[](?:con|feat\.?|ft\.?|with|prod\.?)[^\)\]]*[\)\]]", "", t or "", flags=re.I)
    t = re.sub(r"\s+-\s+(?:remaster|live|radio edit|official).*$", "", t, flags=re.I)
    return t.strip()


def parse_lrc(text):
    lines = []
    for raw in (text or "").splitlines():
        stamps = LRC_RE.findall(raw)
        words = LRC_RE.sub("", raw).strip()
        for m, sec in stamps:
            lines.append([round(int(m) * 60 + float(sec), 2), words])
    lines.sort(key=lambda x: x[0])
    return lines


def _lrclib(path, params):
    import urllib.parse
    import urllib.request
    if config.offline():
        return None
    url = f"{LRCLIB}/{path}?" + urllib.parse.urlencode(params)
    reqst = urllib.request.Request(url, headers={"User-Agent": LRCLIB_UA})
    try:
        with urllib.request.urlopen(reqst, timeout=8) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def fetch_lrclib(title, artist, album, dur):
    title, first_artist = _clean_title(title), re.split(r",| & | e | x ", artist or "")[0].strip()
    found = None
    if dur:
        found = _lrclib("get", {"track_name": title, "artist_name": artist, "album_name": album,
                                "duration": round(dur)})
    if not found or not (found.get("syncedLyrics") or found.get("plainLyrics") or found.get("instrumental")):
        res = _lrclib("search", {"track_name": title, "artist_name": first_artist}) or []
        if isinstance(res, list) and res:
            # il piu' vicino come durata, meglio se sincronizzato
            res.sort(key=lambda x: (abs((x.get("duration") or 0) - (dur or 0)) > 5, not x.get("syncedLyrics"),
                                    abs((x.get("duration") or 0) - (dur or 0))))
            found = res[0]
    if not found:
        return None
    if found.get("syncedLyrics"):
        return {"status": "synced", "lines": parse_lrc(found["syncedLyrics"]), "source": "LRCLIB"}
    if found.get("instrumental"):
        return {"status": "instrumental", "source": "LRCLIB"}
    if found.get("plainLyrics"):
        return {"status": "plain", "plain": found["plainLyrics"], "source": "LRCLIB"}
    return None


def _lyrics_file(key):
    import hashlib
    return os.path.join(LYRICS_DIR, hashlib.sha1(key.encode()).hexdigest()[:16] + ".json")


def _lyrics_set(key, data, save=True):
    with _lyr_lock:
        if _lyr["key"] != key:
            return
        _lyr["data"] = data
    if save and data.get("status") not in ("loading",):
        try:
            os.makedirs(LYRICS_DIR, exist_ok=True)
            with open(_lyrics_file(key), "w") as f:
                json.dump(data, f)
        except OSError:
            pass


def lyrics_for(st, ytm_fallback=True):
    """Chiamata a ogni stato dello script: al cambio di canzone cerca il testo (in un thread)."""
    key = _lyrics_key(st)
    if not key or not st.get("title"):
        return
    with _lyr_lock:
        if _lyr["key"] == key:
            return
        _lyr.update(key=key, data={"status": "loading"})
    try:
        with open(_lyrics_file(key)) as f:
            _lyrics_set(key, json.load(f), save=False)
            return
    except (OSError, ValueError):
        pass

    def work():
        time.sleep(1.2)                  # aspetta che id e titolo si siano assestati
        with _lyr_lock:
            if _lyr["key"] != key:
                return                   # nel frattempo e' cambiato ancora: ci pensa la chiamata nuova
        data = fetch_lrclib(st.get("title", ""), st.get("artist", ""), st.get("album", ""), st.get("dur"))
        if data:
            _lyrics_set(key, data)
        else:
            # niente su LRCLIB: si chiede allo script il testo di YouTube Music
            _lyrics_set(key, {"status": "loading", "source": "YouTube Music"}, save=False)
            if not ytm_fallback or not ytm_command("lyrics", vid=key):
                _lyrics_set(key, {"status": "none"})
    threading.Thread(target=work, daemon=True).start()


def lyrics_from_ytm(data):
    key, text = data.get("vid", ""), (data.get("text") or "").strip()
    src = (data.get("source") or "").strip()
    _lyrics_set(key, {"status": "plain", "plain": text, "source": "YouTube Music" + (f" · {src}" if src else "")}
                if text else {"status": "none"})


def music_lyrics():
    with _lyr_lock:
        return dict(_lyr["data"], key=_lyr["key"])


def ytm_media():
    """media_status() fatto con i dati veri della pagina."""
    st = ytm_use()
    if not st:
        return None
    status = "playing" if st.get("playing") else "paused"
    pos, dur = st.get("pos"), st.get("dur")
    # la stima di riserva resta allineata, cosi' se lo script si ferma riparte dal punto giusto
    with _media_lock:
        parts = _media["parts"]
    key = (parts[6] or parts[2]) if parts else st.get("title")
    with _est_lock:
        if pos is not None:
            _est.update(key=key, pos=pos, at=time.monotonic(), playing=status == "playing",
                        length=dur or _est["length"], last_real=None)
    return {
        "seekable": bool(dur), "status": status, "artist": st.get("artist", ""), "title": st.get("title", ""),
        "position": pos, "length": dur, "source": icons.source_icon("firefox", "https://music.youtube.com/"),
        "platform": "ytmusic", "label": "YouTube Music",
        "caps": ["seek", "like", "shuffle", "repeat", "queue", "lists", "lyrics"],
        "real": True, "album": st.get("album", ""), "art": st.get("art", ""), "like": st.get("like", ""),
        "repeat": st.get("repeat", ""), "shuffle": st.get("shuffle"), "key": _lyrics_key(st), "qrev": _queue["rev"],
    }


def previous_track():
    # avanti/indietro restano su MPRIS (funzionano); la posizione per decidere viene dai dati veri
    # (senza script) YouTube Music: se la canzone e' iniziata da qualche secondo, ⏮ la fa
    # ripartire da capo invece di tornare alla precedente
    if estimate_now() > app_buttons.RESTART_AFTER:
        estimate_set(0.0)
    player("previous")


def seek(position):
    """Sposta il brano a `position` secondi."""
    if ytm_command("seek", pos=max(0.0, position)):
        return
    if config.WINDOWS:
        inst = _win_player()
        if not inst or not winmedia.control(inst, "seek", position):
            raise RuntimeError("This player can't seek")
        estimate_set(position)
        return
    if not shutil.which("playerctl"):
        raise RuntimeError("playerctl missing: sudo apt install playerctl")
    if pctl("position", f"{max(0.0, position):.1f}") is None:
        raise RuntimeError("This player can't seek")
    estimate_set(position)


_local_art = collections.OrderedDict()   # codice -> percorso delle copertine annunciate dai lettori


def local_art_url(uri):
    """Indirizzo /media-art per la copertina file:// di un lettore (07/12/2026)."""
    path = urllib.parse.unquote(urllib.parse.urlparse(uri).path)
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return ""
    code = hashlib.md5(f"{path}|{mtime}".encode()).hexdigest()[:16]
    with _media_lock:
        _local_art[code] = path
        _local_art.move_to_end(code)
        while len(_local_art) > 600:         # la coda di Mornye ha una copertina per brano
            _local_art.popitem(last=False)
    return "/media-art?v=" + code + "&k=" + urllib.parse.quote(config.TOKEN)


def local_art(code):
    """(bytes, tipo) di una copertina annunciata da un lettore: solo quelle e solo immagini."""
    with _media_lock:
        path = _local_art.get(code)
    try:
        if not path or os.path.getsize(path) > 8_000_000:
            return None
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    mime = icons._mime(data)
    return (data, mime) if mime and mime != "image/svg+xml" else None


def media_status():
    real = ytm_media()                  # dati veri dalla pagina di YouTube Music, se c'e' lo script
    if real:
        return real
    empty = {"title": "", "artist": "", "position": None, "length": None, "source": None}
    if not (winmedia.AVAILABLE if config.WINDOWS else shutil.which("playerctl")):
        return {"status": "missing", **empty}
    with _media_lock:
        parts = _media["parts"]
    if not parts:
        return {"status": "none", **empty}
    status, artist, title = parts[0].lower(), parts[1], parts[2]
    player_length = _seconds(parts[4])
    # senza durata dal lettore, la si chiede a YouTube (barra solo da guardare)
    length = player_length or youtube_length(parts[6])
    real = None
    if player_length and status == "playing":
        # solo se il lettore la sa (su Windows arriva ogni secondo con la sessione)
        real = _seconds(parts[3]) if config.WINDOWS else _seconds(pctl("metadata", "--format", "{{position}}"))
    position = estimate(status, parts[6] or title, real, length)
    plat, label = music_platform(parts)
    caps = ["lyrics"] + (["seek"] if player_length else [])
    # i browser (Firefox, Chromium...) dicono di avere casuale e ripetizione ma li ignorano
    # Mornye pure (12/12/2026): quello che sa fare davvero lo dice mornye.media_extra()
    browser = plat == "mornye" or any(x in (parts[5] or "").lower() for x in BROWSERS)
    if parts[10] in ("true", "false") and not browser:
        caps.append("shuffle")
    if parts[11] in ("None", "Track", "Playlist") and not browser:
        caps.append("repeat")
    art = parts[9] if parts[9].startswith(("https://", "http://")) else ""
    if parts[9].startswith("file://") and not config.WINDOWS:
        art = local_art_url(parts[9])    # file:// (Mornye, VLC...): l'Echo non lo vede, lo serve /media-art
    if config.WINDOWS and parts[9]:      # Windows: la copertina e' in memoria (winmedia), la serve /media-art
        art = "/media-art?v=" + parts[9] + "&k=" + urllib.parse.quote(config.TOKEN)
    key = "mpris|" + (parts[6] or "") + "|" + title.strip().lower()
    if title and status in ("playing", "paused"):
        lyrics_for({"vid": "mpris|" + (parts[6] or ""), "title": title, "artist": artist, "album": parts[8],
                    "dur": player_length}, ytm_fallback=False)
    extra = mornye.media_extra(title) if plat == "mornye" else {"caps": []}
    return {
        "seekable": bool(player_length),
        "status": status,
        "artist": artist,
        "title": title,
        "album": parts[8],
        "art": art,
        "position": position,
        "length": length,
        "source": icons.source_icon(parts[5], parts[6]),
        "platform": plat, "label": label, "key": key,
        "shuffle": parts[10] == "true" if parts[10] in ("true", "false") else None,
        "repeat": {"Playlist": "ALL", "Track": "ONE", "None": "NONE"}.get(parts[11], ""),
        **extra, "caps": caps + [c for c in extra["caps"] if c not in caps],
    }
