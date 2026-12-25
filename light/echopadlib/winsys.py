"""EchoPad: Windows (01/12/2026). Quello che su Linux si legge da /proc o si chiede a programmi del sistema
(loginctl, systemctl, wmctrl, xdotool...), su Windows si chiede direttamente alle librerie di Windows con ctypes:
niente da installare. Si importa solo su Windows (config.WINDOWS)."""
import ctypes
import os
import subprocess
from ctypes import wintypes

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
powrprof = ctypes.WinDLL("powrprof", use_last_error=True)


def _ft(ft):
    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime          # FILETIME -> unita' da 100 ns


# ---------------------------------------------------------------------------
# CPU, memoria, tempo di accensione
# ---------------------------------------------------------------------------
def cpu_times():
    """(inattivo, totale) in unita' da 100 ns: l'uso della CPU e' la differenza fra due letture."""
    idle, kern, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    if not kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user)):
        return None
    return _ft(idle), _ft(kern) + _ft(user)                      # il tempo "kernel" comprende quello inattivo


class _MEMSTATUS(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def memory():
    """Come /proc/meminfo, in byte: MemTotal, MemAvailable, SwapTotal, SwapFree (file di paging)."""
    m = _MEMSTATUS()
    m.dwLength = ctypes.sizeof(m)
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        return {}
    swap_total = max(0, m.ullTotalPageFile - m.ullTotalPhys)
    swap_used = max(0, (m.ullTotalPageFile - m.ullAvailPageFile) - (m.ullTotalPhys - m.ullAvailPhys))
    return {"MemTotal": m.ullTotalPhys, "MemAvailable": m.ullAvailPhys,
            "SwapTotal": swap_total, "SwapFree": max(0, swap_total - swap_used)}


def uptime():
    kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    return kernel32.GetTickCount64() / 1000.0


# ---------------------------------------------------------------------------
# Processi (per "chi usa la CPU" e per riconoscere i giochi in corso)
# ---------------------------------------------------------------------------
class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]


class _PMC(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]


kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.OpenProcess.restype = wintypes.HANDLE
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def process_list():
    """[(pid, nome dell'eseguibile)] di tutti i processi."""
    snap = kernel32.CreateToolhelp32Snapshot(0x2, 0)              # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return []
    out = []
    try:
        e = _PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out.append((e.th32ProcessID, e.szExeFile))
            ok = kernel32.Process32NextW(snap, ctypes.byref(e))
    finally:
        kernel32.CloseHandle(snap)
    return out


def process_path(pid):
    """Percorso completo dell'eseguibile di un processo (None se non si puo' leggere)."""
    h = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    try:
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        return buf.value if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else None
    finally:
        kernel32.CloseHandle(h)


def processes(hz=100):
    """Come la lettura di /proc in procs.py: ({(pid, avvio): tick di CPU (1/hz s)}, {(pid, avvio): (nome, RAM)})."""
    ticks, info = {}, {}
    for pid, exe in process_list():
        if pid == 0:
            continue
        h = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            continue
        try:
            c, x, k, u = (wintypes.FILETIME() for _ in range(4))
            if not kernel32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(x), ctypes.byref(k), ctypes.byref(u)):
                continue
            pmc = _PMC()
            pmc.cb = ctypes.sizeof(pmc)
            rss = pmc.WorkingSetSize if psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb) else 0
            key = (str(pid), str(_ft(c)))                        # pid + istante di avvio (i pid si riusano)
            ticks[key] = (_ft(k) + _ft(u)) * hz // 10_000_000
            name = exe[:-4] if exe.lower().endswith(".exe") else exe
            info[key] = (name, rss)
        finally:
            kernel32.CloseHandle(h)
    return ticks, info


# ---------------------------------------------------------------------------
# Sessione: blocco, sospensione, riavvio, spegnimento
# ---------------------------------------------------------------------------
_NO_WINDOW = 0x08000000                                          # CREATE_NO_WINDOW


