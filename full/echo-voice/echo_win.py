"""echo_win.py - Echo su Windows (02/12/2026).

Su Linux Echo ascolta il microfono con parec e suona con paplay (PipeWire). Su Windows non ci sono:
qui il microfono e l'uscita passano da sounddevice (PortAudio, pip install sounddevice soundfile), e i dati
del sistema (uso della CPU, RAM, accensione) dalle librerie di Windows con ctypes.
Si importa solo su Windows (echo_config.WINDOWS).
"""
import ctypes
import io
import os
import queue
import threading
import time
from ctypes import wintypes

import numpy as np

try:
    import sounddevice as sd
except (ImportError, OSError):            # OSError: PortAudio mancante
    sd = None
try:
    import soundfile as sf
except (ImportError, OSError):
    sf = None

# Echo gira con pythonw (senza console): ogni programma a riga di comando che avvia (nvidia-smi, tasklist, ping,
# adb...) aprirebbe una finestra nera. Se chi chiama non sceglie, nessuna finestra (come in EchoPad, 06/12/2026).
import subprocess  # noqa: E402
_popen_init = subprocess.Popen.__init__


def _popen_no_window(self, *args, **kw):
    if not kw.get("creationflags"):
        kw["creationflags"] = 0x08000000
    _popen_init(self, *args, **kw)


subprocess.Popen.__init__ = _popen_no_window

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.GetTickCount64.restype = ctypes.c_ulonglong

# fra le "API" audio di Windows si preferisce DirectSound: nomi interi (MME li taglia a 31 lettere) e converte
# da solo la frequenza (WASAPI condiviso vuole quella del dispositivo, di solito 48 kHz)
_HOSTAPI_ORDER = ("Windows DirectSound", "MME", "Windows WASAPI")
# parole che nel nome di un'uscita vogliono dire "cuffie" (Windows le chiama cosi' nella lingua del sistema)
HEADPHONE_WORDS = ("headphone", "headset", "earphone", "earbud", "airpods", "cuffie", "auricolar", "casque",
                   "kopfh", "auriculares", "fones", "koptelefoon", "hands-free", "handsfree")


def _devices(kind):
    """[(indice, nome, host)] dei dispositivi d'ingresso ("in") o d'uscita ("out"), nell'ordine preferito."""
    if sd is None:
        return []
    apis = sd.query_hostapis()
    out = []
    for d in sd.query_devices():
        if d["max_input_channels" if kind == "in" else "max_output_channels"] < 1:
            continue
        host = apis[d["hostapi"]]["name"]
        if host not in _HOSTAPI_ORDER or d["name"].startswith(("Microsoft Sound Mapper", "Driver primario",
                                                                 "Driver audio principale", "Primary Sound")):
            continue
        out.append((d["index"], d["name"], host))
    out.sort(key=lambda x: _HOSTAPI_ORDER.index(x[2]))
    return out


def find_device(kind, hint):
    """Il dispositivo il cui nome contiene `hint` (None = quello predefinito di Windows)."""
    if not hint:
        return None
    for idx, name, _ in _devices(kind):
        if hint.lower() in name.lower():
            return idx
    return None


def device_name(idx, kind="in"):
    if sd is None:
        return "?"
    try:
        return sd.query_devices(idx if idx is not None else sd.default.device[0 if kind == "in" else 1])["name"]
    except Exception:
        return "?"


def refresh():
    """PortAudio legge l'elenco dei dispositivi solo all'avvio: per vedere un microfono attaccato dopo va
    riavviato (solo a stream chiusi)."""
    try:
        sd._terminate()
        sd._initialize()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Microfono
# ---------------------------------------------------------------------------
class Mic:
    """Come Mic di echo_voice.py (frame(), flush(), device), ma con sounddevice. Se il microfono si stacca
    (niente audio per 3 s) o se compare quello giusto dopo essere partiti col predefinito, si ricollega."""

    def __init__(self, rate, chunk, hint, log):
        if sd is None:
            raise RuntimeError("sounddevice is missing: pip install sounddevice")
        self.rate, self.chunk, self.hint, self.log = rate, chunk, hint, log
        self.q = queue.Queue(maxsize=400)
        self.lock = threading.Lock()
        self.stream = None
        self.device = None
        self.last = time.monotonic()
        self._start()
        threading.Thread(target=self._watch, daemon=True).start()

    def _callback(self, data, frames, t, status):
        self.last = time.monotonic()
        try:
            self.q.put_nowait(np.frombuffer(bytes(data), dtype=np.int16).copy())
        except queue.Full:
            pass

    def _start(self, rescan=False):
        with self.lock:
            if self.stream is not None:
                try:
                    self.stream.close()
                except Exception:
                    pass
                self.stream = None
            if rescan:
                refresh()
            self.device = find_device("in", self.hint)
            try:
                self.stream = sd.RawInputStream(samplerate=self.rate, channels=1, dtype="int16",
                                                blocksize=self.chunk, device=self.device, callback=self._callback)
                self.stream.start()
            except Exception as e:
                self.log("microphone error:", e)
                self.stream = None
            self.last = time.monotonic()
            self.flush()
        self.log("microphone:", device_name(self.device) if self.device is not None
                 else "the default one" + (f" ({self.hint} not found)" if self.hint else "")
                 + ": " + device_name(None))

    def _watch(self):
        checked = time.monotonic()
        while True:
            time.sleep(1)
            now = time.monotonic()
            if now - self.last > 3:
                self.log("the microphone stopped: reconnecting")
                self._start(rescan=True)
                time.sleep(2)
            elif self.hint and self.device is None and now - checked > 15:
                checked = now                      # partito col predefinito: e' arrivato quello giusto?
                with self.lock:
                    if self.stream is not None:
                        self.stream.close()
                        self.stream = None
                    refresh()
                    found = find_device("in", self.hint)
                if found is not None:
                    self.log("the microphone changed: reconnecting")
                self._start()

    def frame(self):
        return self.q.get()

    def flush(self):
        while not self.q.empty():
            try:
                self.q.get_nowait()
            except queue.Empty:
                break


