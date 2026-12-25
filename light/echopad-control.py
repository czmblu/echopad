#!/usr/bin/env python3
"""EchoPad Control (01/12/2026: diventato una pagina web servita da EchoPad, /control).

    echopad-control.py                apre la finestra di EchoPad Control (accende EchoPad se e' spento)
    echopad-control.py --background   in sottofondo: avvisi sul desktop se EchoPad si ferma, Echo smette di
                                      rispondere o l'Echo Show si scollega (si avvia all'accesso)

La finestra: su Linux una piccola finestra con WebKit (gir1.2-webkit2-4.1, gia' presente su Mint e Ubuntu), su
Windows Edge in modalita' app; altrimenti il browser predefinito. Senza EchoPad su questo PC (nessun codice in
~/.config/echopad) avvia l'EchoPad virtuale (echopad.py con ECHOPAD_DEMO=1, cartella temporanea, solo 127.0.0.1)
e la pagina dice "EchoPad not connected". Nel pacchetto "solo EchoPad Control" si aggiorna da solo da GitHub.
Quando questo file cambia (aggiornamento), il controllo in sottofondo riparte da solo con quello nuovo.
"""
import atexit
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

VERSION = "0.1.0"                # come EchoPad: escono insieme
SELF = os.path.abspath(__file__)
HERE = os.path.dirname(SELF)
WINDOWS = os.name == "nt"
CONFIG_DIR = os.path.expanduser(os.environ.get("ECHOPAD_HOME") or "~/.config/echopad")
UPDATE_URL = os.environ.get("ECHOPAD_UPDATE_URL") or "https://api.github.com/repos/czmblu/echopad/releases/latest"
CONTROL_ONLY_DIR = (os.path.join(os.environ.get("LOCALAPPDATA", ""), "EchoPad Control") if WINDOWS
                    else os.path.expanduser("~/.local/share/echopad-control"))
CONTROL_SETTINGS = os.path.expanduser("~/.config/echopad-control/settings.json")
RUNTIME = os.environ.get("XDG_RUNTIME_DIR") or (os.environ.get("TEMP", ".") if WINDOWS else "/tmp")
QUIET_FILE = os.path.join(RUNTIME, "echopad-quiet")       # riavvio voluto: per 90 s niente avvisi
ICON = os.path.join(HERE, "echopad.svg")
TITLE = "EchoPad Control"


def _read_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def cfg():
    c = _read_json(os.path.join(CONFIG_DIR, "config.json"), {}) or {}
    c.setdefault("port", 8765)
    return c


def token():
    try:
        return open(os.path.join(CONFIG_DIR, "token")).read().strip()
    except OSError:
        return ""


def echopad_connected():
    """C'e' un EchoPad su questo PC? Il codice (token) lo crea EchoPad al primo avvio."""
    return bool(token())


