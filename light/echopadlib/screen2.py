"""EchoPad: l'Echo come secondo monitor vero del PC (13/12/2026, Linux con X11 e scheda NVIDIA).

Il driver NVIDIA crede che su un'uscita libera (es. HDMI-0) ci sia un monitor "EchoPad" di 960x480: lo dice un file
in /etc/X11/xorg.conf.d, con un EDID finto (edid() qui sotto). Per il desktop e' un monitor come gli altri: le
finestre ci si trascinano sopra, niente si chiude e si riapre. La pagina "Desktop" ne mostra l'immagine e ci mette
i tocchi. Dove quel file non c'e' resta il desktop separato di echodesk.py.

Cose imparate provando:
- il monitor finto deve avere la stessa frequenza del monitor vero: con 60 Hz accanto a 240 tutto il desktop scende
  a 60 (compositor e app si regolano sul piu' lento);
- accenderlo e spegnerlo fa diventare nero per un attimo anche il monitor vero: si fa solo quando serve;
- con due monitor accesi il G-Sync di solito non va: quando parte un gioco il secondo si spegne da solo, e a gioco
  chiuso si riaccende con le sue finestre al loro posto.

Preparazione: python3 -m echopadlib.screen2  (scrive i due file in una cartella e dice i comandi da dare con sudo).
"""
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

from . import deskvideo, config

try:
    from Xlib import X, Xatom, display as xdisplay, error as xerror
    from Xlib.ext import randr, xtest
    from Xlib.protocol import event as xevent
    HAVE_XLIB = True
except ImportError:
    HAVE_XLIB = False

OUT_W, OUT_H = 960, 480                       # la modalita' del monitor finto (lo schermo dell'Echo Show 5)
EDID_NAME = "echopad-edid.bin"
# quanto spazio c'e' sullo schermo: piu' e' grande, piu' testi e app sono piccoli (su X11 la grandezza dei testi e'
# la stessa su tutti i monitor: si cambia lo spazio, e il driver o la pagina lo adattano)
SPACES = {"small": (1280, 640), "medium": (960, 480), "large": (768, 384)}
CORNER = 60                                   # px lasciati liberi in basso a destra: il mouse non scappa dal pannello

_lock = threading.RLock()
_st = {"show": 0, "ver": 0, "back": {}, "resume": None, "known": None, "busy": False}


# ---------------------------------------------------------------------------
# Connessione al server X del PC (una, protetta: python-xlib non va usata da piu' thread insieme)
# ---------------------------------------------------------------------------
_x = {"d": None, "atoms": {}}
_xlock = threading.RLock()


def _disp():
    if _x["d"] is None:
        _x["d"] = xdisplay.Display(os.environ.get("ECHOPAD_PC_DISPLAY") or os.environ.get("DISPLAY") or ":0")
        _x["d"].set_error_handler(lambda *a: None)        # una finestra chiusa a meta': non e' un errore
        _x["atoms"] = {}
    return _x["d"]


def _xcall(fn, *args):
    with _xlock:
        for again in (True, False):
            try:
                return fn(_disp(), *args)
            except (xerror.ConnectionClosedError, xerror.DisplayError, OSError):
                _x["d"] = None
                if not again:
                    raise RuntimeError("Can't reach the PC's desktop")


def _atom(d, name):
    a = _x["atoms"].get(name)
    if a is None:
        a = _x["atoms"][name] = d.intern_atom(name)
    return a


# ---------------------------------------------------------------------------
# Il monitor finto
# ---------------------------------------------------------------------------
_conf = {"at": -100.0, "name": None}


def output():
    """Il nome dell'uscita finta, scritto nel file di xorg.conf.d con il nostro EDID; None se non c'e'."""
    if time.monotonic() - _conf["at"] > 30:
        name = None
        for f in sorted(glob.glob("/etc/X11/xorg.conf.d/*.conf")) + ["/etc/X11/xorg.conf"]:
            try:
                m = re.search(r'^\s*Option\s+"CustomEDID"\s+"([^":]+):[^"]*' + re.escape(EDID_NAME),
                              open(f, encoding="utf-8", errors="replace").read(), re.M)
            except OSError:
                continue
            if m:
                name = m.group(1)
        _conf.update(at=time.monotonic(), name=name)
    return _conf["name"]


def _outputs(d):
    """{nome: (acceso?, x, y, w, h, principale?)} delle uscite collegate, senza interrogare i monitor."""
    root = d.screen().root
    res = root.xrandr_get_screen_resources_current()
    prim = root.xrandr_get_output_primary().output
    out = {}
    for o in res.outputs:
        i = d.xrandr_get_output_info(o, res.config_timestamp)
        if i.connection != randr.Connected:
            continue
        name = i.name.decode() if isinstance(i.name, bytes) else i.name
        if i.crtc:
            c = d.xrandr_get_crtc_info(i.crtc, res.config_timestamp)
            out[name] = (True, c.x, c.y, c.width, c.height, o == prim)
        else:
            out[name] = (False, 0, 0, 0, 0, o == prim)
    return out


