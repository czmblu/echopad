"""EchoPad su Windows (03/12/2026): volume per app e volume generale, con Core Audio.

Come il mixer del volume di Windows: ogni programma che suona ha una "sessione audio" con il suo volume e il suo
muto (ISimpleAudioVolume), e l'uscita ha il volume generale (IAudioEndpointVolume). Su Linux le stesse cose le fa
PipeWire (pactl, wpctl). Qui si parla a Windows direttamente con ctypes (interfacce COM): niente da installare.
Si importa solo su Windows (config.WINDOWS).
"""
import ctypes
import os
import time
from ctypes import wintypes

from . import config

ole32 = ctypes.WinDLL("ole32")
ole32.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                   ctypes.POINTER(ctypes.c_void_p)]
_HR = ctypes.HRESULT


class GUID(ctypes.Structure):
    _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

    def __init__(self, text):
        h = text.strip("{}").replace("-", "")
        super().__init__(int(h[0:8], 16), int(h[8:12], 16), int(h[12:16], 16),
                         (ctypes.c_ubyte * 8)(*bytes.fromhex(h[16:])))


CLSID_MMDeviceEnumerator = GUID("BCDE0395-E52F-467C-8E3D-C4579291692E")
IID_IMMDeviceEnumerator = GUID("A95664D2-9614-4F35-A746-DE8DB63617E6")
IID_IAudioSessionManager2 = GUID("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")
IID_IAudioSessionControl2 = GUID("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D")
IID_ISimpleAudioVolume = GUID("87CE5498-68D6-44E5-9215-6DA47EF883D8")
IID_IAudioEndpointVolume = GUID("5CDF2C82-841E-4546-9722-0CF74078229A")
CLSCTX_ALL = 23
E_RENDER, E_MULTIMEDIA, DEVICE_STATE_ACTIVE = 0, 1, 1


def _fn(ptr, index, *argtypes):
    """Il metodo numero `index` della tabella dell'interfaccia COM `ptr` (0-2 sono QueryInterface, AddRef, Release)."""
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    proto = ctypes.WINFUNCTYPE(_HR, ctypes.c_void_p, *argtypes)(vtbl[index])
    return lambda *a: proto(ptr, *a)


def _release(ptr):
    if ptr:
        _fn(ptr, 2)()


def _qi(ptr, iid):
    """L'interfaccia `iid` dello stesso oggetto, None se non ce l'ha (es. la sessione dei suoni di sistema)."""
    out = ctypes.c_void_p()
    try:
        _fn(ptr, 0, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(iid), ctypes.byref(out))
    except OSError:
        return None
    return out.value