def api(path, port=None, timeout=3):
    req = urllib.request.Request(f"http://127.0.0.1:{port or cfg()['port']}{path}", headers={"X-Token": token()})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def server_up(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def server_script():
    """Il file echopad.py da avviare: quello accanto a questo file o quello installato."""
    for p in (os.path.join(HERE, "echopad.py"), os.path.expanduser("~/.local/share/echopad/echopad.py"),
              os.path.join(os.environ.get("LOCALAPPDATA", ""), "EchoPad", "echopad.py")):
        if os.path.exists(p):
            return p
    return None


def detached(cmd, env=None, cwd=None):
    extra = {"creationflags": 0x00000008 | 0x00000200} if WINDOWS else {"start_new_session": True}
    return subprocess.Popen(cmd, env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, **extra)


def start_server():
    script = server_script()
    if not script:
        return False
    try:
        open(QUIET_FILE, "w").close()
    except OSError:
        pass
    py = sys.executable
    if WINDOWS and py.lower().endswith("python.exe") and os.path.exists(py[:-10] + "pythonw.exe"):
        py = py[:-10] + "pythonw.exe"                       # niente finestra nera
    detached([py, script], env=dict(os.environ, ECHOPAD_NO_OPEN="1"), cwd=os.path.dirname(script))
    port = cfg()["port"]
    for _ in range(60):
        if server_up(port):
            return True
        time.sleep(0.25)
    return False


# ---------------------------------------------------------------------------
# Avvisi sul desktop
# ---------------------------------------------------------------------------
def notify(title, body):
    """Linux: notify-send (come app "EchoPad", che il pannello non raccoglie). Windows: una notifica di Windows."""
    try:
        if WINDOWS:
            ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
                  "$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent(1);"
                  "$t = $x.GetElementsByTagName('text');"
                  "$t.Item(0).AppendChild($x.CreateTextNode($env:EP_T)) > $null;"
                  "$t.Item(1).AppendChild($x.CreateTextNode($env:EP_B)) > $null;"
                  "$n = [Windows.UI.Notifications.ToastNotification]::new($x);"
                  "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
                  "'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe').Show($n)")
            subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                             env=dict(os.environ, EP_T=title, EP_B=body), creationflags=0x08000000)
        else:
            subprocess.Popen(["notify-send", "-a", "EchoPad", "-i", ICON, title, body],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def background():
    """Controllo in sottofondo: ogni 5 s chiede lo stato a EchoPad. Niente avvisi nel primo minuto e per 90 s
    dopo un riavvio voluto. Quando questo file cambia riparte con quello nuovo."""
    started, mtime = time.time(), os.path.getmtime(SELF)
    alerted, down, echo_seen = {}, 0, False

    def alert(key, bad, title_bad, body_bad, title_ok, body_ok):
        try:
            planned = time.time() - os.path.getmtime(QUIET_FILE) < 90
        except OSError:
            planned = False
        was = alerted.get(key, False)
        if bad and not was and time.time() - started > 60 and not planned:
            notify(title_bad, body_bad)
            alerted[key] = True
        elif not bad and was:
            notify(title_ok, body_ok)
            alerted[key] = False

    while True:
        time.sleep(5)
        try:
            if os.path.getmtime(SELF) != mtime:
                os.execv(sys.executable, [sys.executable, SELF, "--background"])
        except OSError:
            pass
        if not echopad_connected():
            continue
        try:
            s = api("/api/control/state?bg=1")
        except Exception:
            s = None
        down = down + 1 if s is None else 0
        alert("server", down >= 2, "EchoPad stopped", "The panel can't reach your PC. Open EchoPad Control to start it again.",
              "EchoPad is running again", "The panel is back.")
        if not s:
            continue
        e = s.get("assistant")
        if e:
            alert("echo", not e["active"], "Echo stopped", "The voice assistant isn't running.",
                  "Echo is running again", "\"Hey Echo\" works again.")
            silent = e["active"] and e["ago"] is not None and e["ago"] >= 120
            alert("answers", silent, "Echo isn't answering", "It has been silent for 2 minutes. Try Restart in EchoPad Control.",
                  "Echo answers again", "Everything is back to normal.")
        echo_dev = next((c for c in s.get("clients") or [] if c.get("echo")), None)
        if echo_dev or echo_seen:
            echo_seen = True
            gone = echo_dev is None or echo_dev.get("ago", 999) > 60
            alert("echo_show", gone, "The Echo Show is disconnected", "It hasn't opened the panel for a minute.",
                  "The Echo Show is back", "It's showing the panel again.")


# ---------------------------------------------------------------------------
# La finestra
# ---------------------------------------------------------------------------
def _edge():
    for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", "")):
        p = os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")
        if base and os.path.exists(p):
            return p
    return None


def _focus_windows():
    """Windows: c'e' gia' una finestra "EchoPad Control"? La porta davanti."""
    import ctypes
    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, TITLE)
    if not hwnd:
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    user32.SetForegroundWindow(hwnd)
    return True