_ready = {"at": -100.0, "v": False}


def ready():
    """True se questo PC ha il monitor finto (visto dal driver in questa sessione)."""
    if config.WINDOWS or config.WAYLAND or sys.platform == "darwin" or config.DEMO or not HAVE_XLIB:
        return False
    if time.monotonic() - _ready["at"] > 30:
        v = False
        if output() and shutil.which("nvidia-settings") and shutil.which("ffmpeg"):
            try:
                v = output() in _xcall(_outputs)
            except Exception as e:
                print("second screen:", e, flush=True)
        _ready.update(at=time.monotonic(), v=v)
    return _ready["v"]


def rect():
    """(x, y, w, h) del secondo schermo se e' acceso, altrimenti None."""
    o = _xcall(_outputs).get(output())
    return o[1:5] if o and o[0] else None


# Mouse del PC sull'Echo (14/12/2026): i suoi punti sono molto piu' fitti di quelli del monitor, quindi a parita' di mano
# il mouse ci faceva 1,8 volte meno strada (2,4 col testo piccolo). Mentre e' li' l'estensione lo accelera. Accelerarlo
# fino agli stessi centimetri era troppo (provato): di base sta a meta' strada e si regola con - e +.
# Il numero vale per 960 punti di larghezza e cresce coi punti, cosi' cambiando il testo la velocita' resta quella.
MOUSE_MIN, MOUSE_MAX, MOUSE_STEP = 0.75, 2.4, 0.15


def mouse():
    v = config.CFG.get("desk_mouse")
    return min(MOUSE_MAX, max(MOUSE_MIN, v)) if isinstance(v, (int, float)) and not isinstance(v, bool) else 1.2


def _speed(width):
    return max(1.0, mouse() * width / 960)


def _tell():
    """Dice all'estensione di Cinnamon dov'e' lo schermo: cosi' il mouse ci scende da ogni punto del bordo in basso,
    non solo dove i due schermi si toccano, e le finestre trascinate li' non si agganciano al bordo."""
    f = os.path.expanduser("~/.cache/echopad/echodesk-screen")
    r = rect()
    text = " ".join(map(str, r)) + " %.2f" % _speed(r[2]) if r else ""
    try:
        old = open(f).read()
    except OSError:
        old = ""
    if text == old:
        return
    try:
        if text:
            with open(f, "w") as out:
                out.write(text)
        else:
            os.remove(f)
    except OSError:
        pass


def _main(outs):
    """Il monitor vero principale."""
    real = {k: v for k, v in outs.items() if k != output() and v[0]}
    return next((v for v in real.values() if v[5]), None) or max(real.values(), key=lambda v: v[3] * v[4])


def space():
    return config.CFG.get("desk_space") if config.CFG.get("desk_space") in SPACES else "medium"


def side():
    """Dove sta l'Echo rispetto al monitor: a destra o sotto (da li' ci passa il mouse)."""
    return "below" if config.CFG.get("desk_side") == "below" else "right"


def _metamode():
    """I pezzi della MetaMode attuale che riguardano i monitor veri."""
    r = subprocess.run(["nvidia-settings", "-q", "CurrentMetaMode", "-t"], capture_output=True, text=True, timeout=15)
    cur = r.stdout.strip().split("::", 1)[-1].strip()
    ids = subprocess.run(["nvidia-settings", "-q", "dpys", "-t"], capture_output=True, text=True, timeout=15).stdout
    m = re.search(r"dpy:(\d+)\]\s*\(" + re.escape(output()) + r"\)", ids)
    ours = {output()} | ({"DPY-" + m.group(1)} if m else set())
    parts = [p.strip() for p in re.split(r",\s*(?=[A-Za-z]+-[\w-]+:)", cur) if p.strip()]
    keep = [p for p in parts if p.split(":", 1)[0] not in ours and not re.search(r":\s*NULL\b", p)]
    if not keep:
        raise RuntimeError("Can't read the PC's screen settings")
    return keep


def _assign(parts):
    r = subprocess.run(["nvidia-settings", "--assign", "CurrentMetaMode=" + ", ".join(parts)], capture_output=True,
                       text=True, timeout=20)
    if "ERROR" in r.stderr or "ERROR" in r.stdout:
        raise RuntimeError("The graphics driver refused the second screen")


def _wait(on, want=None):
    for _ in range(40):
        r = rect()
        if bool(r) == on and (not want or r == want):
            return True
        time.sleep(0.1)
    return False