# ---------------------------------------------------------------------------
# Uscita
# ---------------------------------------------------------------------------
def headphones_device(hint):
    """L'uscita delle cuffie: quella col nome che contiene `hint`, oppure ("auto") una che si chiama
    cuffie/headphones/headset. None = nessuna cuffia (in private Echo risponde solo sullo schermo)."""
    outs = _devices("out")
    if hint and hint != "auto":
        return next((i for i, n, _ in outs if hint.lower() in n.lower()), None)
    return next((i for i, n, _ in outs if any(w in n.lower() for w in HEADPHONE_WORDS)), None)


class Playback:
    """Un suono in riproduzione: ha terminate()/kill() come il processo paplay che sostituisce."""

    def __init__(self, data, device):
        self.stop = threading.Event()
        self.data, self.device = data, device

    def terminate(self):
        self.stop.set()

    kill = terminate

    def wait(self, timeout=None):
        x, rate = decode(self.data)
        if x is None:
            return
        if x.ndim == 1:
            x = x[:, None]
        pos, block = 0, 2048
        with sd.OutputStream(samplerate=rate, channels=x.shape[1], dtype="float32", device=self.device) as out:
            end = time.monotonic() + (timeout or 600)
            while pos < len(x) and not self.stop.is_set() and time.monotonic() < end:
                out.write(np.ascontiguousarray(x[pos:pos + block], dtype=np.float32))
                pos += block


def decode(data):
    """(campioni float32, frequenza) di un file WAV o OGG in memoria."""
    if sf is not None:
        try:
            x, rate = sf.read(io.BytesIO(data), dtype="float32", always_2d=False)
            return x, rate
        except Exception:
            pass
    import wave
    try:
        with wave.open(io.BytesIO(data)) as w:
            raw, rate, ch = w.readframes(w.getnframes()), w.getframerate(), w.getnchannels()
        x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
        return (x.reshape(-1, ch) if ch > 1 else x), rate
    except Exception:
        return None, 0


# ---------------------------------------------------------------------------
# Sistema
# ---------------------------------------------------------------------------
def uptime():
    return kernel32.GetTickCount64() / 1000.0


def boot_id():
    """Al posto di /proc/sys/kernel/random/boot_id: l'ora di accensione, al minuto."""
    return time.strftime("%Y%m%d%H%M", time.localtime(round((time.time() - uptime()) / 60) * 60))


def _ft(ft):
    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime


def cpu_times():
    """(inattivo, totale) come le prime colonne di /proc/stat."""
    idle, kern, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user))
    return _ft(idle), _ft(kern) + _ft(user)


class _MEMSTATUS(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def memory():
    """(totale, disponibile) in byte."""
    m = _MEMSTATUS()
    m.dwLength = ctypes.sizeof(m)
    kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullTotalPhys, m.ullAvailPhys


def cpu_name():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
    except OSError:
        return ""


def process_count():
    arr = (wintypes.DWORD * 4096)()
    needed = wintypes.DWORD()
    ctypes.WinDLL("psapi").EnumProcesses(ctypes.byref(arr), ctypes.sizeof(arr), ctypes.byref(needed))
    return needed.value // ctypes.sizeof(wintypes.DWORD)


def os_name():
    import platform
    return f"Windows {platform.release()}"


def cuda_dll_dirs():
    """Le librerie CUDA installate con pip (nvidia-cublas-cu12, nvidia-cudnn-cu12) su Windows stanno in
    site-packages/nvidia/*/bin: vanno aggiunte alle cartelle in cui Windows cerca le DLL."""
    import glob
    import site
    for base in site.getsitepackages():
        for d in glob.glob(os.path.join(base, "nvidia", "*", "bin")):
            try:
                os.add_dll_directory(d)
                os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
            except OSError:
                pass