def window_gtk(url, on_close=None):
    """Linux: una finestra con WebKit. Una sola: aprirla di nuovo porta davanti quella aperta. False se manca WebKit."""
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        gi.require_version("WebKit2", "4.1")
        from gi.repository import Gdk, Gtk, WebKit2
    except (ImportError, ValueError):
        return False
    app = Gtk.Application(application_id="io.github.czmblu.EchoPadControl" + (".Test" if os.environ.get("ECHOPAD_HOME") else ""))

    def activate(a):
        wins = a.get_windows()
        if wins:
            wins[0].present()
            return
        w = Gtk.ApplicationWindow(application=a, title=TITLE)
        w.set_default_size(1060, 820)
        if os.path.exists(ICON):
            w.set_icon_from_file(ICON)
        web = WebKit2.WebView()
        web.set_background_color(Gdk.RGBA(0.027, 0.043, 0.063, 1))
        # i link esterni (How to install) nel browser vero, non qui dentro
        def policy(view, decision, kind):
            if kind == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
                uri = decision.get_navigation_action().get_request().get_uri()
                subprocess.Popen(["xdg-open", uri])
                decision.ignore()
                return True
            return False
        web.connect("decide-policy", policy)
        web.load_uri(url)
        w.add(web)
        w.show_all()
    app.connect("activate", activate)
    import signal
    from gi.repository import GLib
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda *_: app.quit() or False)
    GLib.set_prgname("echopad-control")
    app.run([sys.argv[0]])
    return True


def open_window(url, wait):
    """Apre la finestra. wait = resta qui finche' la finestra e' aperta (serve alla demo, che poi si ferma)."""
    if WINDOWS:
        if _focus_windows():
            return
        edge = _edge()
        if edge:
            prof = os.path.join(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()), "EchoPad", "control-window")
            p = subprocess.Popen([edge, f"--app={url}", f"--user-data-dir={prof}", "--window-size=1060,820",
                                  "--no-first-run", "--no-default-browser-check", "--disable-features=Translate"])
            if wait:
                p.wait()
                while _focus_windows_exists():
                    time.sleep(2)
            return
    elif window_gtk(url):
        return
    import webbrowser
    webbrowser.open(url)
    if wait:
        print("EchoPad Control is open in your browser. Close this window (or press Ctrl+C) to stop the virtual EchoPad.")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass


def _focus_windows_exists():
    import ctypes
    return bool(ctypes.windll.user32.FindWindowW(None, TITLE))


def _ver(v):
    try:
        return tuple(int(x) for x in str(v).lstrip("v").split(".")[:3])
    except ValueError:
        return (0,)


