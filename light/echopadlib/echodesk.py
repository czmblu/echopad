"""EchoPad: il desktop dell'Echo (06/12/2026, solo Linux con X11).

Un secondo desktop, separato da quello del PC, che si vede e si usa col touch dalla scheda "Desktop" del
pannello (sull'Echo Show, ma anche dal telefono o dal PC). Non e' una copia dello schermo del PC.

Come e' fatto:
- uno schermo X a parte (DISPLAY :20 o il primo libero), 960x432: Xvfb se c'e' (sudo apt install xvfb),
  altrimenti Xephyr dentro una finestra invisibile del PC (Xephyr disegna lo stesso, e sul desktop non si vede).
  Lo tiene in vita un processo a parte (host_main), cosi' riavviare EchoPad non chiude le app dell'Echo;
- un gestore delle finestre minimo (DeskWM, python-xlib) "come un telefono": ogni app a tutto schermo, una alla
  volta, i dialoghi al centro. La barra con nome dell'app e pulsanti la disegna la pagina, sopra l'immagine;
- l'immagine: ffmpeg (x11grab) fa JPEG ~12 volte al secondo solo mentre qualcuno guarda; la pagina li riceve come
  MJPEG (/api/echodesk/stream). Un'immagine uguale alla precedente non si rimanda;
- i tocchi diventano mouse e tastiera finti (XTest) solo su quello schermo: il mouse del PC non si muove;
- spostare un'app tra PC ed Echo: un programma X resta legato allo schermo dove e' partito, quindi "spostare" vuol
  dire chiuderlo da una parte e riaprirlo dall'altra. Firefox riapre le schede (ripristino della sessione), le app
  di chat (Discord, Telegram...) ritrovano tutto; un'app con cose non salvate chiede prima di chiudersi, e allora
  lo spostamento si ferma. Il pulsante sul PC lo mette l'estensione di Cinnamon in cinnamon/echo-desk@echopad.

Dal 13/12/2026, dove c'e' il monitor finto della scheda NVIDIA, al posto di questo si usa screen2.py (un secondo
monitor vero: le app ci si spostano senza chiudersi). impl() dice quale dei due vale su questo PC.
"""
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time

from . import config

try:
    from Xlib import X, Xatom, display as xdisplay, error as xerror
    from Xlib.ext import xtest
    from Xlib.protocol import event as xevent
    HAVE_XLIB = True
except ImportError:                       # python3-xlib (di solito c'e' gia'; sudo apt install python3-xlib)
    HAVE_XLIB = False

W, H = 960, 480                          # Echo Show 5: tutto lo schermo (la barra della pagina compare sopra)
# grandezza delle app (Xft.dpi): a 96 dpi su 5,5" sarebbero minuscole. "medium" = 1,25x, come la densita' di
# Android sull'Echo Show (195 dpi); prima (06/12/2026) era 1,5x: Firefox con le sue barre prendeva meta' schermo
SCALES = {"small": 96, "medium": 120, "large": 144}


def dpi():
    if os.environ.get("ECHOPAD_DESK_DPI"):
        return int(os.environ["ECHOPAD_DESK_DPI"])
    return SCALES.get(config.CFG.get("desk_scale"), SCALES["medium"])


def scale_name():
    return config.CFG.get("desk_scale") if config.CFG.get("desk_scale") in SCALES else "medium"
CACHE = os.path.expanduser("~/.cache/echopad")
STATE_FILE = os.path.join(CACHE, "echodesk.json")
LOG_FILE = os.path.join(CACHE, "echodesk.log")
BUTTON_FLAG = os.path.join(CACHE, "echodesk-button")   # se c'e', l'estensione di Cinnamon mostra il pulsante
EXT_UUID = "echo-desk@echopad"
EXT_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cinnamon", EXT_UUID)
EXT_DST = os.path.expanduser("~/.local/share/cinnamon/extensions/" + EXT_UUID)
PC_DISPLAY = os.environ.get("ECHOPAD_PC_DISPLAY") or os.environ.get("DISPLAY") or ":0"

_lock = threading.RLock()
_st = {"display": None, "wm": None, "ver": 0, "show": 0, "jobs": {}, "job_n": 0}


def impl():
    """Il modulo che fa il desktop dell'Echo su questo PC: screen2 (secondo monitor vero) o questo."""
    from . import screen2
    return screen2 if screen2.ready() else sys.modules[__name__]


def why_not():
    """None se il desktop dell'Echo si puo' usare, altrimenti il motivo (in inglese, per la pagina)."""
    if config.WINDOWS or sys.platform == "darwin":
        return "The Echo desktop works on Linux only for now"
    if config.WAYLAND:
        return "The Echo desktop needs an X11 session (not Wayland) for now"
    if not HAVE_XLIB:
        return "Missing python3-xlib: sudo apt install python3-xlib"
    if not shutil.which("ffmpeg"):
        return "Missing ffmpeg: sudo apt install ffmpeg"
    if not (shutil.which("Xvfb") or shutil.which("Xephyr")):
        return "Missing the virtual screen: sudo apt install xvfb"
    return None


def backend():
    return "Xvfb" if shutil.which("Xvfb") else "Xephyr" if shutil.which("Xephyr") else None


# ---------------------------------------------------------------------------
# Lo schermo X dell'Echo
# ---------------------------------------------------------------------------
def _alive(disp):
    if not disp or not HAVE_XLIB:
        return False
    try:
        d = xdisplay.Display(disp)
        ok = d.screen().width_in_pixels == W
        d.close()
        return ok
    except Exception:
        return False


def _free_display():
    for n in range(20, 80):
        if not os.path.exists(f"/tmp/.X11-unix/X{n}") and not os.path.exists(f"/tmp/.X{n}-lock"):
            return f":{n}"
    raise RuntimeError("No free X display number")


def host_main(disp):
    """Processo a parte che tiene acceso lo schermo dell'Echo (sopravvive ai riavvii di EchoPad)."""
    common = ["-nolisten", "tcp", "-noreset", "-dpi", str(dpi())]
    if shutil.which("Xvfb"):
        os.execvp("Xvfb", ["Xvfb", disp, "-screen", "0", f"{W}x{H}x24"] + common)
    # Xephyr: disegna dentro una finestra del PC; la si crea fuori dallo schermo e mai mostrata, cosi' non si vede
    d = xdisplay.Display(PC_DISPLAY)
    root = d.screen().root
    parent = root.create_window(-4 * W, -4 * H, W, H, 0, d.screen().root_depth, X.InputOutput,
                                override_redirect=True)
    d.flush()
    p = subprocess.Popen(["Xephyr", disp, "-parent", hex(parent.id), "-screen", f"{W}x{H}", "-br"] + common)
    signal.signal(signal.SIGTERM, lambda *a: (p.terminate(), sys.exit(0)))
    sys.exit(p.wait())


def _save_state():
    os.makedirs(CACHE, exist_ok=True)
    with open(STATE_FILE, "w") as f:
        json.dump({"display": _st["display"]}, f)