def lock():
    user32.LockWorkStation()


def suspend():
    powrprof.SetSuspendState(False, True, False)


def reboot():
    subprocess.Popen(["shutdown", "/r", "/t", "0"], creationflags=_NO_WINDOW)


def poweroff():
    subprocess.Popen(["shutdown", "/s", "/t", "0"], creationflags=_NO_WINDOW)


# ---------------------------------------------------------------------------
# Tastiera: tasti multimediali e scorciatoie (SendInput)
# ---------------------------------------------------------------------------
VK = {"play_pause": 0xB3, "next": 0xB0, "prev": 0xB1, "stop": 0xB2, "mute": 0xAD, "vol_down": 0xAE, "vol_up": 0xAF,
      "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "altgr": 0xA5, "win": 0x5B, "d": 0x44}
for _c in "abcdefghijklmnopqrstuvwxyz":
    VK.setdefault(_c, ord(_c.upper()))
for _c in "0123456789":
    VK.setdefault(_c, ord(_c))
for _i in range(1, 13):
    VK[f"f{_i}"] = 0x6F + _i


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


_EXTENDED = {0xB3, 0xB0, 0xB1, 0xB2, 0xAD, 0xAE, 0xAF, 0xA5, 0x5B}


def keys(*names):
    """Preme insieme i tasti (es. keys("ctrl", "shift", "m")) e li rilascia in ordine inverso."""
    codes = [VK[n.lower()] for n in names]
    seq = []
    for up in (False, True):
        for vk in (reversed(codes) if up else codes):
            i = _INPUT(type=1)                                    # INPUT_KEYBOARD
            i.ki = _KEYBDINPUT(vk, 0, (2 if up else 0) | (1 if vk in _EXTENDED else 0), 0, 0)
            seq.append(i)
    arr = (_INPUT * len(seq))(*seq)
    user32.SendInput(len(seq), arr, ctypes.sizeof(_INPUT))


# ---------------------------------------------------------------------------
# Finestre
# ---------------------------------------------------------------------------
_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def windows():
    """[{"id", "title", "pid", "exe"}] delle finestre principali visibili (come wmctrl -lp)."""
    out = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):       # GW_OWNER: finestre secondarie
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        path = process_path(pid.value) or ""
        out.append({"id": int(hwnd), "title": buf.value, "pid": pid.value,
                    "exe": os.path.basename(path).lower()[:-4] if path.lower().endswith(".exe") else path})
        return True
    user32.EnumWindows(_WNDENUMPROC(cb), 0)
    return out


def activate(hwnd):
    """Porta davanti una finestra (anche ridotta a icona). Windows lo permette solo a chi ha l'ultimo input:
    un tocco di Alt lo sblocca (trucco noto, non cambia niente nella finestra)."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)                                # SW_RESTORE
    keys("alt")
    return bool(user32.SetForegroundWindow(hwnd))


def minimize(hwnd):
    user32.ShowWindow(hwnd, 6)                                    # SW_MINIMIZE


def show_desktop():
    keys("win", "d")


def _allow_front():
    """Chi sta per aprirsi puo' venire davanti: senza, Windows lo lascia dietro e lampeggia solo nella barra
    (EchoPad non ha ricevuto l'ultimo clic). Stesso tocco di Alt di activate()."""
    keys("alt")
    user32.AllowSetForegroundWindow(ctypes.c_ulong(0xFFFFFFFF))      # ASFW_ANY


def open_path(path, front=False):
    """Apre un file, una cartella o un indirizzo con il programma predefinito (come xdg-open)."""
    if front:
        _allow_front()
    os.startfile(path)


def show_in_folder(path):
    _allow_front()
    subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')       # virgolette: il nome puo' avere virgole


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p), ("pTo", ctypes.c_void_p),
                ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