def _get(url, limit, accept=None):
    req = urllib.request.Request(url, headers={"User-Agent": "EchoPad-Control-updater/" + VERSION,
                                               **({"Accept": accept} if accept else {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("download too big")
    return data


def control_only_update():
    """Pacchetto "solo EchoPad Control": scarica l'ultima release se e' piu' nuova, controlla la somma SHA-256
    e sostituisce i suoi tre file (poi il controllo del file fa ripartire EchoPad Control). Ritorna un messaggio."""
    import hashlib
    import tarfile
    import py_compile
    d = json.loads(_get(UPDATE_URL, 2_000_000, "application/vnd.github+json"))
    if d.get("draft") or d.get("prerelease"):
        return None
    ver = str(d.get("tag_name", "")).lstrip("v")
    if _ver(ver) <= _ver(VERSION):
        return None
    name = f"echopad-control-{ver}.tar.gz"
    assets = {a.get("name"): a.get("browser_download_url") for a in d.get("assets") or []}
    if not assets.get(name) or not assets.get("SHA256SUMS.txt"):
        return None
    data = _get(assets[name], 50_000_000)
    sums = _get(assets["SHA256SUMS.txt"], 100_000).decode(errors="replace")
    want = next((ln.split()[0] for ln in sums.splitlines() if ln.split()[-1:] == [name]), None)
    if not want or hashlib.sha256(data).hexdigest() != want.lower():
        raise ValueError("the download doesn't match its checksum")
    tmp = tempfile.mkdtemp(prefix="echopad-control-update-")
    try:
        arc = os.path.join(tmp, name)
        with open(arc, "wb") as f:
            f.write(data)
        with tarfile.open(arc) as t:
            for m in t.getmembers():
                if m.name.startswith(("/", "..")) or ".." in m.name.split("/") or not (m.isfile() or m.isdir()):
                    raise ValueError("unexpected file in the download")
            t.extractall(tmp)
        root = os.path.join(tmp, f"echopad-control-{ver}")
        for base, _, names in os.walk(root):            # tutto il Python nuovo deve compilare
            for n in names:
                if n.endswith(".py"):
                    py_compile.compile(os.path.join(base, n), doraise=True, cfile=os.path.join(tmp, "x.pyc"))
        # il motore della demo (pacchetto echopadlib/): cartella nuova accanto, poi lo scambio
        cur, new, old = (os.path.join(CONTROL_ONLY_DIR, n) for n in ("echopadlib", "echopadlib.new", "echopadlib.old"))
        shutil.rmtree(new, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)
        shutil.copytree(os.path.join(root, "echopadlib"), new, ignore=shutil.ignore_patterns("__pycache__"))
        if os.path.isdir(cur):
            os.replace(cur, old)
        os.replace(new, cur)
        shutil.rmtree(old, ignore_errors=True)
        for f in ("echopad-demo.py", "echopad.svg", "echopad-control.py"):   # Control per ultimo
            src, dst = os.path.join(root, f), os.path.join(CONTROL_ONLY_DIR, f)
            shutil.copyfile(src, dst + ".new")
            shutil.copymode(src, dst + ".new")
            os.replace(dst + ".new", dst)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return ver


def demo_script():
    """Il motore dell'EchoPad virtuale: echopad-demo.py (pacchetto solo Control, con echopadlib/ accanto) o un
    echopad.py vicino."""
    for p in (os.path.join(HERE, "echopad-demo.py"), os.path.join(HERE, "echopad.py"),
              os.path.expanduser("~/.local/share/echopad/echopad.py")):
        if os.path.exists(p):
            return p
    return None


def free_port(start=8799):
    for port in range(start, start + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return None


class Demo:
    """EchoPad virtuale: parte quando serve, si ferma chiudendo la finestra o EchoPad Control."""

    def __init__(self):
        self.proc = self.home = self.url = None
        atexit.register(self.stop)

    def start(self, control_only=False):
        if self.proc and self.proc.poll() is None:
            return self.url
        script, port = demo_script(), free_port()
        if not script or not port:
            return None
        self.home = tempfile.mkdtemp(prefix="echopad-demo-")
        env = dict(os.environ, ECHOPAD_DEMO="1", ECHOPAD_HOME=self.home, ECHOPAD_PORT=str(port), ECHOPAD_NO_OPEN="1",
                   ECHOPAD_DEMO_PARENT=str(os.getpid()),      # la demo si chiude da sola se questa app sparisce
                   ECHOPAD_CONTROL_ONLY="1" if control_only else "")
        self.proc = subprocess.Popen([sys.executable, script], env=env, start_new_session=True,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        for _ in range(50):                      # aspetta che risponda (al massimo 10 s)
            tok = os.path.join(self.home, "token")
            with socket.socket() as s:
                if os.path.exists(tok) and s.connect_ex(("127.0.0.1", port)) == 0:
                    self.url = f"http://127.0.0.1:{port}/?k={open(tok).read().strip()}"
                    return self.url
            if self.proc.poll() is not None:
                break
            time.sleep(0.2)
        self.stop()
        return None

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = self.url = None
        if self.home:
            shutil.rmtree(self.home, ignore_errors=True)
            self.home = None


def main():
    if "--background" in sys.argv:
        background()
        return
    if echopad_connected():
        port = cfg()["port"]
        if not server_up(port) and not start_server():
            notify("EchoPad didn't start", "Install EchoPad again, or start echopad.py from a terminal to see why.")
            return
        open_window(f"http://127.0.0.1:{port}/control?k={token()}", wait=False)
        return
    # senza EchoPad: l'EchoPad virtuale, finche' la finestra resta aperta
    control_only = os.path.realpath(HERE) == os.path.realpath(CONTROL_ONLY_DIR)
    if control_only and (_read_json(CONTROL_SETTINGS, {}) or {}).get("autoUpdate", True):
        threading.Thread(target=lambda: _quiet_update(), daemon=True).start()
    demo = Demo()
    url = demo.start(control_only)
    if not url:
        print("Couldn't start the virtual EchoPad (echopad-demo.py or echopad.py is missing next to this file).")
        return
    open_window(url.replace("/?k=", "/control?k="), wait=True)
    demo.stop()


def _quiet_update():
    try:
        control_only_update()             # il file cambia: la prossima volta parte la versione nuova
    except Exception:
        pass


if __name__ == "__main__":
    main()
