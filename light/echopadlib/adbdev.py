"""Quale collegamento ADB usare per il dispositivo dell'Echo (19/12/2026): il cavo USB quando c'e', la rete
(indirizzo:5555) come riserva. Sul cavo il dispositivo si riconosce dal numero di serie, che EchoPad si ricorda
la prima volta che lo raggiunge in rete, oppure quando lo si conferma in EchoPad Control (19/12/2026: prima, se non
lo conosceva e sul cavo c'era un solo dispositivo, prendeva quello, anche se era il telefono di qualcuno)."""
import os
import shutil
import subprocess
import threading
import time

from . import config

PORT = 5555
SERIAL_FILE = os.path.join(config.CACHE_DIR, "echo_serial")
_lock = threading.Lock()
_seen = {"at": 0.0, "list": []}          # ultima lettura di "adb devices" (al massimo una ogni 3 s)


def _devices():
    with _lock:
        if time.time() - _seen["at"] < 3:
            return _seen["list"]
        out = config.run(["adb", "devices"], timeout=5) or ""
        _seen["list"] = [l.split("\t") for l in out.splitlines()[1:] if "\t" in l]
        _seen["at"] = time.time()
        return _seen["list"]


def _known_serial():
    try:
        with open(SERIAL_FILE) as f:
            return f.read().strip()
    except OSError:
        return ""


def _remember(target):
    """Dopo un collegamento in rete riuscito: il numero di serie, per riconoscerlo poi sul cavo."""
    if _known_serial():
        return
    s = config.run(["adb", "-s", target, "shell", "getprop", "ro.serialno"], timeout=5) or ""
    s = s.strip()
    if s and s.replace("-", "").replace("_", "").isalnum():
        os.makedirs(config.CACHE_DIR, exist_ok=True)
        with open(SERIAL_FILE, "w") as f:
            f.write(s)


def usb_serial():
    """Il dispositivo sul cavo, se c'e' e risponde; "" altrimenti."""
    if not shutil.which("adb"):
        return ""
    # in rete i nomi sono "ip:porta" o, col "Wireless debugging" di Android 11+, "adb-<serie>-<codice>._adb-tls-connect._tcp"
    usb = [d for d in _devices() if ":" not in d[0] and "._adb-tls" not in d[0] and not d[0].startswith("emulator-")]
    known = _known_serial()
    for serial, state in usb:
        if known and serial == known:
            return serial if state == "device" else ""
    return ""


_models = {}


def candidates():
    """Dispositivi sul cavo da confermare in Control (solo se EchoPad non sa ancora qual e' il suo)."""
    if _known_serial() or not shutil.which("adb"):
        return []
    out = []
    for d in _devices():
        serial, state = d[0], d[1]
        if ":" in serial or "._adb-tls" in serial or serial.startswith("emulator-") or state != "device":
            continue
        if serial not in _models:
            m = (config.run(["adb", "-s", serial, "shell", "getprop", "ro.product.model"], timeout=5) or "").strip()
            _models[serial] = m.replace("_", " ").strip() or "Android device"
        out.append({"serial": serial, "model": _models[serial]})
    return out


def confirm(serial):
    """Control: "si', questo sul cavo e' il dispositivo dell'Echo"."""
    if not any(c["serial"] == serial for c in candidates()):
        raise ValueError("That device isn't on the cable any more")
    os.makedirs(config.CACHE_DIR, exist_ok=True)
    with open(SERIAL_FILE, "w") as f:
        f.write(serial)
    _seen["at"] = 0


def target(ip):
    """Il -s da dare ad adb: il cavo se c'e', altrimenti ip:5555 (dopo "adb connect"). "" se non c'e' niente."""
    s = usb_serial()
    if s:
        return s
    if not ip:
        return ""
    t = f"{ip}:{PORT}"
    if not any(d[0] == t and d[1] == "device" for d in _devices()):
        config.run(["adb", "connect", t], timeout=6)
        _seen["at"] = 0
        if any(d[0] == t and d[1] == "device" for d in _devices()):
            threading.Thread(target=_remember, args=(t,), daemon=True).start()
    elif not _known_serial():
        threading.Thread(target=_remember, args=(t,), daemon=True).start()
    return t


def run(ip, *args, timeout=8):
    """adb -s <target> args...; CompletedProcess o None se il dispositivo non c'e'."""
    t = target(ip)
    if not t:
        return None
    try:
        return subprocess.run(["adb", "-s", t, *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None


def how(ip):
    """"usb", "wifi" o "" (per la pagina di Control e la scheda Info)."""
    if usb_serial():
        return "usb"
    t = f"{ip}:{PORT}" if ip else ""
    return "wifi" if t and any(d[0] == t and d[1] == "device" for d in _devices()) else ""
