"""EchoPad Control come pagina web (01/12/2026, prima una finestra GTK che su Windows non si poteva usare).

La pagina /control si apre da questo PC e, dal 12/12/2026, dai telefoni collegati (sempre col codice). Qui c'e' quello che le serve: lo stato
(EchoPad, Echo, dispositivi, ADB, schede), un log degli ultimi 50 messaggi, i comandi scritti a Echo, il
misuratore di "Hey Echo", i riavvii. Gli avvisi sul desktop quando qualcosa si ferma li manda
echopad-control.py --background, che resta acceso anche se EchoPad si ferma.
"""
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from . import adbdev, config, echo_service, info_tab, pairing, speech, tabs

CACHE = os.path.expanduser("~/.cache/echo-voice")
TEXT_CMD = os.path.join(CACHE, "text_cmd.json")
TEXT_RESULT = os.path.join(CACHE, "text_result.json")
RUNTIME = os.environ.get("XDG_RUNTIME_DIR") or ("/tmp" if not config.WINDOWS else os.environ.get("TEMP", "."))
METER_FLAG = os.path.join(RUNTIME, "echo-voice-meter.on")
METER_FILE = os.path.join(RUNTIME, "echo-voice-meter.json")
QUIET_FILE = os.path.join(RUNTIME, "echopad-quiet")
LOG_MAX = 50
# pacchetto "solo EchoPad Control" (la demo la avvia echopad-control.py con ECHOPAD_CONTROL_ONLY=1)
CONTROL_ONLY = os.environ.get("ECHOPAD_CONTROL_ONLY") == "1"
CONTROL_SETTINGS = os.path.expanduser("~/.config/echopad-control/settings.json")

_log = collections.deque(maxlen=LOG_MAX)       # {"t", "who", "text"}
_attempts = collections.deque(maxlen=5)        # ultimi tentativi di "Hey Echo"
_seen = {"at": 0.0, "journal": False, "prev": {}}
_lock = threading.Lock()


def add_log(text, who="●", t=None):
    with _lock:
        _log.append({"t": t or time.strftime("%H:%M:%S"), "who": who, "text": text[:300]})


def run(cmd, timeout=4):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def assistant_state():
    """Echo: servizio acceso, risponde (segno di vita < 30 s), secondi dall'ultimo segno, modalita', microfono."""
    if not config.HAS_ASSISTANT:
        return None
    service = tabs.assistant_service(fresh=True)
    try:
        with open(speech.ASSISTANT_STATE) as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {}
    alive = st.get("alive") or 0
    ago = time.time() - alive if alive else None
    active = service == "active"
    return {"service": service, "active": active, "answers": active and ago is not None and ago < 30,
            "ago": round(ago) if ago is not None else None, "mic": not os.path.exists(speech.ASSISTANT_MIC_OFF),
            "private": bool(st.get("private")), "night": bool(st.get("night")), "quiet": bool(st.get("quiet")),
            "dnd": bool(st.get("dnd"))}


def adb_state():
    ip = config.CFG.get("echo_ip") if config.CFG.get("echo_adb") else None
    if not ip or not shutil.which("adb"):
        return None
    link = adbdev.how(ip)
    return {"ip": ip, "ok": bool(link), "link": link, "new_usb": adbdev.candidates()}


def adb_confirm(serial):
    adbdev.confirm(serial)
    add_log("ADB: the device on the USB cable is the Echo Show")


def _changed(key, value, msg):
    prev = _seen["prev"]
    if key in prev and prev[key] != value and msg:
        add_log(msg)
    prev[key] = value


def state(background=False, local=True):
    """Tutto quello che mostra la pagina; le differenze dall'ultima volta finiscono nel log. background = la chiede
    echopad-control.py --background per gli avvisi: niente log, niente lettura del giornale di Echo."""
    if background:
        return {"version": config.VERSION, "demo": config.DEMO, "assistant": assistant_state(),
                "clients": info_tab.clients_list(), "now": time.time()}
    _seen["at"] = time.time()
    if not _seen["journal"]:
        _seen["journal"] = True
        add_log("EchoPad Control opened")
        start_journal()
    echo = assistant_state()
    clients = info_tab.clients_list()
    adb = adb_state()
    if echo:
        _changed("echo", echo["active"], "Echo " + ("started" if echo["active"] else "stopped"))
        _changed("answers", echo["answers"],
                 None if not echo["active"] else ("Echo answers again" if echo["answers"] else "Echo stopped answering"))
    for c in clients:
        _changed("dev:" + c["ip"], c.get("ago", 99) < 15,
                 f"Device {c['ip']} " + ("connected" if c.get("ago", 99) < 15 else "went quiet"))
    if adb:
        _changed("adb", adb["ok"], "Echo Show ADB " + ("connected" if adb["ok"] else "disconnected"))
    with _lock:
        log, attempts = list(_log), list(_attempts)
    return {"version": config.VERSION, "port": config.PORT, "offline": config.offline(), "demo": config.DEMO,
            "wayland": config.WAYLAND, "windows": config.WINDOWS, "assistant": echo, "clients": clients,
            "adb": adb, "local": local, "modules": tabs.modules_status(), "log": log, "attempts": attempts,
            "journal": config.HAS_ASSISTANT and (echo_service.installed() if config.WINDOWS
                                                  else bool(shutil.which("journalctl"))), "now": time.time(),
            "control_only": CONTROL_ONLY, "autoupdate": autoupdate() if CONTROL_ONLY else None}