class _Com:
    """Inizializza COM nel thread che chiama (ogni richiesta di EchoPad arriva in un thread suo) e libera tutto."""

    def __enter__(self):
        # COINIT_APARTMENTTHREADED (2), come pycaw; 1 = gia' inizializzato in questo thread
        self.init = ole32.CoInitializeEx(None, 2) in (0, 1)
        self.held = []
        enum = ctypes.c_void_p()
        ole32.CoCreateInstance(ctypes.byref(CLSID_MMDeviceEnumerator), None, CLSCTX_ALL,
                               ctypes.byref(IID_IMMDeviceEnumerator), ctypes.byref(enum))
        if not enum.value:
            raise RuntimeError("Windows audio isn't available")
        self.enum = self.keep(enum.value)
        return self

    def keep(self, ptr):
        if ptr:
            self.held.append(ptr)
        return ptr

    def __exit__(self, *exc):
        for p in reversed(self.held):
            try:
                _release(p)
            except OSError:
                pass
        if self.init:
            ole32.CoUninitialize()

    def activate(self, device, iid):
        out = ctypes.c_void_p()
        _fn(device, 3, ctypes.POINTER(GUID), wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
            ctypes.byref(iid), CLSCTX_ALL, None, ctypes.byref(out))
        return self.keep(out.value)

    def default_output(self):
        dev = ctypes.c_void_p()
        _fn(self.enum, 4, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(
            E_RENDER, E_MULTIMEDIA, ctypes.byref(dev))
        return self.keep(dev.value)

    def outputs(self):
        """Tutte le uscite attive: un'app puo' suonare su un'uscita che non e' la predefinita."""
        coll = ctypes.c_void_p()
        _fn(self.enum, 3, ctypes.c_int, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))(
            E_RENDER, DEVICE_STATE_ACTIVE, ctypes.byref(coll))
        if not self.keep(coll.value):
            return []
        n = ctypes.c_uint()
        _fn(coll.value, 3, ctypes.POINTER(ctypes.c_uint))(ctypes.byref(n))
        devs = []
        for i in range(n.value):
            d = ctypes.c_void_p()
            _fn(coll.value, 4, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p))(i, ctypes.byref(d))
            devs.append(self.keep(d.value))
        return [d for d in devs if d]

    def sessions(self):
        """[(pid, ISimpleAudioVolume)] di tutte le sessioni audio, su tutte le uscite."""
        out = []
        for dev in self.outputs():
            mgr = self.activate(dev, IID_IAudioSessionManager2)
            if not mgr:
                continue
            en = ctypes.c_void_p()
            _fn(mgr, 5, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(en))
            if not self.keep(en.value):
                continue
            n = ctypes.c_int()
            _fn(en.value, 3, ctypes.POINTER(ctypes.c_int))(ctypes.byref(n))
            for i in range(n.value):
                ctl = ctypes.c_void_p()
                _fn(en.value, 4, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(i, ctypes.byref(ctl))
                if not self.keep(ctl.value):
                    continue
                ctl2 = self.keep(_qi(ctl.value, IID_IAudioSessionControl2))
                if not ctl2:
                    continue
                pid = wintypes.DWORD()
                try:
                    _fn(ctl2, 14, ctypes.POINTER(wintypes.DWORD))(ctypes.byref(pid))
                except OSError:                                   # sessione di piu' processi: niente pid unico
                    continue
                vol = self.keep(_qi(ctl.value, IID_ISimpleAudioVolume)) if pid.value else None   # 0 = suoni di sistema
                if vol:
                    out.append((pid.value, vol))
        return out


def _exe(pid):
    path = config.winsys.process_path(pid) or ""
    base = os.path.basename(path).lower()
    return base[:-4] if base.endswith(".exe") else base


def _get(vol):
    level, mute = ctypes.c_float(), wintypes.BOOL()
    _fn(vol, 4, ctypes.POINTER(ctypes.c_float))(ctypes.byref(level))
    _fn(vol, 6, ctypes.POINTER(wintypes.BOOL))(ctypes.byref(mute))
    return float(level.value), bool(mute.value)


def app_sessions(exes):
    """[(pid, programma, volume 0..1, muto)] delle sessioni audio dei programmi `exes` (nomi senza .exe)."""
    exes = {e.lower() for e in exes}
    with _Com() as com:
        return [(pid, _exe(pid), *_get(vol)) for pid, vol in com.sessions() if _exe(pid) in exes]


def set_app(exes, level=None, mute=None):
    """Cambia volume e/o muto di tutte le sessioni dei programmi `exes`. Quante ne ha cambiate."""
    exes = {e.lower() for e in exes}
    n = 0
    with _Com() as com:
        for pid, vol in com.sessions():
            if _exe(pid) not in exes:
                continue
            if level is not None:
                _fn(vol, 3, ctypes.c_float, ctypes.c_void_p)(max(0.0, min(1.0, level)), None)
            if mute is not None:
                _fn(vol, 5, wintypes.BOOL, ctypes.c_void_p)(bool(mute), None)
            n += 1
    return n


def master():
    """(volume generale 0..1, muto) dell'uscita predefinita."""
    with _Com() as com:
        ep = com.activate(com.default_output(), IID_IAudioEndpointVolume)
        level, mute = ctypes.c_float(), wintypes.BOOL()
        _fn(ep, 9, ctypes.POINTER(ctypes.c_float))(ctypes.byref(level))
        _fn(ep, 15, ctypes.POINTER(wintypes.BOOL))(ctypes.byref(mute))
        return float(level.value), bool(mute.value)


def set_master(level=None, mute=None):
    with _Com() as com:
        ep = com.activate(com.default_output(), IID_IAudioEndpointVolume)
        if level is not None:
            _fn(ep, 7, ctypes.c_float, ctypes.c_void_p)(max(0.0, min(1.0, level)), None)
        if mute is not None:
            _fn(ep, 14, wintypes.BOOL, ctypes.c_void_p)(bool(mute), None)


# ---------------------------------------------------------------------------
# Uscite audio (03/12/2026): elenco con nome, quella predefinita, e il cambio (scheda PC, routine)
# ---------------------------------------------------------------------------
class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                ("val", ctypes.c_void_p), ("pad", ctypes.c_void_p)]


