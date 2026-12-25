"""The camera on the PC (12/12/2026): what EchoPad Control's Camera tab shows, and the virtual webcam.

Device camera: the EchoPad app (Security tab) answers on port 8780. The PC has its own key, which can only look: it never
arms, records, unlocks or changes anything. The key comes from EchoPad's page on the device, when "Connect" is pressed in
Control and the device isn't locked.
Virtual webcam (Linux): a v4l2loopback device called "EchoPad Camera", which Discord, OBS and browsers see as a normal
webcam. It shows the device's camera or a phone's (page /camera, which sends JPEG pictures).
"""
import glob
import http.client
import json
import os
import re
import shutil
import subprocess
import threading
import time

from . import config, pairing

W, H = 1280, 720
SIZE = W * H * 3 // 2                       # yuv420p
LABEL = "EchoPad Camera"
PORT = int(os.environ.get("ECHOPAD_CAMERA_PORT") or 8780)      # another port only in the tests
IDLE = 600                                  # webcam on and no program using it: off by itself (the device gets warm)
FILE = os.path.join(config.CONFIG_DIR, "camera.json")
TEST_OUT = os.environ.get("ECHOPAD_WEBCAM")  # tests: raw video into this file instead of a webcam

_lock = threading.Lock()


# ---- the link with the device -------------------------------------------------------------------------------------
def _load():
    try:
        with open(FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


_link = _load()                             # {"ip", "port", "view", "model"}
_ask = {"until": 0.0, "error": "", "waiting": False}          # Control asked the devices for the key
_dev = {"state": None, "at": 0.0, "error": "", "since": 0.0}


def _save():
    os.makedirs(config.CONFIG_DIR, exist_ok=True)
    fd = os.open(FILE + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(_link, f)
    os.replace(FILE + ".tmp", FILE)


def asking():
    """In /api/status: EchoPad's page on the device answers with the key (/api/camera/link). Also when the linked device
    hasn't answered for a while: it may have a new address."""
    now = time.time()
    return now < _ask["until"] or bool(_link and _dev["since"] and 30 < now - _dev["since"] < 3600)


def link(ip, body):
    """From EchoPad's page on the device. body: {"view": key} or {"error": "locked" | "old"}."""
    by_hand = time.time() < _ask["until"]
    view = str(body.get("view") or "")
    if not re.fullmatch(r"[0-9a-z]{6,80}", view):
        if by_hand:
            _ask.update(until=0.0, error="Update the EchoPad app on the device first" if body.get("error") == "old"
                        else "Unlock EchoPad on the device (and turn its alarm off), then try again")
        return False
    if not by_hand and (not asking() or view != _link.get("view")):
        return False                        # not asked for: only the same device can say it moved
    new = {"ip": ip, "port": PORT, "view": view}
    try:
        st = _get("/api/state", new)
    except (OSError, ValueError, http.client.HTTPException) as e:
        if by_hand:
            _ask.update(until=0.0, error=f"The device's camera doesn't answer ({e})")
        return False
    _link.clear()
    _link.update(new, model=str(st.get("model", ""))[:40])
    _save()
    _ask.update(until=0.0, error="", waiting=False)
    _dev.update(state=st, at=time.time(), error="", since=0.0)
    return True


def unlink():
    if _cam["source"] == "device":
        webcam_off()
    _link.clear()
    _ask.update(until=0.0, error="")
    _dev.update(state=None, at=0.0, error="", since=0.0)
    try:
        os.remove(FILE)
    except OSError:
        pass


def _open(path, to, timeout):
    c = http.client.HTTPConnection(to["ip"], to.get("port", PORT), timeout=timeout)
    c.request("GET", path, headers={"X-View": to["view"]})
    r = c.getresponse()
    if r.status == 401:
        c.close()
        raise ValueError("the device wants a new connection")
    return c, r


def _get(path, to=None, timeout=4):
    c, r = _open(path, to or _link, timeout)
    try:
        if r.status != 200:
            raise ValueError(f"error {r.status}")
        return json.loads(r.read(65536))
    finally:
        c.close()


def device():
    """The state of the device's camera, at most once every 0.7 s. Asking for it doesn't turn the camera on."""
    with _lock:
        if not _link:
            return None
        if time.time() - _dev["at"] > .7:
            try:
                _dev.update(state=_get("/api/state", timeout=3), error="", since=0.0)
            except (OSError, ValueError, http.client.HTTPException) as e:
                _dev.update(state=None, error="Connect it again" if isinstance(e, ValueError) and "new conn" in str(e)
                            else "It isn't answering", since=_dev["since"] or time.time())
            _dev["at"] = time.time()
        return _dev["state"]


def picture(after):
    """(JPEG, number) of the device's camera: looking turns it on, like from the phone. None = not ready."""
    if not _link:
        return None
    try:
        c, r = _open(f"/live.jpg?after={int(after)}", dict(_link), 10)
        try:
            return (r.read(4_000_000), r.headers.get("X-Frame", "0")) if r.status == 200 else None
        finally:
            c.close()
    except (OSError, ValueError, http.client.HTTPException):
        return None


# ---- the virtual webcam -------------------------------------------------------------------------------------------
_cam = {"on": False, "source": "device", "fit": "fill", "error": "", "run": 0, "out": 0, "idle": 0.0, "users": [], "users_at": 0.0}
_new = threading.Condition()
_frame = {"data": None, "n": 0, "at": 0.0, "fps": 0, "count": 0, "mark": 0.0}
_phone = {"jpeg": None, "n": 0, "at": 0.0, "ip": "", "fps": 0, "count": 0, "mark": 0.0}
_phone_new = threading.Condition()


def webcam_dev():
    """/dev/videoN of the v4l2loopback device, or None (module not loaded)."""
    if TEST_OUT:
        return TEST_OUT
    for p in sorted(glob.glob("/sys/devices/virtual/video4linux/video*/name")):
        try:
            with open(p) as f:
                if f.read().strip() == LABEL:
                    return "/dev/" + os.path.basename(os.path.dirname(p))
        except OSError:
            pass
    return None


def why_not():
    """Why the webcam can't be used here; None = it can."""
    if config.WINDOWS:
        return "windows"
    if not shutil.which("ffmpeg"):
        return "ffmpeg"
    dev = webcam_dev()
    if not dev:
        return "module"
    return None if TEST_OUT or os.access(dev, os.W_OK) else "permission"


def _count(d, key="count"):
    """Pictures per second, counted every 2 seconds."""
    d[key] += 1
    t = time.monotonic()
    if t - d["mark"] >= 2:
        d["fps"] = round(d[key] / (t - d["mark"])) if d["mark"] else 0
        d[key], d["mark"] = 0, t


def _ffmpeg(args, **kw):
    return subprocess.Popen(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error"] + args, stderr=subprocess.DEVNULL, **kw)


def _filters(turn=0, mirror=False):
    f = {90: ["transpose=1"], 180: ["hflip", "vflip"], 270: ["transpose=2"]}.get(turn, [])
    if mirror:
        f = f + ["hflip"]
    if _cam["fit"] == "fill":
        f = f + [f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=bilinear", f"crop={W}:{H}"]
    else:
        f = f + [f"scale={W}:{H}:force_original_aspect_ratio=decrease:flags=bilinear", f"pad={W}:{H}:-1:-1:color=black"]
    return ",".join(f + ["setsar=1", "format=yuv420p"])


def _decode(fmt, filters, pieces, run):
    """pieces (generator of bytes) -> ffmpeg -> _frame, until they end or the webcam changes."""
    p = _ffmpeg(["-fflags", "nobuffer", "-flags", "low_delay", "-probesize", "32", "-analyzeduration", "0", "-threads", "1",
                 "-f", fmt, "-i", "pipe:0", "-vf", filters, "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)

    def out():
        while True:
            buf = bytearray(SIZE)
            view, n = memoryview(buf), 0
            while n < SIZE:
                got = p.stdout.readinto(view[n:])
                if not got:
                    return
                n += got
            if _cam["run"] != run:
                return
            with _new:
                _frame.update(data=buf, n=_frame["n"] + 1, at=time.monotonic())
                _count(_frame)
                _new.notify_all()
    t = threading.Thread(target=out, daemon=True)
    t.start()
    try:
        for x in pieces:
            if _cam["run"] != run or p.poll() is not None:
                break
            p.stdin.write(x)
    except (OSError, ValueError):
        pass
    finally:
        try:
            p.stdin.close()
        except OSError:
            pass
        p.kill()
        p.wait()
        t.join(2)


def _from_device(run):
    if not _link:
        _cam["error"] = "The device's camera isn't connected"
        return
    c = None
    try:
        c, r = _open("/stream.h264", dict(_link), 15)
        if r.status != 200:
            _cam["error"] = "Update the EchoPad app on the device" if r.status == 404 else "The device's camera didn't start"
            return
        _cam["error"] = ""
        turn = int(r.headers.get("X-Rotate", "0"))

        def pieces():
            while True:
                x = r.read1(65536)
                if not x:
                    return
                yield x
        _decode("h264", _filters(turn, r.headers.get("X-Mirror") == "1"), pieces(), run)
    except (OSError, ValueError, http.client.HTTPException) as e:
        _cam["error"] = "The device's camera isn't answering" if not isinstance(e, ValueError) else "Connect the device's camera again"
    finally:
        if c:
            c.close()


def _from_phone(run):
    def pieces():
        n = _phone["n"]
        while _cam["run"] == run:
            with _phone_new:
                if not _phone_new.wait_for(lambda: _phone["n"] != n or _cam["run"] != run, timeout=3):
                    return
                n, j = _phone["n"], _phone["jpeg"]
            if j:
                yield j
    _cam["error"] = "" if time.monotonic() - _phone["at"] < 4 and _phone["n"] else "No phone is sending its camera"
    if not _cam["error"]:
        _decode("mjpeg", _filters(), pieces(), run)


def _blank():
    """Shown while there's no picture: EchoPad's icon on black."""
    icon = os.path.join(config.APP_DIR, "echopad-192.png")
    args = ["-f", "lavfi", "-i", f"color=0x0f1115:s={W}x{H}"]
    if os.path.exists(icon):
        args += ["-i", icon, "-filter_complex", "overlay=(W-w)/2:(H-h)/2,format=yuv420p"]
    try:
        out = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error"] + args + ["-frames:v", "1", "-pix_fmt", "yuv420p", "-f", "rawvideo", "pipe:1"],
                             capture_output=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        out = b""
    return out if len(out) == SIZE else bytes([16]) * (W * H) + bytes([128]) * (W * H // 2)


def _source_loop(run):
    while _cam["run"] == run:
        (_from_phone if _cam["source"] == "phone" else _from_device)(run)
        for _ in range(10):
            if _cam["run"] != run:
                return
            time.sleep(.1)


def _write_loop(out_id, dev):
    out = ["-f", "rawvideo", "-y", dev] if TEST_OUT else ["-f", "v4l2", dev]
    p = _ffmpeg(["-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", "30", "-i", "pipe:0", "-fps_mode", "passthrough",
                 "-pix_fmt", "yuv420p"] + out, stdin=subprocess.PIPE, bufsize=0)
    _cam["pid"] = p.pid
    blank, n = _blank(), _frame["n"]
    try:
        while _cam["out"] == out_id:
            with _new:                      # a picture at least every 0.2 s, or the programs reading the webcam stop
                _new.wait_for(lambda: _frame["n"] != n or _cam["out"] != out_id, timeout=.2)
                n, data = _frame["n"], _frame["data"]
                if time.monotonic() - _frame["at"] > 2:
                    data = None
            left = memoryview(data or blank)
            while left:
                left = left[p.stdin.write(left):]
            if _cam["idle"] and time.monotonic() - _cam["idle"] > IDLE:
                webcam_off("Turned off: no program was using it")
    except OSError:
        if _cam["out"] == out_id:
            webcam_off("The virtual webcam stopped")
    finally:
        try:
            p.stdin.close()
        except OSError:
            pass
        try:
            p.wait(3)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


def _users_loop(out_id):
    """Which programs have the webcam open."""
    while _cam["out"] == out_id:
        dev = webcam_dev()
        found = set()
        for fd in glob.glob("/proc/[0-9]*/fd/*") if dev else ():
            try:
                if os.readlink(fd) == dev and int(fd.split("/")[2]) != _cam.get("pid"):
                    with open(f"/proc/{fd.split('/')[2]}/comm") as f:
                        found.add(f.read().strip())
            except OSError:
                pass
        if _cam["out"] != out_id:
            return
        _cam["users"] = sorted(found)
        _cam["idle"] = 0.0 if found else _cam["idle"] or time.monotonic()
        for _ in range(30):
            if _cam["out"] != out_id:
                return
            time.sleep(.1)


def webcam_on(source=None, fit=None):
    """Turns the webcam on, or changes source / framing while it's on."""
    why = why_not()
    if why:
        raise RuntimeError({"windows": "The virtual webcam is only on Linux for now", "ffmpeg": "Install ffmpeg first",
                            "module": "Set up the virtual webcam first", "permission": "This user can't write to the virtual webcam"}[why])
    if source in ("device", "phone"):
        _cam["source"] = source
    if fit in ("fill", "whole"):
        _cam["fit"] = fit
    with _lock:
        was = _cam["on"]
        _cam["run"] += 1
        run = _cam["run"]
        if not was:
            _cam["out"] += 1
        _cam.update(on=True, error="", idle=0.0)
    with _new:
        _new.notify_all()
    with _phone_new:
        _phone_new.notify_all()
    threading.Thread(target=_source_loop, args=(run,), daemon=True).start()
    if not was:                             # the programs using the webcam don't notice a change of source
        threading.Thread(target=_write_loop, args=(_cam["out"], webcam_dev()), daemon=True).start()
        threading.Thread(target=_users_loop, args=(_cam["out"],), daemon=True).start()


def webcam_off(why=""):
    _cam["run"] += 1
    _cam["out"] += 1
    _cam.update(on=False, error=why, users=[], idle=0.0)


def webcam_set(source=None, fit=None):
    if _cam["on"]:
        webcam_on(source, fit)
        return
    if source in ("device", "phone"):
        _cam["source"] = source
    if fit in ("fill", "whole"):
        _cam["fit"] = fit


# ---- a phone as camera --------------------------------------------------------------------------------------------
def phone_frame(ip, jpeg):
    """A picture from the page /camera. The first one turns the webcam on, if there is one."""
    if not (jpeg[:2] == b"\xff\xd8" and jpeg[-2:] == b"\xff\xd9"):
        raise ValueError("not a picture")
    fresh = time.monotonic() - _phone["at"] > 5
    with _phone_new:
        _phone.update(jpeg=jpeg, n=_phone["n"] + 1, at=time.monotonic(), ip=ip)
        _count(_phone)
        _phone_new.notify_all()
    if fresh and not why_not() and not (_cam["on"] and _cam["source"] == "phone"):
        webcam_on("phone")
    return {"ok": True, "webcam": _cam["on"] and _cam["source"] == "phone", "why": why_not(), "users": _cam["users"]}


def phone_stop():
    _phone["at"] = 0.0
    if _cam["on"] and _cam["source"] == "phone":
        webcam_off()


# Browsers give a page the camera only over https. "tailscale serve" puts a real certificate in front of EchoPad, only for
# the devices of the same Tailscale account.
_https = {"at": 0.0, "url": None}


def https_url():
    if config.DEMO or not shutil.which("tailscale"):
        return None
    if time.monotonic() - _https["at"] > 10 or not _https["at"]:
        url = None
        try:
            web = json.loads(config.run(["tailscale", "serve", "status", "--json"]) or "{}").get("Web") or {}
            for host, h in web.items():
                proxy = ((h.get("Handlers") or {}).get("/") or {}).get("Proxy", "")
                if re.search(r"//(127\.0\.0\.1|localhost):%d/?$" % config.PORT, proxy):
                    url = "https://" + host.removesuffix(":443")
        except (ValueError, AttributeError):
            pass
        _https.update(at=time.monotonic(), url=url)
    return _https["url"]


# ---- EchoPad Control ----------------------------------------------------------------------------------------------
def state():
    st = device()
    if _ask["waiting"] and time.time() > _ask["until"]:
        _ask.update(waiting=False, error=_ask["error"] or ("" if _link else "No device answered. It needs the EchoPad app 0.3.6 or later, with the Security tab"))
    why = why_not()
    url = https_url()
    seen = time.monotonic() - _phone["at"] < 4 and _phone["n"] > 0
    page = f"{url}/camera?k={config.TOKEN}" if url else None
    return {"linked": bool(_link), "model": _link.get("model") or "Device", "ip": _link.get("ip"), "asking": time.time() < _ask["until"],
            "error": _ask["error"] or (_dev["error"] if _link else ""), "state": st,
            "phone": {"on": seen, "fps": _phone["fps"] if seen else 0, "url": page, "port": config.PORT,
                      "tailscale": bool(pairing.vpn_ip())},
            "webcam": {"why": why, "on": _cam["on"], "source": _cam["source"], "fit": _cam["fit"], "error": _cam["error"],
                       "fps": _frame["fps"] if _cam["on"] and time.monotonic() - _frame["at"] < 3 else 0, "users": _cam["users"]}}


def command(what, q):
    if what == "connect":
        _ask.update(until=time.time() + 30, error="", waiting=True)
    elif what == "disconnect":
        unlink()
    elif what == "on":
        webcam_on(q.get("source"), q.get("fit"))
    elif what == "off":
        webcam_off()
    elif what == "set":
        webcam_set(q.get("source"), q.get("fit"))
    else:
        raise ValueError("Unknown command")
