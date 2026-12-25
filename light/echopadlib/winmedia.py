"""EchoPad su Windows (02/12/2026): lettori musicali e notifiche delle app.

Su Linux li danno MPRIS (playerctl) e il D-Bus. Su Windows ci sono due servizi del sistema, letti coi pacchetti
"winrt-*" (pywinrt, li installa windows/install.ps1):
- lettori: GlobalSystemMediaTransportControls, la stessa fonte del riquadro del volume di Windows. Ogni app che
  suona (Spotify, Edge, Chrome, Firefox, Lettore multimediale, VLC...) ha una "sessione" con titolo, artista,
  album, copertina, posizione, play/pausa, casuale e ripetizione;
- notifiche: UserNotificationListener, le notifiche che finiscono nel centro notifiche. Windows chiede il
  permesso la prima volta (Impostazioni -> Privacy -> Notifiche).

Tutto gira in un solo thread con un ciclo asyncio (le chiamate di WinRT sono asincrone); gli altri thread di
EchoPad ci mandano i comandi con run(). Senza i pacchetti AVAILABLE e' False e EchoPad usa i tasti multimediali.
"""
import asyncio
import datetime
import hashlib
import threading
import time

try:
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as _Manager
    from winrt.windows.storage.streams import Buffer, InputStreamOptions
    from winrt.windows.ui.notifications import KnownNotificationBindings, NotificationKinds
    from winrt.windows.ui.notifications.management import UserNotificationListener
    AVAILABLE = True
except ImportError:
    AVAILABLE = False

_loop = None
_ready = threading.Event()
_mgr = None
_sessions = {}            # app (AUMID) -> sessione
_art = {}                 # hash -> (byte, tipo)
_art_of = {}              # app -> (chiave del brano, hash)
notif_access = None       # None = non ancora chiesto, True/False = permesso di Windows


def _start():
    global _loop
    if _loop or not AVAILABLE:
        return
    _loop = asyncio.new_event_loop()
    threading.Thread(target=_loop.run_forever, daemon=True, name="winrt").start()
    _ready.set()


def run(coro, timeout=6):
    """Esegue una coroutine nel thread di WinRT e ne aspetta il risultato (dagli altri thread)."""
    _start()
    return asyncio.run_coroutine_threadsafe(coro, _loop).result(timeout)


# ---------------------------------------------------------------------------
# Lettori
# ---------------------------------------------------------------------------
# AUMID (il nome con cui Windows conosce l'app) -> nome del lettore come su Linux (per piattaforma e icone)
_NAMES = (("spotify", "spotify"), ("msedge", "edge"), ("microsoftedge", "edge"), ("chrome", "chrome"),
          ("firefox", "firefox"), ("308046b0af4a39cb", "firefox"), ("brave", "brave"), ("opera", "opera"),
          ("vivaldi", "vivaldi"), ("zunemusic", "mediaplayer"), ("vlc", "vlc"), ("applemusic", "applemusic"),
          ("itunes", "itunes"), ("foobar2000", "foobar2000"), ("musicbee", "musicbee"), ("aimp", "aimp"),
          ("tidal", "tidal"), ("deezer", "deezer"), ("amazonmusic", "amazonmusic"))
_STATUS = {3: "Stopped", 4: "Playing", 5: "Paused", 2: "Paused", 1: "Stopped", 0: "Stopped"}
_REPEAT = {0: "None", 1: "Track", 2: "Playlist"}


def player_name(aumid):
    a = (aumid or "").lower()
    for part, name in _NAMES:
        if part in a:
            return name
    base = a.replace("\\", "/").split("/")[-1].split("!")[0]
    return base[:-4] if base.endswith(".exe") else base.split("_")[0] or "player"


def _us(td):
    return str(int(td.total_seconds() * 1_000_000)) if td is not None else ""


async def _read_art(aumid, key, thumb):
    """Copertina del brano (una volta per brano): resta in memoria e la pagina la chiede a /media-art."""
    if _art_of.get(aumid, (None,))[0] == key:
        return _art_of[aumid][1]
    h = ""
    if thumb:
        try:
            stream = await thumb.open_read_async()
            size = min(int(stream.size), 4_000_000)
            buf = Buffer(size)
            got = await stream.read_async(buf, size, InputStreamOptions.READ_AHEAD)
            data = bytes(memoryview(got)[:got.length])
            if data:
                h = hashlib.sha1(data).hexdigest()[:16]
                mime = "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
                _art[h] = (data, mime)
                while len(_art) > 12:
                    _art.pop(next(iter(_art)))
        except Exception:
            h = ""
    _art_of[aumid] = (key, h)
    return h