_PKEY_FRIENDLY = _PROPERTYKEY(GUID("A45C254E-DF1C-4EFD-8020-67D146A850E0"), 14)    # "Cuffie (nome del dispositivo)"
_PKEY_ENUMERATOR = _PROPERTYKEY(GUID("A45C254E-DF1C-4EFD-8020-67D146A850E0"), 24)  # "BTHENUM" = Bluetooth
ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
ole32.PropVariantClear.argtypes = [ctypes.c_void_p]
# IPolicyConfig: l'interfaccia (non documentata, la stessa da Windows 7) con cui il pannello Audio di Windows sceglie
# l'uscita predefinita; la usano anche EarTrumpet e SoundSwitch. SetDefaultEndpoint e' il metodo 13.
CLSID_PolicyConfigClient = GUID("870AF99C-171D-4F9E-AF0D-E63DF40C2BC9")
IID_IPolicyConfig = GUID("F8679F50-850A-41CF-9C72-430F290290C8")


def _dev_id(dev):
    p = ctypes.c_void_p()
    _fn(dev, 5, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(p))
    try:
        return ctypes.wstring_at(p.value)
    finally:
        ole32.CoTaskMemFree(p)


def _prop(com, dev, key):
    store = ctypes.c_void_p()
    _fn(dev, 4, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))(0, ctypes.byref(store))      # STGM_READ
    com.keep(store.value)
    pv = _PROPVARIANT()
    try:
        _fn(store.value, 5, ctypes.POINTER(_PROPERTYKEY), ctypes.POINTER(_PROPVARIANT))(ctypes.byref(key), ctypes.byref(pv))
        return ctypes.wstring_at(pv.val) if pv.vt == 31 and pv.val else ""                    # VT_LPWSTR
    except OSError:
        return ""
    finally:
        ole32.PropVariantClear(ctypes.byref(pv))


def outputs():
    """[{"name": id, "desc": nome, "default", "bt"}] come pc.audio_sinks() su Linux."""
    with _Com() as com:
        default = _dev_id(com.default_output())
        out = []
        for dev in com.outputs():
            did = _dev_id(dev)
            out.append({"name": did, "desc": _prop(com, dev, _PKEY_FRIENDLY) or did, "default": did == default,
                        "bt": _prop(com, dev, _PKEY_ENUMERATOR).upper() == "BTHENUM"})
        return out


def set_default_output(device_id):
    """Uscita predefinita per tutti gli usi (console, multimediale, comunicazioni): le app che seguono la
    predefinita (quasi tutte) ci passano da sole."""
    with _Com() as com:
        pc = ctypes.c_void_p()
        ole32.CoCreateInstance(ctypes.byref(CLSID_PolicyConfigClient), None, CLSCTX_ALL,
                               ctypes.byref(IID_IPolicyConfig), ctypes.byref(pc))
        if not com.keep(pc.value):
            raise RuntimeError("Windows doesn't let EchoPad change the audio output")
        for role in (0, 1, 2):
            _fn(pc.value, 13, wintypes.LPCWSTR, ctypes.c_int)(device_id, role)


# ---------------------------------------------------------------------------
# Anello della musica (05/12/2026): l'audio che esce dalle casse, catturato in "loopback" (WASAPI), come
# parec -d @DEFAULT_MONITOR@ su Linux: s16le mono alla frequenza chiesta (viz.py vuole 11025 Hz)
# ---------------------------------------------------------------------------
IID_IAudioClient = GUID("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2")
IID_IAudioCaptureClient = GUID("C8ADBD64-E71E-48A0-A4DE-185C395CD317")


class _WAVEFORMATEX(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("wFormatTag", wintypes.WORD), ("nChannels", wintypes.WORD), ("nSamplesPerSec", wintypes.DWORD),
                ("nAvgBytesPerSec", wintypes.DWORD), ("nBlockAlign", wintypes.WORD),
                ("wBitsPerSample", wintypes.WORD), ("cbSize", wintypes.WORD)]


