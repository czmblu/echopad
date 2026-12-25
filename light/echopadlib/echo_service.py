"""EchoPad: il "servizio" di Echo (02/12/2026).

Linux: e' il servizio utente systemd echo-voice (lo installa full/install.sh): qui si chiede a systemctl.
Windows: non c'e' systemd, quindi lo fa EchoPad stesso: avvia Echo (pythonw del suo venv, senza finestra) quando
parte, lo riavvia se si chiude da solo (come Restart=on-failure) e lo ferma se lo chiedi dall'hub o da Control.
Il pid sta in ~/.cache/echo-voice/echo.pid, l'uscita di Echo in ~/.cache/echo-voice/echo.log (il "giornale"
che EchoPad Control mostra), e il file "stopped" ricorda che l'hai spento tu (non va riacceso da solo).
"""
import os
import subprocess
import threading
import time

from . import config

CACHE = os.path.expanduser("~/.cache/echo-voice")
PID_FILE = os.path.join(CACHE, "echo.pid")
LOG_FILE = os.path.join(CACHE, "echo.log")
STOPPED_FILE = os.path.join(CACHE, "stopped")
LOG_MAX = 2_000_000                      # oltre 2 MB il log vecchio diventa echo.log.1

_svc = {"at": 0.0, "state": "unknown", "started": 0.0, "fails": 0}
_lock = threading.Lock()


def _dir():
    return os.path.normpath(config.ASSISTANT_DIR)


def _pythonw():
    return os.path.join(_dir(), "venv", "Scripts", "pythonw.exe")


def installed():
    """Echo del pacchetto full: su Windows il suo venv, su Linux il servizio systemd."""
    if config.WINDOWS:
        return os.path.isfile(_pythonw()) and os.path.isfile(os.path.join(_dir(), "echo_voice.py"))
    return os.path.isfile(os.path.expanduser("~/.config/systemd/user/echo-voice.service"))


# ---------------------------------------------------------------------------
# Windows
# ---------------------------------------------------------------------------
def _pid():
    try:
        return int(open(PID_FILE).read().strip())
    except (OSError, ValueError):
        return None


def _alive(pid):
    if not pid:
        return False
    path = (config.winsys.process_path(pid) or "").lower()
    return path.endswith(("pythonw.exe", "python.exe")) and os.path.normcase(_dir()) in os.path.normcase(path)


def _win_start():
    os.makedirs(CACHE, exist_ok=True)
    try:
        os.remove(STOPPED_FILE)
    except OSError:
        pass
    if _alive(_pid()):
        return
    try:
        if os.path.getsize(LOG_FILE) > LOG_MAX:
            os.replace(LOG_FILE, LOG_FILE + ".1")
    except OSError:
        pass
    log = open(LOG_FILE, "a", encoding="utf-8")
    # HF_HUB_DISABLE_SYMLINKS_WARNING: Windows senza "modalita' sviluppatore" non fa symlink, e Hugging Face lo
    # ripeteva nel log a ogni avvio (funziona lo stesso)
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", HF_HUB_DISABLE_SYMLINKS_WARNING="1")
    p = subprocess.Popen([_pythonw(), "-u", os.path.join(_dir(), "echo_voice.py")],
                         cwd=_dir(), stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                         env=env, creationflags=0x08000000 | 0x00000200)   # nessuna finestra, gruppo a parte
    log.close()
    with open(PID_FILE, "w") as f:
        f.write(str(p.pid))
    _svc["started"] = time.time()


def _win_stop(remember=True):
    if remember:
        os.makedirs(CACHE, exist_ok=True)
        open(STOPPED_FILE, "w").close()
    pid = _pid()
    if _alive(pid):
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=0x08000000)


def supervise():
    """Windows: Echo acceso finche' non lo spegni tu. Se si chiude da solo riparte dopo 5 s (dopo 30 s se
    continua a chiudersi appena partito: un errore vero, il log lo dice)."""
    if not (config.WINDOWS and config.HAS_ASSISTANT and installed()):
        return
    while True:
        if not os.path.exists(STOPPED_FILE) and not _alive(_pid()):
            quick = time.time() - _svc["started"] < 60
            _svc["fails"] = _svc["fails"] + 1 if quick else 0
            time.sleep(30 if _svc["fails"] >= 3 else 5 if _svc["started"] else 0)
            if not os.path.exists(STOPPED_FILE) and not _alive(_pid()):
                with _lock:
                    _win_start()
        time.sleep(3)


# ---------------------------------------------------------------------------
# Comune
# ---------------------------------------------------------------------------
def status(fresh=False):
    """active, activating, inactive, failed, unknown (come systemctl is-active)."""
    now = time.monotonic()
    if fresh or now - _svc["at"] > 1.5:
        if config.WINDOWS:
            if not installed():
                out = "unknown"
            elif _alive(_pid()):
                out = "activating" if time.time() - _svc["started"] < 3 else "active"
            else:
                out = "inactive" if os.path.exists(STOPPED_FILE) else "failed"
        else:
            try:
                out = subprocess.run(["systemctl", "--user", "is-active", "echo-voice"],
                                     capture_output=True, text=True, timeout=3).stdout.strip()
            except (OSError, subprocess.TimeoutExpired):
                out = ""
        _svc.update(at=now, state=out or "unknown")
    return _svc["state"]


def _run(*args):
    subprocess.run(["systemctl", "--user", *args, "echo-voice"], stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=90)


def start():
    if config.WINDOWS:
        with _lock:
            _win_start()
    else:
        _run("start")
    _svc["at"] = 0.0


def stop():
    if config.WINDOWS:
        with _lock:
            _win_stop()
    else:
        _run("stop")
    _svc["at"] = 0.0


def restart():
    if config.WINDOWS:
        with _lock:
            _win_stop(remember=False)
            time.sleep(1)
            _win_start()
    else:
        _run("restart")
    _svc["at"] = 0.0


def started_at():
    """Da quando Echo e' acceso (time.time()), None se non si sa."""
    if config.WINDOWS:
        return _svc["started"] or None
    try:
        out = subprocess.run(["systemctl", "--user", "show", "echo-voice", "-p", "ActiveEnterTimestampMonotonic",
                              "--value"], capture_output=True, text=True, timeout=3).stdout.strip()
        mono = int(out) / 1e6
        return time.time() - (time.monotonic() - mono) if mono else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def tail_log(callback):
    """Windows: le righe nuove del log di Echo, una per volta, a callback (come journalctl -f)."""
    pos = None
    while True:
        try:
            size = os.path.getsize(LOG_FILE)
            if pos is None:
                pos = max(0, size - 2000)          # all'inizio solo le ultime righe
            if size < pos:
                pos = 0                            # log ricominciato
            if size > pos:
                with open(LOG_FILE, encoding="utf-8", errors="replace") as f:
                    f.seek(pos)
                    data = f.read()
                    pos = f.tell()
                for line in data.splitlines():
                    callback(line)
        except OSError:
            pass
        time.sleep(1)