def current():
    """Lo schermo dell'Echo se e' acceso (anche se l'ha acceso un EchoPad di prima), altrimenti None."""
    with _lock:
        if _st["display"] and _alive(_st["display"]) and not _outdated(_st["display"]):
            return _st["display"]
        try:
            disp = json.load(open(STATE_FILE)).get("display")
        except (OSError, ValueError):
            disp = None
        if disp and _alive(disp) and not _outdated(disp):
            _st["display"] = disp
            _start_wm(disp)
            return disp
        _st["display"] = None
        return None


def _geometry(disp):
    d = xdisplay.Display(disp)
    try:
        g = d.screen()
        return g.width_in_pixels, g.height_in_pixels
    finally:
        d.close()


def _outdated(disp):
    """Uno schermo acceso con una dimensione diversa da W x H (un EchoPad di prima) si spegne e si rifa', ma solo
    se non ci sono app aperte: altrimenti resta com'e' finche' non si svuota (controllato ogni 10 s)."""
    if _st.get("geom_ok") == disp:
        return False
    if time.monotonic() - _st.get("geom_at", -100) < 10 and _st.get("geom_disp") == disp:
        return False
    _st.update(geom_at=time.monotonic(), geom_disp=disp)
    try:
        if _geometry(disp) == (W, H):
            _st["geom_ok"] = disp
            return False
        if _x_windows(disp):
            return False
    except Exception:
        return False
    _stop_display(disp)
    if _st["display"] == disp:
        _st["display"] = None
    _st["wm"] = None                               # il suo thread si chiude da solo (connessione persa)
    _inp.update(d=None, disp=None)
    return True


def _stop_display(disp):
    """Ferma lo schermo dell'Echo (il processo che lo tiene acceso e Xvfb/Xephyr)."""
    mark = f"host_main({disp!r})".encode()
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                args = f.read().split(b"\0")
        except OSError:
            continue
        exe = os.path.basename(args[0].decode("utf-8", "replace")) if args else ""
        if (exe in ("Xephyr", "Xvfb") and disp.encode() in args) or any(mark in a for a in args):
            try:
                os.kill(int(pid), signal.SIGTERM)
            except OSError:
                pass
    for _ in range(30):
        if not _alive(disp):
            break
        time.sleep(0.1)


def set_scale(name):
    """Grandezza delle app sull'Echo: vale per quelle aperte da ora in poi (le app la leggono all'avvio)."""
    if name not in SCALES:
        raise ValueError(name)
    config.CFG["desk_scale"] = name
    config.save_config(config.CFG)
    disp = current()
    if disp:
        subprocess.run(["xrdb", "-merge"], input=f"Xft.dpi: {dpi()}\nXcursor.size: {dpi() * 32 // 144}\n",
                       text=True, env=app_env(disp), capture_output=True, timeout=5)
    wm = _st["wm"]
    return bool(disp and wm and wm.windows())


def size():
    wm = _st["wm"]
    return (wm.W, wm.H) if wm is not None and getattr(wm, "W", None) else (W, H)


def ensure():
    """Accende lo schermo dell'Echo (se serve) e il suo gestore delle finestre; restituisce il DISPLAY."""
    reason = why_not()
    if reason:
        raise RuntimeError(reason)
    with _lock:
        disp = current()
        if disp:
            return disp
        disp = _free_display()
        os.makedirs(CACHE, exist_ok=True)
        log = open(LOG_FILE, "a")
        pkg_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        code = f"import sys; sys.path.insert(0, {pkg_parent!r}); from echopadlib import echodesk; " \
               f"echodesk.host_main({disp!r})"
        subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                         start_new_session=True, env=dict(os.environ, DISPLAY=PC_DISPLAY))
        log.close()
        for _ in range(60):
            time.sleep(0.1)
            if _alive(disp):
                break
        else:
            raise RuntimeError("The Echo desktop didn't start (see ~/.cache/echopad/echodesk.log)")
        _st["display"] = disp
        _save_state()
        env = app_env(disp)
        # solo questo utente puo' collegarsi (senza file di autorizzazione lo schermo accetterebbe tutti)
        subprocess.run(["xhost", "-"], env=env, capture_output=True, timeout=5)
        subprocess.run(["xhost", "+si:localuser:" + os.environ.get("USER", "")], env=env, capture_output=True,
                       timeout=5)
        # dimensione di testi e app (GTK, Qt, Firefox, Electron la leggono da qui)
        subprocess.run(["xrdb", "-merge"], input=f"Xft.dpi: {dpi()}\nXcursor.size: {dpi() * 32 // 144}\n", text=True, env=env,
                       capture_output=True, timeout=5)
        _start_wm(disp)
        return disp


def app_env(disp, base=None):
    """Ambiente per un'app sullo schermo dell'Echo (o del PC, con disp = PC_DISPLAY)."""
    env = dict(base or os.environ)
    env["DISPLAY"] = disp
    env.pop("WAYLAND_DISPLAY", None)
    for k in ("GDK_DPI_SCALE", "QT_SCALE_FACTOR", "QT_AUTO_SCREEN_SCALE_FACTOR", "ELECTRON_FORCE_DEVICE_SCALE"):
        env.pop(k, None)
    if disp != PC_DISPLAY:
        # niente GDK_DPI_SCALE / QT_SCALE_FACTOR: GTK, Qt, Firefox e Electron leggono gia' Xft.dpi dello schermo
        # (provato: con anche quelle Firefox veniva ingrandito 2,25 volte)
        env["MOZ_ENABLE_WAYLAND"] = "0"
        theme = _gtk_theme()
        if theme:
            env["GTK_THEME"] = theme                   # lo stesso tema del PC (senza XSETTINGS GTK userebbe Adwaita)
    return env


_theme = {"at": -100.0, "name": None}


def _gtk_theme():
    if time.monotonic() - _theme["at"] > 60:
        name = None
        for schema in ("org.cinnamon.desktop.interface", "org.gnome.desktop.interface"):
            try:
                out = subprocess.run(["gsettings", "get", schema, "gtk-theme"], capture_output=True, text=True,
                                     timeout=3).stdout.strip().strip("'")
            except (OSError, subprocess.TimeoutExpired):
                out = ""
            if out:
                name = out
                break
        _theme.update(at=time.monotonic(), name=name)
    return _theme["name"]


# ---------------------------------------------------------------------------
# Gestore delle finestre "come un telefono"
# ---------------------------------------------------------------------------
_SMALL_TYPES = ("_NET_WM_WINDOW_TYPE_DIALOG", "_NET_WM_WINDOW_TYPE_UTILITY", "_NET_WM_WINDOW_TYPE_SPLASH",
                "_NET_WM_WINDOW_TYPE_TOOLBAR", "_NET_WM_WINDOW_TYPE_NOTIFICATION", "_NET_WM_WINDOW_TYPE_MENU",
                "_NET_WM_WINDOW_TYPE_POPUP_MENU", "_NET_WM_WINDOW_TYPE_DROPDOWN_MENU",
                "_NET_WM_WINDOW_TYPE_TOOLTIP", "_NET_WM_WINDOW_TYPE_COMBO", "_NET_WM_WINDOW_TYPE_DND")