def _bin_limit(root):
    """Quanti byte accetta il Cestino di un disco: 0 = spento, None = non si sa. Dalle impostazioni di Esplora file."""
    import winreg
    vol = ctypes.create_unicode_buffer(60)
    if not kernel32.GetVolumeNameForVolumeMountPointW(root, vol, 60):
        return None
    guid = vol.value[vol.value.find("{"):vol.value.find("}") + 1]
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket"
                            "\\Volume\\" + guid) as k:
            if winreg.QueryValueEx(k, "NukeOnDelete")[0]:
                return 0
            return winreg.QueryValueEx(k, "MaxCapacity")[0] * 2 ** 20
    except OSError:
        return None


def recycle(path):
    """Sposta un file nel Cestino. Se non ci va (chiavetta, rete, Cestino spento, registrazione piu' grande del
    Cestino) si ferma: Windows altrimenti lo cancellerebbe per sempre senza dirlo."""
    path = os.path.normpath(path)
    limit = _bin_limit(os.path.splitdrive(path)[0] + "\\")
    if limit is not None and os.path.getsize(path) > limit:
        raise RuntimeError("Too big for the Recycle Bin: delete it on the PC" if limit else
                           "The Recycle Bin is off for this drive: delete the file on the PC")
    if kernel32.GetDriveTypeW(os.path.splitdrive(path)[0] + "\\") != 3:            # DRIVE_FIXED
        raise RuntimeError("This drive has no Recycle Bin: delete the file on the PC")
    src = ctypes.create_unicode_buffer(path + "\0")                                # l'elenco finisce con due zeri
    op = _SHFILEOPSTRUCTW(wFunc=3, pFrom=ctypes.addressof(src),                    # FO_DELETE
                          fFlags=0x40 | 0x10 | 0x4 | 0x400 | 0x4000)    # ALLOWUNDO, NOCONFIRMATION, SILENT, NOERRORUI,
    #                                              WANTNUKEWARNING: se sparirebbe per sempre, il PC lo chiede
    r = ctypes.WinDLL("shell32").SHFileOperationW(ctypes.byref(op))
    if r or op.fAnyOperationsAborted or os.path.exists(path):
        raise RuntimeError("The file is in use: close it on the PC first" if r == 32 else "Couldn't move it to the Recycle Bin")


# ---------------------------------------------------------------------------
# Riga di comando di un processo (per riconoscere il modpack di Minecraft: java parte uguale per tutti)
# ---------------------------------------------------------------------------
class _UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", ctypes.c_uint16), ("MaximumLength", ctypes.c_uint16), ("Buffer", ctypes.c_void_p)]


def process_cmdline(pid):
    """Riga di comando di un processo, "" se non si puo' leggere (Windows 8.1 o successivo)."""
    h = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        ntdll, n = ctypes.WinDLL("ntdll"), wintypes.ULONG(0)
        query = ntdll.NtQueryInformationProcess
        query.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
        query(h, 60, None, 0, ctypes.byref(n))                   # ProcessCommandLineInformation: prima la grandezza
        if not n.value:
            return ""
        buf = ctypes.create_string_buffer(n.value)
        if query(h, 60, buf, n.value, ctypes.byref(n)) != 0:
            return ""
        u = _UNICODE_STRING.from_buffer(buf)
        return ctypes.wstring_at(u.Buffer, u.Length // 2) if u.Buffer else ""
    finally:
        kernel32.CloseHandle(h)


def start_menu(name):
    """Il collegamento del menu Start che si chiama cosi' (senza .lnk), o None: vale ovunque sia installata l'app."""
    for base in (r"%APPDATA%", r"%ProgramData%"):
        top = os.path.join(os.path.expandvars(base), r"Microsoft\Windows\Start Menu\Programs")
        for root, _, files in os.walk(top):
            for f in files:
                if f.lower() == name.lower() + ".lnk":
                    return os.path.join(root, f)
    return None