class Loopback:
    """Si usa come il processo parec di viz.py: stdout.read(n), kill(), wait(). Va usato nel thread che l'ha creato."""

    def __init__(self, rate):
        import array
        self._array = array.array
        self.rate = rate
        self.com = _Com().__enter__()
        try:
            self.client = self.com.activate(self.com.default_output(), IID_IAudioClient)
            fmt = ctypes.c_void_p()
            _fn(self.client, 8, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(fmt))          # GetMixFormat
            wf = ctypes.cast(fmt, ctypes.POINTER(_WAVEFORMATEX)).contents
            self.ch, self.src_rate, self.bits, self.align = wf.nChannels, wf.nSamplesPerSec, wf.wBitsPerSample, wf.nBlockAlign
            tag = wf.wFormatTag
            if tag == 0xFFFE:                                  # WAVE_FORMAT_EXTENSIBLE: il tipo vero nel SubFormat
                tag = ctypes.cast(fmt.value + 24, ctypes.POINTER(wintypes.DWORD)).contents.value
            self.is_float = tag == 3
            if not (self.is_float and self.bits == 32) and not (tag == 1 and self.bits == 16):
                ole32.CoTaskMemFree(fmt)
                raise RuntimeError(f"audio format not handled ({tag}, {self.bits} bit)")
            # condiviso, loopback (0x20000), buffer di 1 s
            _fn(self.client, 3, ctypes.c_int, wintypes.DWORD, ctypes.c_longlong, ctypes.c_longlong, ctypes.c_void_p,
                ctypes.c_void_p)(0, 0x00020000, 10_000_000, 0, fmt, None)
            ole32.CoTaskMemFree(fmt)
            cap = ctypes.c_void_p()
            _fn(self.client, 14, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(
                ctypes.byref(IID_IAudioCaptureClient), ctypes.byref(cap))                    # GetService
            self.cap = self.com.keep(cap.value)
            _fn(self.client, 10)()                                                           # Start
        except Exception:
            self.com.__exit__(None, None, None)
            raise
        self.step = self.src_rate / rate               # campioni d'origine per ogni campione in uscita
        self.pend = []                                 # campioni mono d'origine non ancora usati
        self.out = bytearray()
        self.last = time.monotonic()
        self.stdout = self

    def _pull(self):
        """Legge i pacchetti pronti; True se ne ha trovati."""
        got = False
        size = ctypes.c_uint32()
        while True:
            _fn(self.cap, 5, ctypes.POINTER(ctypes.c_uint32))(ctypes.byref(size))           # GetNextPacketSize
            if not size.value:
                return got
            data, frames, flags = ctypes.c_void_p(), ctypes.c_uint32(), wintypes.DWORD()
            _fn(self.cap, 3, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32),
                ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p, ctypes.c_void_p)(
                ctypes.byref(data), ctypes.byref(frames), ctypes.byref(flags), None, None)  # GetBuffer
            n = frames.value
            if flags.value & 2 or not data.value:                                            # SILENT
                self.pend.extend([0.0] * n)
            else:
                raw = self._array("f" if self.is_float else "h", ctypes.string_at(data.value, n * self.align))
                ch, k = self.ch, (1.0 if self.is_float else 1 / 32768)
                self.pend.extend(sum(raw[i * ch:i * ch + ch]) * k / ch for i in range(n))
            _fn(self.cap, 4, ctypes.c_uint32)(n)                                             # ReleaseBuffer
            got = True

    def _resample(self):
        """Media dei campioni d'origine fra un campione in uscita e il successivo (niente fischi da aliasing)."""
        out, pos, pend, step = [], 0.0, self.pend, self.step
        while pos + step <= len(pend):
            a, b = int(pos), int(pos + step)
            seg = pend[a:b] or [0.0]
            out.append(int(max(-1.0, min(1.0, sum(seg) / len(seg))) * 32767))
            pos += step
        del pend[:int(pos)]
        self.out += self._array("h", out).tobytes()

    def read(self, nbytes):
        while len(self.out) < nbytes:
            if self._pull():
                self.last = time.monotonic()
                self._resample()
                continue
            now = time.monotonic()
            idle = now - self.last
            if idle > 0.1:                  # niente suona: Windows non manda pacchetti, si va avanti col silenzio
                self.out += bytes(2 * int(idle * self.rate))
                self.last = now
            time.sleep(0.005)
        data, self.out = bytes(self.out[:nbytes]), self.out[nbytes:]
        return data

    def kill(self):
        if self.com:
            try:
                _fn(self.client, 11)()                                                       # Stop
            except OSError:
                pass
            self.com.__exit__(None, None, None)
            self.com = None

    def wait(self):
        return 0


# il lettore (nome di winmedia.player_name) -> i programmi che ne suonano l'audio
PLAYER_EXES = {"edge": {"msedge"}, "mediaplayer": {"microsoft.media.player"}, "applemusic": {"applemusic", "amplibraryagent"},
               "amazonmusic": {"amazon music"}, "itunes": {"itunes"}}


def player_exes(name):
    return PLAYER_EXES.get(name, {name}) if name else set()
