"""Control from the Echo Show (16/12/2026): EchoPad Control opens even when the PC is off.

The EchoPad app on a device that is always on (an Echo Show, a tablet on the wall) serves Control on port 8766: it keeps a copy of
the pages below, passes the commands on to this PC while it answers, and wakes it up (Wake-on-LAN) when it doesn't. The app asks
for /api/hub every couple of minutes, with EchoPad's code; here it finds what it needs and leaves its own addresses, for the QR code.
"""
import hashlib
import json
import os
import re
import socket
import struct
import threading

from . import config, pairing, settings, web

PORT = 8766
FILE = os.path.join(config.CONFIG_DIR, "hub.json")
ICONS = ("control-180.png", "control-192.png", "control-512.png")
_lock = threading.Lock()


def _load():
    try:
        with open(FILE) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


_hub = _load()                              # {"lan", "vpn", "port"}: the device that serves Control


def page(name):
    """One of the files the device keeps, or None."""
    if name == "control.html":
        return web.CONTROL_PAGE.encode()
    if name == "phone.html":
        return web.PHONE_PAGE.encode()
    if name == "virtual.html":
        return web.virtual_page(settings._load_ui()).encode()
    if name in ICONS:
        with open(os.path.join(web.WEB_DIR, name), "rb") as f:
            return f.read()
    return None


def card():
    """The network card behind this PC's address: {"mac", "broadcast", "wol"}; wol = False if it is surely off, None if unknown."""
    ip = pairing.local_ip()
    out = {"mac": None, "broadcast": None, "wol": None}
    if config.WINDOWS:
        try:
            import ctypes
            buf, size = (ctypes.c_ubyte * 8)(), ctypes.c_ulong(8)
            me = struct.unpack("<I", socket.inet_aton(ip))[0]
            if ctypes.windll.iphlpapi.SendARP(me, 0, buf, ctypes.byref(size)) == 0 and size.value == 6:
                out["mac"] = ":".join(f"{b:02x}" for b in buf[:6])
        except (OSError, AttributeError):
            pass
        return out
    import fcntl
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for name in os.listdir("/sys/class/net"):
            req = struct.pack("256s", name[:15].encode())
            try:
                if socket.inet_ntoa(fcntl.ioctl(s.fileno(), 0x8915, req)[20:24]) != ip:          # SIOCGIFADDR
                    continue
                out["broadcast"] = socket.inet_ntoa(fcntl.ioctl(s.fileno(), 0x8919, req)[20:24])  # SIOCGIFBRDADDR
                with open(f"/sys/class/net/{name}/address") as f:
                    out["mac"] = f.read().strip()
            except OSError:
                continue
            try:
                with open(f"/sys/class/net/{name}/device/power/wakeup") as f:
                    out["wol"] = f.read().strip() == "enabled"
            except OSError:
                pass
            break
    finally:
        s.close()
    return out


def info():
    return dict(card(), ip=pairing.local_ip(), vpn=pairing.vpn_ip(), port=config.PORT,
                files={n: hashlib.sha1(page(n)).hexdigest() for n in ("control.html", "phone.html", "virtual.html") + ICONS})


def note(where):
    """X-Hub of the device: "lan,vpn" (either can be empty)."""
    ips = [x.strip() for x in (where or "").split(",")]
    if len(ips) != 2 or not all(re.fullmatch(r"(\d{1,3}(\.\d{1,3}){3})?", x) for x in ips) or not any(ips):
        return
    new = {"lan": ips[0] or _hub.get("lan", ""), "vpn": ips[1] or _hub.get("vpn", ""), "port": PORT}
    with _lock:
        if new == _hub:
            return
        _hub.clear()
        _hub.update(new)
        os.makedirs(config.CONFIG_DIR, exist_ok=True)
        with open(FILE + ".tmp", "w") as f:
            json.dump(_hub, f)
        os.replace(FILE + ".tmp", FILE)


def address(away):
    """host:port of Control on the device, or None."""
    ip = _hub.get("vpn" if away else "lan")
    return f"{ip}:{_hub['port']}" if ip else None