async def _session_parts(s):
    """Lo stato di una sessione nel formato delle righe di playerctl (12 campi, vedi media.MEDIA_FMT)."""
    aumid = s.source_app_user_model_id
    p = await s.try_get_media_properties_async()
    pb, tl = s.get_playback_info(), s.get_timeline_properties()
    status = _STATUS.get(int(pb.playback_status), "Stopped")
    pos, end = tl.position, tl.end_time
    if pos is not None and status == "Playing" and tl.last_updated_time:
        # la posizione e' quella dell'ultimo aggiornamento dell'app: si aggiunge il tempo passato da allora
        try:
            pos += datetime.datetime.now(datetime.timezone.utc) - tl.last_updated_time
        except TypeError:
            pass
    if end is not None and end.total_seconds() <= 0:
        end = pos = None                                          # l'app non dice la durata
    if pos is not None and end is not None:
        pos = min(max(pos, datetime.timedelta(0)), end)
    key = f"{p.title}|{p.artist}|{p.album_title}"
    art = await _read_art(aumid, key, p.thumbnail)
    shuffle = pb.is_shuffle_active
    repeat = pb.auto_repeat_mode
    return [status, p.artist or "", p.title or "", _us(pos), _us(end), player_name(aumid), "", aumid,
            p.album_title or "", art, "" if shuffle is None else ("true" if shuffle else "false"),
            "" if repeat is None else _REPEAT.get(int(repeat), "")]


async def _watch_players(update):
    global _mgr
    _mgr = await _Manager.request_async()
    shown = {}
    while True:
        try:
            now = {}
            for s in _mgr.get_sessions():
                try:
                    parts = await _session_parts(s)
                except Exception:
                    continue
                now[parts[7]] = s
                if shown.get(parts[7]) != parts:
                    update(parts)
                    shown[parts[7]] = parts
            _sessions.clear()
            _sessions.update(now)
            for gone in [k for k in shown if k not in now]:
                shown.pop(gone)
                _art_of.pop(gone, None)
                update(None, gone=gone)
        except Exception:
            pass
        await asyncio.sleep(1)


def watch_players(update):
    """Segue i lettori ogni secondo; update(parts) come media._media_update."""
    _start()
    asyncio.run_coroutine_threadsafe(_watch_players(update), _loop)


def art(h):
    return _art.get(h)


async def _control(aumid, what, value=None):
    s = _sessions.get(aumid)
    if s is None:
        raise RuntimeError("This player has closed")
    pb = s.get_playback_info()
    if what == "play-pause":
        ok = await s.try_toggle_play_pause_async()
    elif what == "play":
        ok = await s.try_play_async()
    elif what == "pause":
        ok = await s.try_pause_async()
    elif what == "next":
        ok = await s.try_skip_next_async()
    elif what == "previous":
        ok = await s.try_skip_previous_async()
    elif what == "stop":
        ok = await s.try_stop_async()
    elif what == "seek":
        ok = await s.try_change_playback_position_async(int(max(0.0, value) * 10_000_000))
    elif what == "shuffle":
        cur = pb.is_shuffle_active
        ok = cur is not None and await s.try_change_shuffle_active_async(not cur)
    elif what == "repeat":
        cur = pb.auto_repeat_mode
        nxt = {0: 2, 2: 1, 1: 0}.get(int(cur) if cur is not None else -1)   # niente -> lista -> brano -> niente
        ok = nxt is not None and await s.try_change_auto_repeat_mode_async(nxt)
    else:
        raise RuntimeError("Unknown command")
    return bool(ok)


def control(aumid, what, value=None):
    """Comanda un lettore. False se l'app non accetta il comando."""
    return run(_control(aumid, what, value))


# ---------------------------------------------------------------------------
# Notifiche
# ---------------------------------------------------------------------------
def _texts(n):
    try:
        b = n.notification.visual.get_binding(KnownNotificationBindings.toast_generic)
        return [t.text.strip() for t in b.get_text_elements() if t.text and t.text.strip()] if b else []
    except Exception:
        return []


async def _watch_notifications(add):
    global notif_access
    listener = UserNotificationListener.current
    known = None
    while True:
        try:
            if int(listener.get_access_status()) != 1:                  # 1 = Allowed
                notif_access = int(await listener.request_access_async()) == 1
                if not notif_access:
                    await asyncio.sleep(60)
                    continue
            notif_access = True
            items = {n.id: n for n in await listener.get_notifications_async(NotificationKinds.TOAST)}
            if known is not None:                       # al primo giro solo quelle gia' presenti, da non contare
                for nid in sorted(set(items) - known):
                    n = items[nid]
                    texts = _texts(n)
                    try:
                        name, aumid = n.app_info.display_info.display_name, n.app_info.app_user_model_id
                    except Exception:
                        name, aumid = "", ""
                    # gli avvisi di EchoPad Control (PowerShell) non finiscono tra le notifiche
                    if "powershell" in aumid.lower() and texts and texts[0].startswith("Echo"):
                        continue
                    if texts:
                        add(name, texts[0], "\n".join(texts[1:]), "", aumid)
            known = set(items)
        except Exception:
            pass
        await asyncio.sleep(2)


def watch_notifications(add):
    _start()
    asyncio.run_coroutine_threadsafe(_watch_notifications(add), _loop)
