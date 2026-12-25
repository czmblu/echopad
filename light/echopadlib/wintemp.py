"""EchoPad su Windows (06/12/2026): temperature di CPU (e GPU non NVIDIA).

Windows non ha un modo standard per leggere la temperatura della CPU: serve un programma con un driver.
EchoPad non ne installa: legge i sensori di LibreHardwareMonitor se e' aperto.
- LibreHardwareMonitor 0.9.4 e successivi (provato con la 0.9.6 il 06/12/2026): non pubblicano piu' niente su
  WMI, l'unica strada e' il loro server web (Options -> Remote Web Server -> Run, porta 8085): qui si legge
  http://127.0.0.1:8085/data.json. I valori arrivano scritti nella lingua di Windows ("61,5 °C").
- LibreHardwareMonitor fino alla 0.9.3 e il vecchio OpenHardwareMonitor: il "database" di Windows (WMI, spazio
  root\\LibreHardwareMonitor), letto con ctypes (interfacce COM), niente librerie in piu'.
Si importa solo su Windows.
"""
import ctypes
import json
import os
import re
import threading
import urllib.request
import time
from ctypes import wintypes

from .winvolume import GUID, _fn, _release

ole32 = ctypes.WinDLL("ole32")
oleaut32 = ctypes.WinDLL("oleaut32")
oleaut32.SysAllocString.restype = ctypes.c_void_p
oleaut32.SysAllocString.argtypes = [ctypes.c_wchar_p]
oleaut32.SysFreeString.argtypes = [ctypes.c_void_p]
oleaut32.VariantClear.argtypes = [ctypes.c_void_p]
ole32.CoSetProxyBlanket.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                    wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
ole32.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                   ctypes.POINTER(ctypes.c_void_p)]

CLSID_WbemLocator = GUID("4590F811-1D3A-11D0-891F-00AA004B2E24")
IID_IWbemLocator = GUID("DC12A687-737F-11CF-884D-00AA004B2E24")
NAMESPACES = ("root\\LibreHardwareMonitor", "root\\OpenHardwareMonitor")


class _U(ctypes.Union):
    _fields_ = [("dbl", ctypes.c_double), ("flt", ctypes.c_float), ("lng", ctypes.c_long), ("llng", ctypes.c_longlong),
                ("ptr", ctypes.c_void_p), ("pad", ctypes.c_byte * 16)]


class _VARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                ("u", _U)]


def _value(v):
    vt = v.vt
    if vt == 8:                                    # VT_BSTR
        return ctypes.wstring_at(v.u.ptr) if v.u.ptr else ""
    if vt == 4:                                    # VT_R4
        return float(v.u.flt)
    if vt == 5:                                    # VT_R8
        return float(v.u.dbl)
    if vt in (2, 3, 16, 17, 18, 19, 22, 23):       # interi
        return int(v.u.lng)
    if vt == 11:                                   # VT_BOOL
        return bool(v.u.lng & 0xFFFF)
    return None


def _bstr(text):
    return oleaut32.SysAllocString(text)


def _blanket(ptr):
    # RPC_C_AUTHN_WINNT, nessuna autorizzazione, livello CALL, IMPERSONATE: quello che vuole WMI in locale
    ole32.CoSetProxyBlanket(ptr, 10, 0, None, 3, 3, None, 0)


def query(namespace, wql, props):
    """[{prop: valore}] di una query WQL. [] se lo spazio non c'e' (programma chiuso) o la query fallisce."""
    init = ole32.CoInitializeEx(None, 0) in (0, 1)
    held, bstrs, rows = [], [], []
    try:
        loc = ctypes.c_void_p()
        ole32.CoCreateInstance(ctypes.byref(CLSID_WbemLocator), None, 1, ctypes.byref(IID_IWbemLocator),
                               ctypes.byref(loc))
        if not loc.value:
            return []
        held.append(loc.value)
        svc = ctypes.c_void_p()
        ns = _bstr(namespace)
        bstrs.append(ns)
        try:
            _fn(loc.value, 3, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long,
                ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                ns, None, None, None, 0, None, None, ctypes.byref(svc))                       # ConnectServer
        except OSError:
            return []                                                                          # spazio che non c'e'
        held.append(svc.value)
        _blanket(svc.value)
        lang, q = _bstr("WQL"), _bstr(wql)
        bstrs += [lang, q]
        en = ctypes.c_void_p()
        _fn(svc.value, 20, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long, ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p))(lang, q, 0x30, None, ctypes.byref(en))           # ExecQuery
        if not en.value:
            return []
        held.append(en.value)
        _blanket(en.value)
        while True:
            obj, got = ctypes.c_void_p(), ctypes.c_ulong()
            _fn(en.value, 4, ctypes.c_long, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p),
                ctypes.POINTER(ctypes.c_ulong))(3000, 1, ctypes.byref(obj), ctypes.byref(got))  # Next
            if not got.value or not obj.value:
                break
            row = {}
            for p in props:
                v = _VARIANT()
                try:
                    _fn(obj.value, 4, ctypes.c_wchar_p, ctypes.c_long, ctypes.POINTER(_VARIANT), ctypes.c_void_p,
                        ctypes.c_void_p)(p, 0, ctypes.byref(v), None, None)                    # Get
                    row[p] = _value(v)
                except OSError:
                    row[p] = None
                finally:
                    oleaut32.VariantClear(ctypes.byref(v))
            _release(obj.value)
            rows.append(row)
        return rows
    except OSError:
        return rows
    finally:
        for p in reversed(held):
            try:
                _release(p)
            except OSError:
                pass
        for b in bstrs:
            oleaut32.SysFreeString(b)
        if init:
            ole32.CoUninitialize()