def turn_on():
    """Accende il secondo schermo a destra del monitor vero (o ne cambia lo spazio, se e' gia' acceso)."""
    if not ready():
        raise RuntimeError("The second screen isn't set up on this PC")
    with _lock:
        outs = _xcall(_outputs)
        w, h = SPACES[space()]
        o = outs[output()]
        _, mx, my, mw, mh, _ = _main(outs)
        real = [v for k, v in outs.items() if v[0] and k != output()]
        if side() == "below":                         # al centro: ai lati il mouse si ferma ancora sul pannello
            x, y = mx + max(0, (mw - w) // 2), max(v[2] + v[4] for v in real)
        else:
            x, y = max(v[1] + v[3] for v in real), my + max(0, mh - CORNER - h)
        if o[0] and o[1:5] == (x, y, w, h):
            return
        _st["busy"] = True
        try:
            rate = _fast_mode()
            _assign(_metamode() + [f"{output()}: {rate} +{x}+{y} {{ViewPortIn={w}x{h}, "
                                   f"ViewPortOut={OUT_W}x{OUT_H}+0+0}}"])
            if not _wait(True, (x, y, w, h)):
                raise RuntimeError("The second screen didn't turn on")
            time.sleep(0.6)                           # il tempo del gestore delle finestre di accorgersene
        finally:
            _st["busy"] = False
        _tell()
        _wallpaper()
        _st["ver"] += 1


def _fast_mode():
    """Il nome della modalita' piu' veloce del monitor finto per nvidia-settings (es. 960x480_240)."""
    def q(d):
        root = d.screen().root
        res = root.xrandr_get_screen_resources_current()
        names = {m.id: m for m in res.modes}
        best = 0
        for o in res.outputs:
            i = d.xrandr_get_output_info(o, res.config_timestamp)
            if (i.name.decode() if isinstance(i.name, bytes) else i.name) == output():
                for mid in i.modes:
                    m = names.get(mid)
                    if m and m.width == OUT_W and m.h_total and m.v_total:
                        best = max(best, m.dot_clock / m.h_total / m.v_total)
        return round(best)
    hz = _xcall(q)
    return f"{OUT_W}x{OUT_H}_{hz}" if hz else "nvidia-auto-select"


def turn_off(keep=False):
    """Spegne il secondo schermo; prima riporta le sue finestre sul monitor vero, dov'erano."""
    with _lock:
        if not rect():
            return
        wins = windows()
        _st["busy"] = True
        try:
            for w in reversed(wins):
                try:
                    _move_back(w["id"], activate=False)
                except Exception as e:
                    print("second screen:", e, flush=True)
            _assign(_metamode())
            _wait(False)
        finally:
            _st["busy"] = False
        _tell()
        if not keep:                                   # per un gioco no: lo si sistema al ritorno
            _st["resume"] = None
            _wallpaper()
        _st["known"] = None
        _st["ver"] += 1


def _hidamari():
    """Hidamari (sfondo video) apre un video per ogni monitor che si accende e non lo chiude quando si spegne: dopo
    due accensioni usava un core intero; e se il monitor si sposta la lascia dov'era. Se le sue finestre non
    corrispondono ai monitor accesi si fa ripartire il suo lettore con lo stesso video. Non si usa il suo "reload": dimentica il video predefinito."""
    def q(d):
        out = []
        for w in d.screen().root.query_tree().children:
            try:
                g = w.get_geometry()
                if (w.get_wm_class() or ("",))[0].lower() == "hidamari" and g.width > 100:
                    out.append((g.x, g.y, g.width, g.height))
            except (xerror.XError, AttributeError):
                pass
        return out
    try:
        outs = _xcall(_outputs)
        have = _xcall(q)
        if not have or sorted(have) == sorted(v[1:5] for v in outs.values() if v[0]):
            return
        cfg = None
        for p in ("~/.var/app/io.github.jeffshee.Hidamari/config/hidamari/config.json", "~/.config/hidamari/config.json"):
            try:
                cfg = json.load(open(os.path.expanduser(p)))
                break
            except (OSError, ValueError):
                pass
        main = next((k for k, v in outs.items() if v == _main(outs)), "")
        src = (cfg or {}).get("data_source") or {}
        video = src.get(main) or src.get("Default") if isinstance(src, dict) else None
        if not cfg or cfg.get("mode") != "MODE_VIDEO" or not video:
            return
        for pid in subprocess.run(["pgrep", "-x", "hidamari-player"], capture_output=True, text=True).stdout.split():
            os.kill(int(pid), signal.SIGCONT)          # se qualcuno lo teneva in pausa non si chiuderebbe
        subprocess.run(["gdbus", "call", "--session", "--dest", "io.github.jeffshee.Hidamari.server", "--object-path",
                        "/io/github/jeffshee/Hidamari/server", "--method", "io.github.jeffshee.hidamari.server.video",
                        video, main], capture_output=True, timeout=30)
    except Exception as e:
        print("second screen: Hidamari:", repr(e), flush=True)


def _wallpaper():
    threading.Timer(1.5, _hidamari).start()


# ---------------------------------------------------------------------------
# Finestre (EWMH: vale per ogni gestore delle finestre)
# ---------------------------------------------------------------------------
_NEVER = ("hidamari", "nemo-desktop", "cinnamon", "desktop_window", "conky", "plank", "xfdesktop")


def _get(d, w, name):
    try:
        p = w.get_full_property(_atom(d, name), X.AnyPropertyType)
        return list(p.value) if p is not None and not isinstance(p.value, bytes) else (p.value if p else None)
    except (xerror.XError, AttributeError):
        return None


def _win(d, wid):
    """Informazioni di una finestra, o None se non e' una finestra normale."""
    w = d.create_resource_object("window", int(wid))
    try:
        g = w.get_geometry()
        p = d.screen().root.translate_coords(w, 0, 0)
        cls = w.get_wm_class() or ("", "")
    except (xerror.XError, AttributeError):
        return None
    if g is None or p is None:
        return None
    types = _get(d, w, "_NET_WM_WINDOW_TYPE") or []
    if any(t in [_atom(d, "_NET_WM_WINDOW_TYPE_" + n) for n in ("DESKTOP", "DOCK", "SPLASH", "NOTIFICATION")]
           for t in types):
        return None
    state = _get(d, w, "_NET_WM_STATE") or []
    has = {n: _atom(d, "_NET_WM_STATE_" + n) in state for n in
           ("HIDDEN", "MAXIMIZED_VERT", "MAXIMIZED_HORZ", "FULLSCREEN", "SKIP_TASKBAR")}
    if (cls[0] or "").lower().startswith(_NEVER) or (cls[1] or "").lower().startswith(_NEVER):
        return None
    t = _get(d, w, "_NET_WM_NAME")
    title = t.decode("utf-8", "replace") if isinstance(t, bytes) else (w.get_wm_name() or "")
    fr = _get(d, w, "_NET_FRAME_EXTENTS") or [0, 0, 0, 0]          # bordo e barra del titolo del gestore
    return {"id": int(wid), "title": str(title)[:120], "cls": (cls[1] or cls[0] or ""), "inst": (cls[0] or ""),
            "x": p.x, "y": p.y, "w": g.width, "h": g.height, "frame": fr, "max": has["MAXIMIZED_VERT"] and
            has["MAXIMIZED_HORZ"], "full": has["FULLSCREEN"], "hidden": has["HIDDEN"], "skip": has["SKIP_TASKBAR"],
            "desk": (_get(d, w, "_NET_WM_DESKTOP") or [None])[0]}


def _all(d):
    root = d.screen().root
    ids = _get(d, root, "_NET_CLIENT_LIST_STACKING") or _get(d, root, "_NET_CLIENT_LIST") or []
    return [w for w in (_win(d, i) for i in reversed(ids)) if w]


def _inside(w, r):
    cx, cy = w["x"] + w["w"] / 2, w["y"] + w["h"] / 2
    return r and r[0] <= cx < r[0] + r[2] and r[1] <= cy < r[1] + r[3]


def windows():
    """Le finestre che stanno sul secondo schermo, la piu' in alto per prima."""
    r = rect()
    if not r:
        return []

    def q(d):
        root = d.screen().root
        act = (_get(d, root, "_NET_ACTIVE_WINDOW") or [0])[0]
        cur = (_get(d, root, "_NET_CURRENT_DESKTOP") or [0])[0]
        out = [w for w in _all(d) if _inside(w, r) and not w["skip"] and w["desk"] in (None, cur, 0xFFFFFFFF)]
        top = next((w["id"] for w in out if not w["hidden"]), None)
        return [{"id": w["id"], "title": w["title"], "app": w["cls"], "iconic": w["hidden"], "active": w["id"] == top,
                 "focus": w["id"] == act, "movable": True} for w in out]
    return _xcall(q)


def _root_msg(d, wid, typ, data):
    ev = xevent.ClientMessage(window=d.create_resource_object("window", int(wid)), client_type=_atom(d, typ),
                              data=(32, (list(data) + [0] * 5)[:5]))
    d.screen().root.send_event(ev, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
    d.flush()


def _state(wid, on, *names):
    a = [_xcall(_atom, "_NET_WM_STATE_" + n) for n in names] + [0]
    _xcall(_root_msg, wid, "_NET_WM_STATE", [1 if on else 0, a[0], a[1], 2])


def _place(wid, x, y, w=None, h=None):
    """Sposta (e ridimensiona) una finestra: x, y sono dell'angolo della cornice."""
    flags = 1 | 1 << 8 | 1 << 9 | 2 << 12
    if w and h:
        flags |= 1 << 10 | 1 << 11
    _xcall(_root_msg, wid, "_NET_MOVERESIZE_WINDOW", [flags, int(x), int(y), int(w or 0), int(h or 0)])


def _info(wid):
    w = _xcall(_win, int(wid))
    if not w:
        raise RuntimeError("This window has closed")
    return w


def _free(w):
    """Toglie tutto schermo e massimizzata: una finestra massimizzata non si lascia spostare."""
    if w["full"]:
        _state(w["id"], False, "FULLSCREEN")
    if w["max"]:
        _state(w["id"], False, "MAXIMIZED_VERT", "MAXIMIZED_HORZ")
    if w["full"] or w["max"]:
        time.sleep(0.25)


def _move_here(wid):
    r = rect()
    w = _info(wid)
    if not _inside(w, r):
        was = dict(w)
        _free(w)
        n = _info(wid)
        _st["back"][int(wid)] = {"x": n["x"] - n["frame"][0], "y": n["y"] - n["frame"][2], "w": n["w"], "h": n["h"],
                                 "max": was["max"], "full": was["full"]}
    _place(wid, r[0] + 10, r[1] + 10, min(w["w"], r[2] - 40), min(w["h"], r[3] - 60))
    time.sleep(0.15)
    _state(wid, True, "MAXIMIZED_VERT", "MAXIMIZED_HORZ")
    _xcall(_root_msg, wid, "_NET_ACTIVE_WINDOW", [2, 0, 0])


def _move_back(wid, activate=True):
    w = _info(wid)
    _, mx, my, mw, mh, _ = _main(_xcall(_outputs))
    b = _st["back"].pop(int(wid), None)
    _free(w)
    if not b:                                      # trascinata col mouse: non si sa dov'era, la si centra
        bw, bh = min(1200, mw - 200), min(800, mh - 200)
        b = {"x": mx + (mw - bw) // 2, "y": my + (mh - bh) // 2, "w": bw, "h": bh, "max": False, "full": False}
    b["x"] = max(mx - b["w"] // 2, min(mx + mw - 120, b["x"]))      # se intanto il monitor e' cambiato, resti visibile
    b["y"] = max(my, min(my + mh - 120, b["y"]))
    _place(wid, b["x"], b["y"], b["w"], b["h"])
    time.sleep(0.15)
    if b["max"]:
        _state(wid, True, "MAXIMIZED_VERT", "MAXIMIZED_HORZ")
    if activate:
        _xcall(_root_msg, wid, "_NET_ACTIVE_WINDOW", [2, 0, 0])


def to_echo(xid):
    """Il pulsante accanto a "minimizza": manda la finestra sull'Echo, o la riporta sul PC se e' gia' li'."""
    r = rect()
    if r and _inside(_info(xid), r):
        return to_pc(xid)
    _info(xid)
    turn_on()
    with _lock:
        _move_here(xid)
        _st["show"] += 1
        _st["ver"] += 1
    return "Moved to Echo"


def to_pc(wid):
    with _lock:
        _move_back(wid)
        _st["ver"] += 1
    return "Moved to the PC"


def window_command(what, wid):
    _info(wid)
    if what == "activate":
        _xcall(_root_msg, wid, "_NET_ACTIVE_WINDOW", [2, 0, 0])
    elif what == "close":
        _xcall(_root_msg, wid, "_NET_CLOSE_WINDOW", [0, 2])
    elif what == "minimize":
        _xcall(_root_msg, wid, "WM_CHANGE_STATE", [3])
    else:
        raise KeyError(what)


def launch(app_id):
    """Apre un'app sull'Echo; se e' gia' aperta sul PC ne sposta la finestra."""
    from . import app_buttons, echodesk, windowing
    if app_id not in app_buttons.APP_CATALOG:
        raise KeyError(app_id)
    label, _, cmd, rule = app_buttons.APP_CATALOG[app_id]
    c = windowing.pick_command(cmd)
    if not c:
        raise RuntimeError(f"{label} is not installed")
    turn_on()
    names = echodesk.app_names(c, rule)

    def mine():
        return [w for w in _xcall(_all) if not w["skip"] and
                any(n in w["cls"].lower() or n in w["inst"].lower() for n in names)]
    have = mine()
    if have:
        with _lock:
            _move_here(have[0]["id"])
        return f"{label} moved to Echo"
    before = {w["id"] for w in _xcall(_all)}
    subprocess.Popen(c, cwd=os.path.expanduser("~"), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)

    def follow():
        end = time.monotonic() + 30
        while time.monotonic() < end:
            time.sleep(0.4)
            try:
                new = [w for w in mine() if w["id"] not in before]
                if new:
                    time.sleep(0.5)                   # molte app si mettono al loro posto appena aperte
                    with _lock:
                        _move_here(new[0]["id"])
                    return
            except RuntimeError:
                pass
    threading.Thread(target=follow, daemon=True).start()
    return f"Opening {label}..."


# ---------------------------------------------------------------------------
# Tocchi e tastiera: il mouse e' uno solo, quindi dopo ogni tocco torna dov'era
# ---------------------------------------------------------------------------
_ptr = {"home": None, "last": None, "down": False, "timer": None}


def _ptr_back():
    with _xlock:
        home, last = _ptr["home"], _ptr["last"]
        if home is None or _ptr["down"]:
            return
        _ptr.update(home=None, timer=None)

        def q(d):
            p = d.screen().root.query_pointer()
            if last and abs(p.root_x - last[0]) + abs(p.root_y - last[1]) > 3:
                return                                 # l'ha mosso qualcuno col mouse vero: si lascia li'
            xtest.fake_input(d, X.MotionNotify, x=home[0], y=home[1])
            d.sync()
        try:
            _xcall(q)
        except RuntimeError:
            pass


def pointer(kind, x=0, y=0, button=1, dx=0, dy=0):
    r = rect()
    if not r:
        raise RuntimeError("The second screen is off")
    px, py = r[0] + max(0, min(r[2] - 1, int(x))), r[1] + max(0, min(r[3] - 1, int(y)))

    def q(d):
        if _ptr["timer"]:
            _ptr["timer"].cancel()
        if _ptr["home"] is None:
            p = d.screen().root.query_pointer()
            if not (r[0] <= p.root_x < r[0] + r[2] and r[1] <= p.root_y < r[1] + r[3]):
                _ptr["home"] = (p.root_x, p.root_y)
        xtest.fake_input(d, X.MotionNotify, x=px, y=py)
        _ptr["last"] = (px, py)
        wait = 0.18
        if kind in ("click", "rclick"):
            b = 3 if kind == "rclick" else int(button)
            xtest.fake_input(d, X.ButtonPress, b)
            xtest.fake_input(d, X.ButtonRelease, b)
        elif kind == "down":
            xtest.fake_input(d, X.ButtonPress, int(button))
            _ptr["down"] = True
        elif kind == "up":
            if _ptr["down"]:
                xtest.fake_input(d, X.ButtonRelease, int(button))
            _ptr["down"] = False
        elif kind == "scroll":
            wait = 0.5
            for n, (neg, pos) in ((int(dy), (4, 5)), (int(dx), (6, 7))):
                for _ in range(min(abs(n), 20)):
                    xtest.fake_input(d, X.ButtonPress, pos if n > 0 else neg)
                    xtest.fake_input(d, X.ButtonRelease, pos if n > 0 else neg)
        elif kind != "move":
            raise KeyError(kind)
        d.sync()
        # un trascinamento rimasto a meta' (Wi-Fi caduto) non deve tenere premuto il tasto del mouse del PC
        _ptr["timer"] = threading.Timer(5.0 if _ptr["down"] else wait, _ptr_release if _ptr["down"] else _ptr_back)
        _ptr["timer"].daemon = True
        _ptr["timer"].start()
    _xcall(q)


def _ptr_release():
    with _xlock:
        if _ptr["down"]:
            _ptr["down"] = False
            _xcall(lambda d: (xtest.fake_input(d, X.ButtonRelease, 1), d.sync()))
    _ptr_back()


def type_text(text=None, key=None):
    """Quello che si scrive dall'Echo va solo a una finestra dell'Echo, mai a quella attiva sul PC."""
    from . import echodesk
    wins = [w for w in windows() if not w["iconic"]]
    if not wins:
        raise RuntimeError("No app on Echo to type into")
    if not any(w["focus"] for w in wins):
        window_command("activate", wins[0]["id"])
        for _ in range(15):
            time.sleep(0.05)
            if any(w["focus"] for w in windows()):
                break
        else:
            raise RuntimeError("Tap the app first")
    echodesk.send_keys(text, key, None)


# ---------------------------------------------------------------------------
# Immagine, stato, giochi
# ---------------------------------------------------------------------------
def grab():
    """(chiave, argomenti di ffmpeg) per riprendere il secondo schermo; None se e' spento."""
    r = rect()
    if not r or _st["busy"]:
        return None
    disp = (os.environ.get("ECHOPAD_PC_DISPLAY") or os.environ.get("DISPLAY") or ":0")
    args = ["-draw_mouse", "1", "-framerate", "25", "-video_size", f"{r[2]}x{r[3]}", "-i", f"{disp}+{r[0]},{r[1]}"]
    if r[2] > OUT_W:
        args += ["-vf", f"scale={OUT_W}:{OUT_H}:flags=area"]
    return str(r), args


def current():
    return "second screen" if rect() else None


def ensure():
    turn_on()


def set_scale(name):
    if name not in SPACES:
        raise ValueError(name)
    config.CFG["desk_space"] = name
    _rearrange()
    return False


def set_side(name):
    if name not in ("right", "below"):
        raise ValueError(name)
    config.CFG["desk_side"] = name
    _rearrange()


def _rearrange():
    """Salva le impostazioni e, se lo schermo e' acceso, lo rifa' com'e' adesso con le sue finestre."""
    config.save_config(config.CFG)
    if rect():
        ids = [w["id"] for w in windows()]
        turn_on()
        time.sleep(0.4)
        for i in reversed(ids):
            try:
                _refit(i)
            except RuntimeError:
                pass


def _refit(wid):
    w = _info(wid)
    _free(w)
    r = rect()
    _place(wid, r[0] + 10, r[1] + 10, r[2] - 40, r[3] - 60)
    time.sleep(0.1)
    _state(wid, True, "MAXIMIZED_VERT", "MAXIMIZED_HORZ")


def set_mouse(step):
    """step: di quanti scatti (-/+) cambiare la velocita' del mouse sull'Echo."""
    r = rect()
    k = (r[2] if r else SPACES[space()][0]) / 960
    v = max(mouse(), 1.0 / k) + max(-5, min(5, int(step))) * MOUSE_STEP
    config.CFG["desk_mouse"] = round(min(MOUSE_MAX, max(MOUSE_MIN, 1.0 / k, v)), 4)
    config.save_config(config.CFG)
    _tell()


def set_games(on):
    config.CFG["desk_games_off"] = bool(on)
    config.save_config(config.CFG)


def state():
    from . import app_buttons, echodesk, icons, windowing
    r = rect()
    apps = [{"id": k, "label": v[0], "icon": v[1],
             "img": icons.icon_url("app:" + k) if k in icons.APP_ICONS else None}
            for k, v in app_buttons.APP_CATALOG.items() if k not in ("ytmusic", "steam") and windowing.app_installed(k)]
    return {"available": True, "why": None, "real": True, "video": deskvideo.encoder() is not None, "running": bool(r), "backend": "second screen",
            "size": list(r[2:]) if r else list(SPACES[space()]), "scale": space(), "side": side(),
            "mouse": round(_speed(r[2] if r else SPACES[space()][0]), 2) if echodesk._has_cinnamon() and shutil.which("xinput") else None, 
            "windows": [dict(w, img=echodesk.window_icon(w["app"])) for w in windows()] if r else [],
            "ver": _st["ver"], "show": _st["show"], "apps": apps, "button": os.path.exists(echodesk.BUTTON_FLAG),
            "cinnamon": echodesk._has_cinnamon(), "games_off": config.CFG.get("desk_games_off", True),
            "game": bool(_st["resume"])}


def brief():
    return {"ver": _st["ver"], "show": _st["show"]}


def watch():
    """Una finestra trascinata sull'Echo apre la sua scheda; quando parte un gioco lo schermo si spegne, e dopo
    torna con le sue finestre."""
    from . import games
    calm = 0
    while True:
        time.sleep(1.5)
        try:
            if not ready() or _st["busy"]:
                continue
            on = rect()
            _tell()
            if on:
                ids = {w["id"] for w in windows()}
                if _st["known"] is not None and ids - _st["known"]:
                    _st["show"] += 1
                if ids != _st["known"]:
                    _st["ver"] += 1
                _st["known"] = ids
            else:
                _st["known"] = None
            if not (on or _st["resume"]):
                continue
            game = games._running_game()
            if on and game and config.CFG.get("desk_games_off", True) and not _st["resume"]:
                _st["resume"] = [w["id"] for w in windows()]
                print("second screen: off, a game started", flush=True)
                turn_off(keep=True)
                calm = 0
            elif _st["resume"] is not None and not on:
                calm = 0 if game else calm + 1
                if calm >= 4:                          # il gioco e' chiuso da qualche secondo
                    back, _st["resume"] = _st["resume"], None
                    turn_on()
                    for wid in reversed(back):
                        try:
                            with _lock:
                                _move_here(wid)
                        except RuntimeError:
                            pass
                    print("second screen: back on", flush=True)
            elif on and not game:
                _st["resume"] = None
        except Exception as e:
            print("second screen:", repr(e), flush=True)
            time.sleep(5)


def startup():
    threading.Thread(target=watch, daemon=True, name="screen2").start()


# ---------------------------------------------------------------------------
# EDID e preparazione (python3 -m echopadlib.screen2)
# ---------------------------------------------------------------------------
def _dtd(hz):
    ha, hf, hs, hb, va, vf, vs, vb = OUT_W, 24, 32, 40, OUT_H, 3, 10, 7
    ht, vt = ha + hf + hs + hb, va + vf + vs + vb
    clk = round(ht * vt * hz / 10000)
    hbl, vbl, wm, hm = ht - ha, vt - va, 254, 127          # 254 mm = 96 punti per pollice, come un monitor normale
    return bytes([clk & 255, clk >> 8, ha & 255, hbl & 255, (ha >> 8) << 4 | hbl >> 8, va & 255, vbl & 255,
                  (va >> 8) << 4 | vbl >> 8, hf & 255, hs & 255, (vf & 15) << 4 | vs & 15,
                  (hf >> 8) << 6 | (hs >> 8) << 4 | (vf >> 4) << 2 | vs >> 4, wm & 255, hm & 255,
                  (wm >> 8) << 4 | hm >> 8, 0, 0, 0x1A]), clk * 10 / ht


def edid(hz=240):
    """La carta d'identita' del monitor finto: "EchoPad", 960x480 alla frequenza del monitor vero (e a 60 Hz)."""
    m = [ord(c) - 64 for c in "ECP"]
    mfr = m[0] << 10 | m[1] << 5 | m[2]
    fast, khz = _dtd(hz)
    b = bytes([0, 255, 255, 255, 255, 255, 255, 0, mfr >> 8, mfr & 255, 1, 0, 1, 0, 0, 0, 1, 36, 1, 3,
               0x80, 25, 13, 120, 0x0A, 0xEE, 0x91, 0xA3, 0x54, 0x4C, 0x99, 0x26, 0x0F, 0x50, 0x54, 0, 0, 0])
    b += bytes([1, 1] * 8) + fast + _dtd(60)[0]
    b += bytes([0, 0, 0, 0xFD, 0, 50, hz + 2, 24, int(khz) + 5, 17, 0, 10] + [32] * 6)
    b += bytes([0, 0, 0, 0xFC, 0]) + b"EchoPad\n".ljust(13) + b"\0"
    return b + bytes([-sum(b) % 256])


CONF = """# EchoPad: a pretend monitor on a free output of the NVIDIA card, shown on the Echo.
# At login only the real monitor is on. To undo: delete this file and log in again.
Section "OutputClass"
    Identifier "echopad-monitor"
    MatchDriver "nvidia-drm"
    Option "ConnectedMonitor" "{main}, {free}"
    Option "CustomEDID" "{free}:/etc/X11/{edid}"
    Option "MetaModes" "{main}: nvidia-auto-select +0+0"
EndSection
"""


def prepare(folder):
    """Sceglie l'uscita libera e scrive i due file; restituisce (monitor vero, uscita libera, Hz)."""
    if output():
        raise SystemExit(f"Already set up, on {output()}. To undo: sudo rm /etc/X11/xorg.conf.d/20-echopad-monitor.conf "
                         "and log in again.")
    out = subprocess.run(["xrandr"], capture_output=True, text=True).stdout
    on = re.findall(r"^(\S+) connected( primary)? \d+x\d+\+", out, re.M)
    if not shutil.which("nvidia-settings") or "NVIDIA" not in subprocess.run(
            ["xrandr", "--listproviders"], capture_output=True, text=True).stdout:
        raise SystemExit("This needs an NVIDIA card with NVIDIA's own driver, on X11.")
    if len(on) != 1:
        raise SystemExit("For now this works with one monitor connected.")
    main = on[0][0]
    free = [o for o in re.findall(r"^(\S+) disconnected", out, re.M) if re.fullmatch(r"(HDMI|DP)-\d+", o)]
    free.sort(key=lambda o: not o.startswith("HDMI"))
    if not free:
        raise SystemExit("No free output on the graphics card.")
    rate = re.search(r"([\d.]+)\*", out)
    hz = max(60, min(240, round(float(rate.group(1)) if rate else 60)))
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, EDID_NAME), "wb") as f:
        f.write(edid(hz))
    with open(os.path.join(folder, "20-echopad-monitor.conf"), "w") as f:
        f.write(CONF.format(main=main, free=free[0], edid=EDID_NAME))
    return main, free[0], hz


if __name__ == "__main__":
    where = os.path.expanduser("~/.cache/echopad/second-screen")
    main_, free_, hz_ = prepare(where)
    print(f"Your monitor: {main_} at {hz_} Hz. The pretend one goes on {free_} (nothing to plug in).\n\n"
          f"Run these two commands, then log out and back in:\n\n"
          f"  sudo install -m 644 -D {where}/{EDID_NAME} /etc/X11/{EDID_NAME}\n"
          f"  sudo install -m 644 -D {where}/20-echopad-monitor.conf /etc/X11/xorg.conf.d/20-echopad-monitor.conf\n\n"
          f"If the screen stays black after the login: Ctrl+Alt+F3, log in, then\n\n"
          f"  sudo rm /etc/X11/xorg.conf.d/20-echopad-monitor.conf && sudo systemctl restart display-manager")