class DeskWM(threading.Thread):
    def __init__(self, disp):
        super().__init__(daemon=True, name="echodesk-wm")
        self.disp = disp
        self.d = xdisplay.Display(disp)
        self.root = self.d.screen().root
        self.a = {n: self.d.intern_atom(n) for n in (
            "WM_PROTOCOLS", "WM_DELETE_WINDOW", "WM_TAKE_FOCUS", "WM_STATE", "WM_CHANGE_STATE", "UTF8_STRING",
            "_NET_SUPPORTED", "_NET_SUPPORTING_WM_CHECK", "_NET_WM_NAME", "_NET_CLIENT_LIST",
            "_NET_CLIENT_LIST_STACKING", "_NET_ACTIVE_WINDOW", "_NET_CLOSE_WINDOW", "_NET_WM_STATE",
            "_NET_WM_STATE_FULLSCREEN", "_NET_WM_STATE_MAXIMIZED_VERT", "_NET_WM_STATE_MAXIMIZED_HORZ",
            "_NET_WM_STATE_HIDDEN", "_NET_WM_WINDOW_TYPE", "_NET_WM_PID", "_NET_FRAME_EXTENTS",
            "_NET_REQUEST_FRAME_EXTENTS", "_NET_NUMBER_OF_DESKTOPS", "_NET_CURRENT_DESKTOP",
            "_NET_DESKTOP_GEOMETRY", "_NET_WORKAREA", "_NET_WM_DESKTOP", "_NET_DESKTOP_VIEWPORT",
            "_NET_WM_ALLOWED_ACTIONS") + _SMALL_TYPES}
        self.wins = {}            # id -> {"win", "small", "iconic", "title", "cls", "pid", "transient"}
        self.order = []           # dal basso verso l'alto
        self.active = None
        self.ignore_unmap = {}

    # --- avvio ---
    def setup(self):
        catch = xerror.CatchError(xerror.BadAccess)
        self.root.change_attributes(event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask,
                                    background_pixel=0x0b0f14, onerror=catch)
        self.d.sync()
        if catch.get_error():
            raise RuntimeError("another window manager is running on the Echo desktop")
        self.root.clear_area()
        check = self.root.create_window(-10, -10, 1, 1, 0, X.CopyFromParent)
        for w in (self.root, check):
            w.change_property(self.a["_NET_SUPPORTING_WM_CHECK"], Xatom.WINDOW, 32, [check.id])
        check.change_property(self.a["_NET_WM_NAME"], self.a["UTF8_STRING"], 8, b"EchoPad")
        sup = [self.a[n] for n in ("_NET_SUPPORTED", "_NET_SUPPORTING_WM_CHECK", "_NET_WM_NAME", "_NET_CLIENT_LIST",
                                   "_NET_ACTIVE_WINDOW", "_NET_CLOSE_WINDOW", "_NET_WM_STATE",
                                   "_NET_WM_STATE_FULLSCREEN", "_NET_WM_STATE_MAXIMIZED_VERT",
                                   "_NET_WM_STATE_MAXIMIZED_HORZ", "_NET_WM_STATE_HIDDEN", "_NET_FRAME_EXTENTS",
                                   "_NET_WM_WINDOW_TYPE", "_NET_WORKAREA", "_NET_NUMBER_OF_DESKTOPS",
                                   "_NET_CURRENT_DESKTOP")]
        self.root.change_property(self.a["_NET_SUPPORTED"], Xatom.ATOM, 32, sup)
        self.root.change_property(self.a["_NET_NUMBER_OF_DESKTOPS"], Xatom.CARDINAL, 32, [1])
        self.root.change_property(self.a["_NET_CURRENT_DESKTOP"], Xatom.CARDINAL, 32, [0])
        self.W, self.H = self.d.screen().width_in_pixels, self.d.screen().height_in_pixels
        W, H = self.W, self.H
        self.root.change_property(self.a["_NET_DESKTOP_GEOMETRY"], Xatom.CARDINAL, 32, [W, H])
        self.root.change_property(self.a["_NET_DESKTOP_VIEWPORT"], Xatom.CARDINAL, 32, [0, 0])
        self.root.change_property(self.a["_NET_WORKAREA"], Xatom.CARDINAL, 32, [0, 0, W, H])
        # le finestre gia' aperte (EchoPad riavviato con app sull'Echo)
        for w in self.root.query_tree().children:
            try:
                at = w.get_attributes()
                if not at.override_redirect and at.map_state == X.IsViewable and w.id != check.id:
                    self.manage(w)
            except xerror.XError:
                pass
        self.d.flush()

    # --- proprieta' ---
    def _prop(self, w, name, kind=None):
        try:
            p = w.get_full_property(self.a[name] if name in self.a else self.d.intern_atom(name),
                                    kind or X.AnyPropertyType)
            return p.value if p else None
        except xerror.XError:
            return None

    def _title(self, w):
        v = self._prop(w, "_NET_WM_NAME", self.a["UTF8_STRING"])
        if v:
            return (v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v))[:120]
        try:
            n = w.get_wm_name()
            return (n.decode("latin-1") if isinstance(n, bytes) else n or "")[:120]
        except xerror.XError:
            return ""

    def _is_small(self, w):
        types = self._prop(w, "_NET_WM_WINDOW_TYPE") or []
        if any(t in [self.a[n] for n in _SMALL_TYPES] for t in types):
            return True
        try:
            if w.get_wm_transient_for():
                return True
            h = w.get_wm_normal_hints()
            if h and h.min_width and h.min_width == h.max_width and h.min_height == h.max_height:
                return True
        except xerror.XError:
            pass
        return False

    # --- gestione ---
    def manage(self, w):
        if w.id in self.wins:
            return
        try:
            w.change_attributes(event_mask=X.PropertyChangeMask)   # unmap/destroy arrivano dalla radice
            small = self._is_small(w)
            cls = w.get_wm_class() or ("", "")
            pid = (self._prop(w, "_NET_WM_PID") or [None])[0]
            trans = w.get_wm_transient_for()
        except xerror.XError:
            return
        self.wins[w.id] = {"win": w, "small": small, "iconic": False, "title": self._title(w),
                           "cls": (cls[1] or cls[0] or "").lower(), "pid": pid,
                           "transient": trans.id if trans else None}
        self._place(w.id)
        w.change_property(self.a["_NET_FRAME_EXTENTS"], Xatom.CARDINAL, 32, [0, 0, 0, 0])
        w.change_property(self.a["WM_STATE"], self.a["WM_STATE"], 32, [1, 0])     # NormalState
        w.change_property(self.a["_NET_WM_DESKTOP"], Xatom.CARDINAL, 32, [0])
        if not small:
            w.change_property(self.a["_NET_WM_STATE"], Xatom.ATOM, 32,
                              [self.a["_NET_WM_STATE_MAXIMIZED_VERT"], self.a["_NET_WM_STATE_MAXIMIZED_HORZ"]])
        w.map()
        self.activate(w.id)

    def _place(self, wid):
        r = self.wins[wid]
        w = r["win"]
        W, H = self.W, self.H
        try:
            if r["small"]:
                g = w.get_geometry()
                ww, hh = min(g.width, W), min(g.height, H)
                w.configure(x=(W - ww) // 2, y=(H - hh) // 2, width=ww, height=hh, border_width=0)
            else:
                w.configure(x=0, y=0, width=W, height=H, border_width=0)
        except xerror.XError:
            pass

    def unmanage(self, wid):
        if self.wins.pop(wid, None) is None:
            return
        if wid in self.order:
            self.order.remove(wid)
        if self.active == wid:
            self.active = None
            rest = [i for i in self.order if not self.wins[i]["iconic"]]
            if rest:
                self.activate(rest[-1])
        self._publish()

    def activate(self, wid):
        r = self.wins.get(wid)
        if not r:
            return
        w = r["win"]
        try:
            if r["iconic"]:
                r["iconic"] = False
                w.change_property(self.a["WM_STATE"], self.a["WM_STATE"], 32, [1, 0])
                w.map()
            if wid in self.order:
                self.order.remove(wid)
            self.order.append(wid)
            w.configure(stack_mode=X.Above)
            for cid, c in list(self.wins.items()):         # i suoi dialoghi restano sopra
                if c["transient"] == wid and not c["iconic"]:
                    self.order.remove(cid)
                    self.order.append(cid)
                    c["win"].configure(stack_mode=X.Above)
            target = wid
            kids = [cid for cid in self.order if self.wins[cid]["transient"] == wid]
            if kids:
                target = kids[-1]
            tw = self.wins[target]["win"]
            protos = self._prop(tw, "WM_PROTOCOLS") or []
            tw.set_input_focus(X.RevertToPointerRoot, X.CurrentTime)
            if self.a["WM_TAKE_FOCUS"] in protos:
                self._client_msg(tw, self.a["WM_PROTOCOLS"], [self.a["WM_TAKE_FOCUS"], X.CurrentTime])
            self.active = wid if not self.wins[wid]["small"] or not self.wins[wid]["transient"] \
                else self.wins[wid]["transient"]
            self.root.change_property(self.a["_NET_ACTIVE_WINDOW"], Xatom.WINDOW, 32, [target])
        except xerror.XError:
            pass
        self._publish()

    def iconify(self, wid):
        r = self.wins.get(wid)
        if not r or r["iconic"]:
            return
        r["iconic"] = True
        self.ignore_unmap[wid] = self.ignore_unmap.get(wid, 0) + 1
        try:
            r["win"].unmap()
            r["win"].change_property(self.a["WM_STATE"], self.a["WM_STATE"], 32, [3, 0])   # IconicState
        except xerror.XError:
            pass
        if self.active == wid:
            self.active = None
            rest = [i for i in self.order if not self.wins[i]["iconic"] and not self.wins[i]["transient"]]
            if rest:
                self.activate(rest[-1])
        self._publish()

    def close(self, wid):
        r = self.wins.get(wid)
        if not r:
            return
        w = r["win"]
        if self.a["WM_DELETE_WINDOW"] in (self._prop(w, "WM_PROTOCOLS") or []):
            self._client_msg(w, self.a["WM_PROTOCOLS"], [self.a["WM_DELETE_WINDOW"], X.CurrentTime])
        else:
            try:
                w.kill_client()
            except xerror.XError:
                pass

    def _client_msg(self, w, typ, data):
        data = (list(data) + [0] * 5)[:5]
        ev = xevent.ClientMessage(window=w, client_type=typ, data=(32, data))
        try:
            w.send_event(ev, event_mask=X.NoEventMask)
        except xerror.XError:
            pass

    def _publish(self):
        try:
            ids = [i for i in self.order if i in self.wins]
            self.root.change_property(self.a["_NET_CLIENT_LIST"], Xatom.WINDOW, 32, ids)
            self.root.change_property(self.a["_NET_CLIENT_LIST_STACKING"], Xatom.WINDOW, 32, ids)
        except xerror.XError:
            pass
        _st["ver"] += 1

    def windows(self):
        out = []
        for wid in reversed(self.order):
            r = self.wins.get(wid)
            if r and not r["transient"] and not (r["small"] and not r["title"]):
                cls = (r["cls"] or "").lower()
                out.append({"id": wid, "title": r["title"], "app": r["cls"], "iconic": r["iconic"],
                            "active": wid == self.active, "pid": r["pid"],
                            "movable": not any(cls.startswith(x) for x in _NO_MOVE)})
        return out

    # --- ciclo degli eventi ---
    def run(self):
        try:
            self.setup()
        except Exception as e:
            print("echodesk wm:", e, flush=True)
            return
        while True:
            try:
                e = self.d.next_event()
                self.handle(e)
                self.d.flush()
            except (xerror.ConnectionClosedError, OSError):
                print("echodesk wm: the Echo desktop closed", flush=True)
                with _lock:
                    if _st["wm"] is self:
                        _st["wm"] = None
                return
            except Exception as ex:          # un evento strano non deve fermare il gestore
                print("echodesk wm:", repr(ex), flush=True)

    def handle(self, e):
        t = e.type
        if t == X.MapRequest:
            self.manage(e.window)
        elif t == X.ConfigureRequest:
            W, H = self.W, self.H
            wid = e.window.id
            if wid in self.wins and not self.wins[wid]["small"]:
                self._place(wid)
                ev = xevent.ConfigureNotify(event=e.window, window=e.window, above_sibling=X.NONE, x=0, y=0,
                                            width=W, height=H, border_width=0, override=False)
                e.window.send_event(ev, event_mask=X.StructureNotifyMask)
            else:
                kw = {}
                m = e.value_mask
                for bit, name in ((X.CWWidth, "width"), (X.CWHeight, "height")):
                    if m & bit:
                        kw[name] = min(getattr(e, name), W if name == "width" else H)
                if wid in self.wins:              # dialogo: resta al centro
                    if kw:
                        ww, hh = kw.get("width", e.window.get_geometry().width), \
                            kw.get("height", e.window.get_geometry().height)
                        kw.update(x=(W - ww) // 2, y=(H - hh) // 2)
                else:
                    for bit, name in ((X.CWX, "x"), (X.CWY, "y"), (X.CWBorderWidth, "border_width")):
                        if m & bit:
                            kw[name] = getattr(e, name)
                    if m & X.CWStackMode:
                        kw["stack_mode"] = e.stack_mode
                if kw:
                    try:
                        e.window.configure(**kw)
                    except xerror.XError:
                        pass
        elif t == X.UnmapNotify:
            wid = e.window.id
            if e.event.id != self.root.id:
                return
            if self.ignore_unmap.get(wid) and not e.send_event:
                self.ignore_unmap[wid] -= 1                 # l'ha nascosta il gestore (minimizzata)
            elif wid in self.wins:
                self.unmanage(wid)
        elif t == X.DestroyNotify:
            self.ignore_unmap.pop(e.window.id, None)
            self.unmanage(e.window.id)
        elif t == X.PropertyNotify:
            r = self.wins.get(e.window.id)
            if r and e.atom in (self.a["_NET_WM_NAME"], Xatom.WM_NAME):
                r["title"] = self._title(e.window)
                _st["ver"] += 1
        elif t == X.ClientMessage:
            wid, typ = e.window.id, e.client_type
            data = e.data[1]
            if typ == self.a["_NET_ACTIVE_WINDOW"]:
                self.activate(wid)
            elif typ == self.a["_NET_CLOSE_WINDOW"]:
                self.close(wid)
            elif typ == self.a["WM_CHANGE_STATE"] and data[0] == 3:
                self.iconify(wid)
            elif typ == self.a["_NET_REQUEST_FRAME_EXTENTS"]:
                e.window.change_property(self.a["_NET_FRAME_EXTENTS"], Xatom.CARDINAL, 32, [0, 0, 0, 0])


def _start_wm(disp):
    wm = _st["wm"]
    if wm and wm.is_alive() and wm.disp == disp:
        return
    try:
        wm = DeskWM(disp)
    except Exception as e:
        print("echodesk wm:", e, flush=True)
        return
    _st["wm"] = wm
    wm.start()


def _send_root(disp, typ, wid, data):
    """Comando al gestore delle finestre da un altro thread: un ClientMessage alla radice (come fanno le app)."""
    d = xdisplay.Display(disp)
    try:
        root = d.screen().root
        ev = xevent.ClientMessage(window=d.create_resource_object("window", wid),
                                  client_type=d.intern_atom(typ), data=(32, (list(data) + [0] * 5)[:5]))
        root.send_event(ev, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
        d.flush()
    finally:
        d.close()


def window_command(what, wid):
    disp = current()
    wm = _st["wm"]
    if not disp or not wm or int(wid) not in wm.wins:
        raise RuntimeError("This window has closed")
    wid = int(wid)
    if what == "activate":
        _send_root(disp, "_NET_ACTIVE_WINDOW", wid, [2, 0, 0])
    elif what == "close":
        _send_root(disp, "_NET_CLOSE_WINDOW", wid, [0, 2])
    elif what == "minimize":
        _send_root(disp, "WM_CHANGE_STATE", wid, [3])
    else:
        raise KeyError(what)


# ---------------------------------------------------------------------------
# Tocchi e tastiera (XTest sullo schermo dell'Echo)
# ---------------------------------------------------------------------------
_inp = {"d": None, "disp": None, "down": False}
_inp_lock = threading.Lock()


def _input_display():
    disp = current()
    if not disp:
        raise RuntimeError("The Echo desktop is off")
    if _inp["disp"] != disp:
        try:
            if _inp["d"]:
                _inp["d"].close()
        except Exception:
            pass
        _inp.update(d=xdisplay.Display(disp), disp=disp)
    return _inp["d"]


def _focus_under(d, x, y):
    """Un tocco su una finestra che non e' quella attiva la porta davanti (come un clic in un desktop normale)."""
    wm = _st["wm"]
    if not wm:
        return
    for wid in reversed(wm.order):
        r = wm.wins.get(wid)
        if not r or r["iconic"]:
            continue
        try:
            g = r["win"].get_geometry()
        except xerror.XError:
            continue
        if g.x <= x < g.x + g.width and g.y <= y < g.y + g.height:
            top = r["transient"] or wid
            if top != wm.active and not r["small"]:
                _send_root(current(), "_NET_ACTIVE_WINDOW", wid, [2, 0, 0])
            return


def pointer(kind, x=0, y=0, button=1, dx=0, dy=0):
    """kind: click, rclick, down, move, up, scroll. Coordinate in pixel dello schermo dell'Echo."""
    sw, sh = size()
    x, y = max(0, min(sw - 1, int(x))), max(0, min(sh - 1, int(y)))
    with _inp_lock:
        d = _input_display()
        try:
            if kind in ("click", "rclick", "down"):
                _focus_under(d, x, y)
            xtest.fake_input(d, X.MotionNotify, x=x, y=y)
            if kind in ("click", "rclick"):
                b = 3 if kind == "rclick" else int(button)
                xtest.fake_input(d, X.ButtonPress, b)
                xtest.fake_input(d, X.ButtonRelease, b)
            elif kind == "down":
                xtest.fake_input(d, X.ButtonPress, int(button))
                _inp["down"] = True
            elif kind == "up":
                if _inp["down"]:
                    xtest.fake_input(d, X.ButtonRelease, int(button))
                _inp["down"] = False
            elif kind == "scroll":
                for n, (neg, pos) in ((int(dy), (4, 5)), (int(dx), (6, 7))):
                    b = pos if n > 0 else neg
                    for _ in range(min(abs(n), 20)):
                        xtest.fake_input(d, X.ButtonPress, b)
                        xtest.fake_input(d, X.ButtonRelease, b)
            elif kind != "move":
                raise KeyError(kind)
            d.sync()
        except (xerror.ConnectionClosedError, OSError):
            _inp.update(d=None, disp=None)
            raise RuntimeError("The Echo desktop closed")


_KEYS = {"Backspace": "BackSpace", "Enter": "Return", "Tab": "Tab", "Escape": "Escape", "Delete": "Delete",
         "ArrowLeft": "Left", "ArrowRight": "Right", "ArrowUp": "Up", "ArrowDown": "Down", "Home": "Home",
         "End": "End", "PageUp": "Prior", "PageDown": "Next", "ctrl+a": "ctrl+a", "ctrl+c": "ctrl+c",
         "ctrl+v": "ctrl+v", "ctrl+z": "ctrl+z", "ctrl+l": "ctrl+l", "ctrl+t": "ctrl+t", "ctrl+w": "ctrl+w",
         "F5": "F5", "alt+Left": "alt+Left"}


def type_text(text=None, key=None):
    disp = current()
    if not disp:
        raise RuntimeError("The Echo desktop is off")
    send_keys(text, key, app_env(disp))


def send_keys(text, key, env):
    if not shutil.which("xdotool"):
        raise RuntimeError("Missing xdotool: sudo apt install xdotool")
    if key:
        if key not in _KEYS:
            raise KeyError(key)
        cmd = ["xdotool", "key", "--clearmodifiers", _KEYS[key]]
    else:
        cmd = ["xdotool", "type", "--delay", "8", "--", str(text or "")[:2000]]
    subprocess.run(cmd, env=env, capture_output=True, timeout=20)


# ---------------------------------------------------------------------------
# Immagine (MJPEG)
# ---------------------------------------------------------------------------
_img = {"proc": None, "frame": None, "seq": 0, "viewers": 0, "idle_since": 0.0, "disp": None}
_img_cond = threading.Condition()
# 25 fotogrammi al secondo, codifica JPEG su un solo thread: con i thread di ffmpeg ogni fotogramma restava in
# coda per altri 3 (06/12/2026: ~284 ms fra un tasto e l'immagine, ora ~20 ms). Si mandano solo quelli cambiati.
FPS = 25


def _reader(proc):
    buf = b""
    last = None
    while True:
        chunk = proc.stdout.read(65536)
        if not chunk:
            break
        buf += chunk
        while True:
            start = buf.find(b"\xff\xd8")
            end = buf.find(b"\xff\xd9", start + 2) if start >= 0 else -1
            if end < 0:
                if start > 0:
                    buf = buf[start:]
                break
            frame, buf = buf[start:end + 2], buf[end + 2:]
            if frame != last:                         # immagine uguale: niente da mandare
                last = frame
                with _img_cond:
                    _img["frame"] = frame
                    _img["seq"] += 1
                    _img_cond.notify_all()
    with _img_cond:
        if _img["proc"] is proc:
            _img["proc"] = None
        _img_cond.notify_all()


def grab():
    """(chiave, argomenti di ffmpeg) per riprendere lo schermo dell'Echo; None se e' spento."""
    disp = current()
    return disp and (disp, ["-draw_mouse", "0", "-framerate", str(FPS), "-video_size", f"{W}x{H}", "-i", disp])


def _grabber():
    """Tiene acceso ffmpeg finche' qualcuno guarda (e 5 s dopo)."""
    while True:
        with _img_cond:
            _img_cond.wait_for(lambda: _img["viewers"] > 0, timeout=None)
        try:
            src = impl().grab()
        except Exception:
            src = None
        if not src:
            time.sleep(0.5)
            continue
        disp, args = src
        with _img_cond:
            running = _img["proc"] is not None and _img["proc"].poll() is None and _img["disp"] == disp
        if not running:
            p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-f", "x11grab"] + args +
                                 ["-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "6", "-threads", "1",
                                  "-flush_packets", "1", "-"],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            with _img_cond:
                _img.update(proc=p, disp=disp)
            threading.Thread(target=_reader, args=(p,), daemon=True).start()
        while True:
            time.sleep(1)
            try:
                now = impl().grab()
            except Exception:
                now = None
            moved = not now or now[0] != disp
            with _img_cond:
                p = _img["proc"]
                if p is None or p.poll() is not None:
                    break
                if moved:                          # schermo spento o cambiato di misura: si riprende quello nuovo
                    p.terminate()
                    _img["proc"] = None
                    break
                if _img["viewers"] > 0:
                    _img["idle_since"] = time.monotonic()
                elif time.monotonic() - _img["idle_since"] > 5:
                    p.terminate()
                    _img["proc"] = None
                    break


_grab_started = threading.Event()


def stream(write):
    """Manda i fotogrammi a write(bytes) finche' la connessione e' aperta (multipart/x-mixed-replace)."""
    if not _grab_started.is_set():
        _grab_started.set()
        threading.Thread(target=_grabber, daemon=True).start()
    with _img_cond:
        _img["viewers"] += 1
        _img["idle_since"] = time.monotonic()
        _img_cond.notify_all()
        seq = -1 if _img["frame"] else _img["seq"]
    try:
        # il separatore va mandato subito DOPO ogni immagine: Chrome e il WebView mostrano un fotogramma solo
        # quando arriva il separatore che lo chiude (con lo schermo fermo resterebbe tutto nero)
        write(b"--frame\r\n")
        while True:
            with _img_cond:
                _img_cond.wait_for(lambda: _img["seq"] != seq, timeout=10)
                frame, cur = _img["frame"], _img["seq"]
            if not frame:
                continue
            seq = cur                              # dopo 10 s senza novita' si rimanda l'ultima (scopre se e' chiusa)
            write(b"Content-Type: image/jpeg\r\nContent-Length: " + str(len(frame)).encode() +
                  b"\r\n\r\n" + frame + b"\r\n--frame\r\n")
    finally:
        with _img_cond:
            _img["viewers"] -= 1


# ---------------------------------------------------------------------------
# App: aprirle sull'Echo e spostarle tra PC ed Echo
# ---------------------------------------------------------------------------
_NO_MOVE = ("cinnamon", "nemo-desktop", "gnome-terminal", "hidamari", "steam_app_", "minecraft", "steam", "echopad-control",
            "echopad", "xephyr", "obs", "gdlauncher", "prismlauncher", "lutris")
_BROWSERS = ("firefox", "navigator", "librewolf", "google-chrome", "chromium", "brave-browser", "vivaldi",
             "microsoft-edge", "zen")


def _x_windows(disp):
    """[(id, pid, classe)] delle finestre di primo livello di uno schermo (_NET_CLIENT_LIST)."""
    d = xdisplay.Display(disp)
    out = []
    try:
        root = d.screen().root
        lst = root.get_full_property(d.intern_atom("_NET_CLIENT_LIST"), Xatom.WINDOW)
        for wid in (lst.value if lst else []):
            w = d.create_resource_object("window", wid)
            try:
                p = w.get_full_property(d.intern_atom("_NET_WM_PID"), Xatom.CARDINAL)
                cls = w.get_wm_class() or ("", "")
                out.append((int(wid), p.value[0] if p else None, (cls[1] or cls[0] or "").lower(),
                            (cls[0] or "").lower()))
            except xerror.XError:
                pass
    finally:
        d.close()
    return out


def _desktop_exec(cls, inst):
    """Il comando del file .desktop dell'app (StartupWMClass o nome del file uguale alla classe)."""
    dirs = [os.path.expanduser("~/.local/share/applications"), "/usr/share/applications",
            os.path.expanduser("~/.local/share/flatpak/exports/share/applications"),
            "/var/lib/flatpak/exports/share/applications", "/var/lib/snapd/desktop/applications"]
    found = None
    for d in dirs:
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for n in names:
            if not n.endswith(".desktop"):
                continue
            try:
                text = open(os.path.join(d, n), encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            main = text.split("\n[", 1)[0]
            wmc = re.search(r"^StartupWMClass=(.+)$", main, re.M)
            ex = re.search(r"^Exec=(.+)$", main, re.M)
            if not ex or re.search(r"^NoDisplay=true", main, re.M) and not wmc:
                continue
            stem = n[:-8].lower()
            if (wmc and wmc.group(1).strip().lower() in (cls, inst)) or stem in (cls, inst) or \
                    stem.split(".")[-1] in (cls, inst):
                found = found or ex.group(1)
                if wmc:
                    return _clean_exec(ex.group(1))
    return _clean_exec(found) if found else None


def _clean_exec(line):
    try:
        args = shlex.split(line)
    except ValueError:
        return None
    return [a for a in args if not re.fullmatch(r"%[fFuUdDnNickvm]", a)] or None


def _launch_cmd(pid, cls, inst):
    from . import app_buttons, windowing
    try:
        own = [a.decode("utf-8", "replace") for a in open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0") if a]
    except (OSError, TypeError):
        own = []
    # partita con un profilo suo (Firefox -profile, Chrome --user-data-dir...): si riapre uguale
    if any(a.split("=")[0] in ("-profile", "--profile", "-P", "--user-data-dir", "-no-remote", "--no-remote")
           for a in own[1:]):
        # senza gli indirizzi con cui era partita: le schede tornano dal ripristino della sessione (niente doppioni)
        return [own[0]] + [a for a in own[1:] if not re.match(r"^[a-z][a-z0-9+.-]*:", a)]
    for k, (label, emo, cmd, rule) in app_buttons.APP_CATALOG.items():
        if rule and rule.get("class") and rule["class"].lower() in (cls, inst) and not rule.get("title"):
            c = windowing.pick_command(cmd)
            if c:
                return c
    return _desktop_exec(cls, inst) or own or None


def _pid_alive(pid):
    """Vivo e non "zombie" (le app avviate da EchoPad sono sue figlie: chiuse restano zombie finche' non le si
    raccoglie)."""
    try:
        os.waitpid(pid, os.WNOHANG)
    except (ChildProcessError, OSError, TypeError):
        pass
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] not in ("Z", "X")
    except (OSError, IndexError, TypeError):
        return False


def _firefox_profile(pid):
    """La cartella del profilo di un Firefox aperto: da -profile, o dal file "lock" del profilo (dice il pid)."""
    try:
        args = [a.decode("utf-8", "replace") for a in open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0")]
    except OSError:
        return None
    if "-profile" in args[:-1]:
        return os.path.expanduser(args[args.index("-profile") + 1])
    import glob
    for lock in glob.glob(os.path.expanduser("~/.mozilla/firefox/*/lock")) + \
            glob.glob(os.path.expanduser("~/snap/firefox/common/.mozilla/firefox/*/lock")):
        try:
            if os.readlink(lock).endswith(f"+{pid}"):
                return os.path.dirname(lock)
        except OSError:
            pass
    return None


def _mark_resume(prof):
    """Firefox: se non riapre da solo le schede (browser.startup.page = 3), glielo fa fare una volta."""
    if not prof:
        return
    prefs = os.path.join(prof, "prefs.js")
    try:
        text = open(prefs, encoding="utf-8").read()
    except OSError:
        return
    if re.search(r'user_pref\("browser\.startup\.page",\s*3\)', text):
        return                                          # riapre gia' da solo
    with open(prefs, "a", encoding="utf-8") as f:
        f.write('user_pref("browser.sessionstore.resume_session_once", true);\n')


def _close_on(disp, ids):
    """Chiede la chiusura delle finestre (come il pulsante X)."""
    for wid in ids:
        if disp == current() and _st["wm"]:
            _send_root(disp, "_NET_CLOSE_WINDOW", wid, [0, 2])
        else:
            subprocess.run(["wmctrl", "-ic", hex(wid)], env=app_env(disp), capture_output=True, timeout=5)


def move_app(src, dst, wid, label=""):
    """Chiude l'app della finestra wid sullo schermo src e la riapre sullo schermo dst."""
    wins = _x_windows(src)
    me = next((w for w in wins if w[0] == int(wid)), None)
    if not me:
        raise RuntimeError("This window has closed")
    _, pid, cls, inst = me
    if any(cls.startswith(x) or inst.startswith(x) for x in _NO_MOVE):
        raise RuntimeError("This app stays where it is")
    if not pid or not _pid_alive(pid):
        raise RuntimeError("Can't tell which app this window belongs to")
    cmd = _launch_cmd(pid, cls, inst)
    if not cmd:
        raise RuntimeError("Don't know how to reopen this app")
    flatpak = cmd[:2] == ["flatpak", "run"] or "flatpak" in cmd[:1]
    fid = next((a for a in cmd[cmd.index("run") + 1:] if not a.startswith("-")), None) if "run" in cmd else None
    mine = [w[0] for w in wins if w[1] == pid]
    browser = any(cls.startswith(b) or inst.startswith(b) for b in _BROWSERS)
    prof = _firefox_profile(pid) if "firefox" in (cls, inst) or inst == "navigator" else None
    if browser and not flatpak:
        os.kill(pid, signal.SIGTERM)          # i browser: chiusura "vera", cosi' riaprono tutte le finestre
    else:
        _close_on(src, mine)
        for _ in range(40):                   # aspetta che le finestre spariscano (fino a 8 s)
            time.sleep(0.2)
            if not any(w[0] in mine for w in _x_windows(src)):
                break
        else:
            raise RuntimeError(f"{label or 'The app'} is asking something: answer it, then try again")
        time.sleep(1.5)
        if _pid_alive(pid):                   # app che restano nell'area di notifica (Discord, Telegram...)
            if flatpak and fid:
                subprocess.run(["flatpak", "kill", fid], capture_output=True, timeout=10)
            else:
                os.kill(pid, signal.SIGTERM)
    for _ in range(75):                       # fino a 15 s
        if not _pid_alive(pid):
            break
        time.sleep(0.2)
    else:
        raise RuntimeError(f"{label or 'The app'} didn't close")
    if prof:
        _mark_resume(prof)
    time.sleep(0.4)
    subprocess.Popen(cmd, env=app_env(dst), cwd=os.path.expanduser("~"), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    # aspetta la finestra dall'altra parte (fino a 25 s)
    for _ in range(50):
        time.sleep(0.5)
        if any(w[2] == cls for w in _x_windows(dst)):
            return True
    return False


def to_echo(xid):
    disp = ensure()
    ok = move_app(PC_DISPLAY, disp, int(xid))
    _st["show"] += 1                           # l'Echo apre da solo la scheda Desktop
    _st["ver"] += 1
    return "Moved to Echo" if ok else "Reopening on Echo..."


def to_pc(wid):
    disp = current()
    if not disp:
        raise RuntimeError("The Echo desktop is off")
    ok = move_app(disp, PC_DISPLAY, int(wid))
    return "Moved to the PC" if ok else "Reopening on the PC..."


def launch(app_id):
    from . import app_buttons, windowing
    if app_id not in app_buttons.APP_CATALOG:
        raise KeyError(app_id)
    label, _, cmd, rule = app_buttons.APP_CATALOG[app_id]
    c = windowing.pick_command(cmd)
    if not c:
        raise RuntimeError(f"{label} is not installed")
    if _open_on_pc(c, rule):
        # Firefox, Nemo, il terminale, Discord... hanno un'istanza sola: la finestra nuova comparirebbe sul PC.
        # Non la si chiude da soli (Firefox ha YouTube Music, una chat potrebbe essere a meta'): lo sceglie chi usa
        raise RuntimeError(f"{label} is open on the PC: move it here with the button next to minimize")
    disp = ensure()
    if _is_gnome_terminal(c):
        c = _echo_terminal(disp)
    subprocess.Popen(c, env=app_env(disp), cwd=os.path.expanduser("~"), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return f"Opening {label}..."


# gnome-terminal apre le finestre dal suo server (gnome-terminal-server), avviato dal D-Bus della sessione e quindi
# sullo schermo del PC. Sull'Echo si avvia un server tutto suo con un altro nome (--app-id): resta li'.
TERM_APP_ID = "io.github.czmblu.echopad.Terminal"
TERM_SERVER = "/usr/libexec/gnome-terminal-server"


def _is_gnome_terminal(cmd):
    exe = shutil.which(cmd[0]) if cmd else None
    return bool(exe) and "gnome-terminal" in os.path.realpath(exe) and os.path.exists(TERM_SERVER)


def _echo_terminal(disp):
    running = False
    for pid in os.listdir("/proc"):
        if pid.isdigit():
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as f:
                    running = running or (TERM_APP_ID.encode() in f.read() and _pid_alive(int(pid)))
            except OSError:
                pass
    if not running:
        subprocess.Popen([TERM_SERVER, "--app-id", TERM_APP_ID], env=app_env(disp), cwd=os.path.expanduser("~"),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        time.sleep(1.2)                            # il tempo di prendersi il nome sul D-Bus
    return ["gnome-terminal", "--app-id", TERM_APP_ID]


def app_names(cmd, rule):
    """I nomi con cui riconoscere le finestre dell'app di questo comando (classe, programma, id del Flatpak)."""
    names = set()
    if rule and rule.get("class"):
        names.add(rule["class"].lower())
    args = [a for a in cmd if "=" not in a and a != "env"]
    if args[:2] == ["flatpak", "run"] and len(args) > 2:
        names.add(args[2].split(".")[-1].lower())
    elif args:
        exe = shutil.which(args[0]) or args[0]
        base = os.path.basename(os.path.realpath(exe)).lower()
        for suf in (".wrapper", ".real", ".sh"):
            base = base[:-len(suf)] if base.endswith(suf) else base
        names.add(base)
    names.discard("")
    return names


_win_icons = {}             # classe della finestra -> id dell'icona


def window_icon(cls):
    """L'indirizzo dell'icona di una finestra: quella dell'app del catalogo, altrimenti quella col nome della classe."""
    from . import app_buttons, icons, windowing
    key = (cls or "").lower()
    if not key:
        return None
    if key not in _win_icons:
        found = "player:" + key
        for k, v in app_buttons.APP_CATALOG.items():
            c = windowing.pick_command(v[2]) if k in icons.APP_ICONS and k != "ytmusic" else None
            if c and any(n in key for n in app_names(c, v[3])):
                found = "app:" + k
                break
        _win_icons[key] = found
    return icons.icon_url(_win_icons[key])


def _open_on_pc(cmd, rule):
    """True se l'app del comando ha gia' una finestra sullo schermo del PC."""
    names = app_names(cmd, rule)
    try:
        wins = _x_windows(PC_DISPLAY)
    except Exception:
        return False
    for _, _, cls, inst in wins:
        cls, inst = (cls or "").lower(), (inst or "").lower()
        if any(cls.startswith(x) or inst.startswith(x) for x in _NO_MOVE if x != "steam"):
            continue
        if any(n in cls or n in inst for n in names):
            return True
    return False


def job(fn, *args):
    """Spostamenti lunghi in un thread: la pagina chiede il risultato con /api/echodesk/job?id=."""
    with _lock:
        _st["job_n"] += 1
        jid = _st["job_n"]
        _st["jobs"][jid] = None
        for old in [k for k in _st["jobs"] if k < jid - 20]:
            _st["jobs"].pop(old, None)

    def work():
        try:
            res = {"ok": True, "text": fn(*args)}
        except Exception as e:
            res = {"ok": False, "error": str(e)}
        _st["jobs"][jid] = res
    threading.Thread(target=work, daemon=True).start()
    return jid


def job_result(jid):
    return _st["jobs"].get(int(jid))


# ---------------------------------------------------------------------------
# Stato per la pagina, pulsante sul PC
# ---------------------------------------------------------------------------
def state():
    from . import app_buttons, icons, windowing
    reason = why_not()
    disp = current() if not reason else None
    wm = _st["wm"]
    apps = [{"id": k, "label": v[0], "icon": v[1],
             "img": icons.icon_url("app:" + k) if k in icons.APP_ICONS else None}
            for k, v in app_buttons.APP_CATALOG.items() if k not in ("ytmusic", "obs", "steam")
            and windowing.app_installed(k)] if not reason else []
    return {"available": reason is None, "why": reason, "running": bool(disp), "backend": backend(),
            "size": list(size()), "scale": scale_name(), "windows": [dict(w, img=window_icon(w["app"])) for w in wm.windows()]
            if (disp and wm) else [], "ver": _st["ver"],
            "show": _st["show"], "apps": apps, "button": os.path.exists(BUTTON_FLAG),
            "cinnamon": _has_cinnamon()}


def brief():
    """Il pezzo per /api/status: la pagina capisce se aggiornare la scheda o aprirla."""
    return {"ver": _st["ver"], "show": _st["show"]}


def _has_cinnamon():
    return shutil.which("cinnamon") is not None and "cinnamon" in (os.environ.get("XDG_CURRENT_DESKTOP") or
                                                                   os.environ.get("DESKTOP_SESSION") or "").lower()


def set_button(on):
    """Pulsante "sposta sull'Echo" sulle finestre del PC: estensione di Cinnamon + file che lo accende."""
    os.makedirs(CACHE, exist_ok=True)
    if not on:
        try:
            os.remove(BUTTON_FLAG)
        except OSError:
            pass
        return False
    if not _has_cinnamon():
        raise RuntimeError("The button on windows needs Cinnamon for now")
    install_extension()
    _write_flag()
    return True


def _write_flag():
    """"real" nel file: il secondo schermo e' vero, il pulsante sposta la finestra senza chiudere l'app."""
    from . import screen2
    with open(BUTTON_FLAG, "w") as f:
        f.write("real" if screen2.ready() else "")


def install_extension():
    """Copia l'estensione (se e' cambiata) e la aggiunge a quelle attive di Cinnamon."""
    if not os.path.isdir(EXT_SRC) or not _has_cinnamon():
        return
    changed = False
    os.makedirs(EXT_DST, exist_ok=True)
    for n in os.listdir(EXT_SRC):
        src, dst = os.path.join(EXT_SRC, n), os.path.join(EXT_DST, n)
        data = open(src, "rb").read()
        try:
            same = open(dst, "rb").read() == data
        except OSError:
            same = False
        if not same:
            with open(dst, "wb") as f:
                f.write(data)
            changed = True
    try:
        cur = subprocess.run(["gsettings", "get", "org.cinnamon", "enabled-extensions"], capture_output=True,
                             text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return
    if EXT_UUID not in cur:
        items = re.findall(r"'([^']*)'", cur)
        items.append(EXT_UUID)
        subprocess.run(["gsettings", "set", "org.cinnamon", "enabled-extensions",
                        "[" + ", ".join(f"'{i}'" for i in items) + "]"], capture_output=True, timeout=5)
    elif changed:
        # estensione aggiornata: Cinnamon la ricarica se la si toglie e rimette
        items = re.findall(r"'([^']*)'", cur)
        rest = [i for i in items if i != EXT_UUID]
        subprocess.run(["gsettings", "set", "org.cinnamon", "enabled-extensions",
                        "[" + ", ".join(f"'{i}'" for i in rest) + "]"], capture_output=True, timeout=5)
        time.sleep(0.5)
        subprocess.run(["gsettings", "set", "org.cinnamon", "enabled-extensions",
                        "[" + ", ".join(f"'{i}'" for i in rest + [EXT_UUID]) + "]"], capture_output=True,
                       timeout=5)


def startup():
    """All'avvio di EchoPad: riprende lo schermo dell'Echo se era acceso e aggiorna l'estensione."""
    from . import screen2
    if screen2.ready():
        screen2.startup()
    elif why_not():
        return
    else:
        current()
    if os.path.exists(BUTTON_FLAG):
        try:
            _write_flag()
            install_extension()
        except Exception as e:
            print("echodesk:", e, flush=True)