def start_journal():
    """Le righe utili del log di Echo (Linux, journalctl); i tentativi di "Hey Echo" anche nell'elenco apposta."""
    if not config.HAS_ASSISTANT or (not config.WINDOWS and not shutil.which("journalctl")):
        return
    skip = re.compile(r"\b(volume \d|almost \(|false alarm|recorded \d|answer started|voice: )|HF_TOKEN|HF Hub")
    wake = re.compile(r"(almost \(|false alarm \(|confirmed)")

    def line_in(line):
        line = line.strip()
        m = re.match(r"^(\d\d:\d\d:\d\d)\s+(.*)", line)          # le righe di Echo hanno gia' la loro ora
        ts, line = (m.group(1), m.group(2)) if m else (None, line)
        if not line or line.startswith(("Started ", "Stopping ", "Stopped ")):
            return
        if wake.search(line):
            with _lock:
                _attempts.append(f"{ts or ''} {line}"[:160])
        if not skip.search(line):
            add_log(line, "Echo", ts)

    if config.WINDOWS:                   # Windows: il log che scrive Echo avviato da EchoPad (echo_service.py)
        threading.Thread(target=echo_service.tail_log, args=(line_in,), daemon=True).start()
        return

    def reader():
        try:
            proc = subprocess.Popen(["journalctl", "--user", "-u", "echo-voice", "-f", "-n", "8", "-o", "cat"],
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        except OSError:
            return
        for line in proc.stdout:
            line_in(line)
    threading.Thread(target=reader, daemon=True).start()


def meter():
    """Misuratore di "Hey Echo": Echo scrive i suoi numeri solo mentre questo file viene toccato."""
    try:
        with open(METER_FLAG, "a"):
            os.utime(METER_FLAG, None)
        with open(METER_FILE) as f:
            m = json.load(f)
        return m if time.time() - m.get("t", 0) < 2 else None
    except (OSError, ValueError):
        return None


def say(text):
    """Un comando scritto a Echo, come se fosse detto a voce. Restituisce l'id per leggere la risposta."""
    text = (text or "").strip()[:300]
    if not text:
        raise ValueError("Empty command")
    st = assistant_state()
    if not st or not st["active"]:
        raise RuntimeError("Echo isn't running")
    cid = int(time.time() * 1000)
    os.makedirs(CACHE, exist_ok=True)
    tmp = TEXT_CMD + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"id": cid, "text": text, "t": time.time()}, f)
    os.replace(tmp, TEXT_CMD)
    add_log("You: " + text, "▸")
    return cid


def reply(cid):
    try:
        with open(TEXT_RESULT) as f:
            res = json.load(f)
    except (OSError, ValueError):
        return None
    hit = next((r for r in [res] + (res.get("recent") or []) if r.get("id") == cid), None)
    return hit.get("text") or "(no answer)" if hit else None


def quiet():
    """Riavvio voluto: per 90 s echopad-control.py --background non manda avvisi."""
    try:
        open(QUIET_FILE, "w").close()
    except OSError:
        pass


def restart_echo():
    if not config.HAS_ASSISTANT:
        raise RuntimeError("Echo isn't installed on this PC")
    quiet()
    threading.Thread(target=echo_service.restart, daemon=True).start()
    add_log("Restarting Echo")


def adb_reconnect():
    ip = config.CFG.get("echo_ip")
    if not ip or not shutil.which("adb"):
        raise RuntimeError("No Echo Show over ADB")
    if adbdev.usb_serial():
        out = "connected by USB cable"
    else:
        out = run(["adb", "connect", f"{ip}:{adbdev.PORT}"], timeout=8) or "no answer"
    add_log("ADB: " + out)
    return out


def restart_server():
    """EchoPad riparte da solo (stesso processo, codice riletto): la pagina si ricollega da sola."""
    quiet()
    add_log("Restarting EchoPad")
    script = os.path.join(config.APP_DIR, "echopad.py")
    threading.Timer(0.8, lambda: os.execv(sys.executable, [sys.executable, script])).start()


def autoupdate():
    try:
        with open(CONTROL_SETTINGS) as f:
            return bool(json.load(f).get("autoUpdate", True))
    except (OSError, ValueError):
        return True


def set_autoupdate(on):
    os.makedirs(os.path.dirname(CONTROL_SETTINGS), exist_ok=True)
    with open(CONTROL_SETTINGS, "w") as f:
        json.dump({"autoUpdate": bool(on)}, f)


def pair(where="home", page="panel"):
    return pairing.pair_info(where, page)