# indirizzo del server web di LibreHardwareMonitor (ECHOPAD_LHM_URL per un'altra porta)
LHM_URL = os.environ.get("ECHOPAD_LHM_URL") or "http://127.0.0.1:8085/data.json"
_NUM = re.compile(r"-?\d+(?:[.,]\d+)?")


def _number(text):
    """"61,5 °C" -> 61.5 (gradi Celsius anche se LibreHardwareMonitor mostra i Fahrenheit)."""
    m = _NUM.search(str(text or ""))
    if not m:
        return None
    v = float(m.group().replace(",", "."))
    return (v - 32) * 5 / 9 if "°F" in str(text) else v


def http_rows(url=None):
    """Sensori di temperatura dal server web di LibreHardwareMonitor, come le righe di query(). [] se e' spento."""
    try:
        with urllib.request.urlopen(url or LHM_URL, timeout=1.5) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except (OSError, ValueError):
        return []
    rows, todo = [], [data]
    while todo:
        n = todo.pop()
        if isinstance(n, dict):
            if n.get("Type") == "Temperature" and n.get("SensorId"):
                rows.append({"Name": n.get("Text"), "Value": _number(n.get("Value")), "Identifier": n["SensorId"]})
            todo.extend(n.get("Children") or [])
    return rows


_cache = {"at": -100.0, "temps": {}, "source": None}
_lock = threading.Lock()


def _temps():
    """{"cpu": gradi, "gpu": gradi} dai sensori di LibreHardwareMonitor (letti al massimo ogni 2 s)."""
    with _lock:
        # con LibreHardwareMonitor aperto ogni 2 s; senza, lo si ricerca ogni 10 s (chiedere a WMI costa)
        if time.monotonic() - _cache["at"] < (2 if _cache["source"] else 10):
            return _cache["temps"]
        found, source = {}, None
        rows = http_rows()
        if rows:
            found, source = _pick(rows), "LibreHardwareMonitor"
        for ns in NAMESPACES if not rows else ():
            rows = query(ns, "SELECT Name, Value, Identifier FROM Sensor WHERE SensorType='Temperature'",
                         ("Name", "Value", "Identifier"))
            if rows:
                found, source = _pick(rows), ns.split("\\")[-1]
                break
        _cache.update(at=time.monotonic(), temps=found, source=source)
        return found


def _pick(rows):
    def best(prefixes, prefer):
        mine = [r for r in rows if str(r.get("Identifier") or "").lower().startswith(prefixes)
                and isinstance(r.get("Value"), (int, float)) and r["Value"] > 0]
        for word in prefer:                         # il sensore che rappresenta meglio il chip
            for r in mine:
                if word in str(r.get("Name") or "").lower():
                    return round(r["Value"])
        return round(mine[0]["Value"]) if mine else None
    # AMD: "Core (Tctl/Tdie)" (come k10temp Tctl su Linux); Intel: "CPU Package"
    cpu = best(("/amdcpu", "/intelcpu", "/cpu"), ("tctl", "package", "core max", "core average", "tdie"))
    gpu = best(("/gpu", "/atigpu", "/nvidiagpu"), ("gpu core", "core", "hot spot"))
    return {k: v for k, v in (("cpu", cpu), ("gpu", gpu)) if v is not None}


def cpu_temp():
    return _temps().get("cpu")


def gpu_temp():
    return _temps().get("gpu")


def source():
    """Da dove arrivano (LibreHardwareMonitor / OpenHardwareMonitor), None se non c'e' niente (o se non da'
    temperature: LibreHardwareMonitor senza il suo driver PawnIO, o in una macchina virtuale)."""
    _temps()
    return _cache["source"]
