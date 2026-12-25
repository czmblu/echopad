"""echo_skills.py - le abilita' "generali" di Echo: PC, app e musica, ora e meteo,
timer, calcoli, domande, battute e il report.

Ogni abilita' ha le sue frasi a punti (stesso sistema di echo_voice.py: "parola*punti",
totale riportato a 10) e una funzione che riceve il contesto e restituisce cosa dire.
Per aggiungere un comando: copia un blocco @skill(...) e cambialo.
"""
import datetime
import json
import os
import random
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
import urllib.error

from echo_lines import LINES, say

# --- Da personalizzare ---------------------------------------------------------
from echo_config import CFG, WINDOWS  # noqa: E402
# meteo (Open-Meteo, gratis, senza chiave): la citta' del config di Echo o quella di EchoPad
CITY, LAT, LON = CFG["city"] or "your area", CFG["lat"], CFG["lon"]
ECHOPAD = "http://127.0.0.1:8765"
TOKEN_FILE = os.path.expanduser("~/.config/echopad/token")
HOT = 75                                          # gradi oltre i quali Echo lo fa notare

SKILLS = {}          # nome -> (frasi, funzione)


def skill(name, *phrases):
    def deco(fn):
        SKILLS[name] = (list(phrases), fn)
        return fn
    return deco


class Ctx:
    """Quello che un'abilita' puo' usare."""

    def __init__(self, text, speak, state):
        self.text = text
        self.low = text.lower()
        self.speak = speak          # per parlare piu' tardi (timer)
        self.state = state          # funzione: copia dello stato di Echo (robot, ecc.)


# ---------------------------------------------------------------------------
# Strumenti
# ---------------------------------------------------------------------------
def sh(cmd, timeout=4):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)   # output non UTF-8 (19/12/2026)
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def launch(cmd):
    try:
        if WINDOWS:
            # indirizzi (steam://, https://) col programma predefinito; il resto staccato, senza finestra nera
            if len(cmd) == 2 and cmd[0] in ("steam", "xdg-open") and re.match(r"^[a-z]+:", cmd[1]):
                os.startfile(cmd[1])
                return True
            subprocess.Popen(cmd, creationflags=0x08000008, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        subprocess.Popen(cmd, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


def echopad(action):
    """Usa i pulsanti di EchoPad (app, musica, volume, Discord)."""
    try:
        token = open(TOKEN_FILE).read().strip()
        req = urllib.request.Request(f"{ECHOPAD}/api/action/{action}", data=b"", method="POST",
                                     headers={"X-Token": token})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r).get("ok", False)
    except Exception:
        return False


def echopad_try(action):
    """Come echopad(), ma None se EchoPad non risponde e False se ha risposto di no (19/12/2026)."""
    try:
        token = open(TOKEN_FILE).read().strip()
        req = urllib.request.Request(f"{ECHOPAD}/api/action/{action}", data=b"", method="POST",
                                     headers={"X-Token": token})
        with urllib.request.urlopen(req, timeout=5) as r:
            return bool(json.load(r).get("ok", False))
    except urllib.error.HTTPError:
        return False
    except Exception:
        return None


def echopad_json(path, method="GET"):
    """Una chiamata qualsiasi a EchoPad (JSON), None se non risponde."""
    try:
        token = open(TOKEN_FILE).read().strip()
        req = urllib.request.Request(f"{ECHOPAD}{path}", data=b"" if method == "POST" else None, method=method,
                                     headers={"X-Token": token})
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.load(r)
    except Exception:
        return None


def pick(*lines):
    return random.choice(lines)


WORD_NUMS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty".split())}
WORD_NUMS.update({"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
                  "eighty": 80, "ninety": 90, "hundred": 100, "a": 1, "an": 1})


def words_to_digits(text):
    """'twenty five' -> '25', 'three hundred and two' -> '302', 'two thousand five hundred' -> '2500'."""
    low = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text.lower())          # 1,000 -> 1000
    toks = re.findall(r"[a-z]+|\d+(?:[.,]\d+)?|[^\sa-z\d]", low)

    def small(i):                    # numero sotto il 100 scritto a parole, da toks[i]
        if i >= len(toks) or toks[i] not in WORD_NUMS or toks[i] in ("a", "an", "hundred"):
            return None, i
        n, i = WORD_NUMS[toks[i]], i + 1
        if n >= 20 and n % 10 == 0 and i < len(toks) and toks[i] in WORD_NUMS \
                and toks[i] not in ("a", "an") and 0 < WORD_NUMS[toks[i]] < 10:
            n, i = n + WORD_NUMS[toks[i]], i + 1
        return n, i

    def skip_and(j):
        return j + 1 if j + 1 < len(toks) and toks[j] == "and" and toks[j + 1] in WORD_NUMS else j

    out, i = [], 0
    while i < len(toks):
        n, j = small(i)
        if n is None and toks[i] in ("a", "an") and i + 1 < len(toks) and toks[i + 1] in ("hundred", "thousand"):
            n, j = 1, i + 1
        if n is None:
            out.append(toks[i])
            i += 1
            continue
        total = 0
        while True:
            if j < len(toks) and toks[j] == "hundred":
                n, j = n * 100, skip_and(j + 1)
                m, j2 = small(j)
                if m is not None:
                    n, j = n + m, j2
            if j < len(toks) and toks[j] == "thousand":
                total, j = total + n * 1000, skip_and(j + 1)
                m, j2 = small(j)
                if m is None:
                    n = 0
                    break
                n, j = m, j2
                continue
            break
        out.append(str(total + n))
        i = j
    return " ".join(out)


def numbers(text):
    return [float(x.replace(",", ".")) for x in re.findall(r"-?\d+(?:[.,]\d+)?", words_to_digits(text))]


def fmt(n):
    if abs(n - round(n)) < 1e-9:
        return str(int(round(n)))
    return f"{n:.2f}".rstrip("0").rstrip(".")


def duration_seconds(text):
    """'5 minutes', 'an hour and a half', '30 seconds', 'half an hour' -> secondi."""
    low = text.lower()
    if "half an hour" in low:
        return 1800
    low = re.sub(r"\ban? (hour|minute|second)", r"1 \1", low)
    t = words_to_digits(low)
    total = 0
    for num, unit in re.findall(r"(\d+(?:[.,]\d+)?)\s*(second|sec|minute|min|hour|hr)", t):
        n = float(num.replace(",", "."))
        total += n * {"s": 1, "m": 60, "h": 3600}[unit[0]]
    if re.search(r"\b(and a half|and half)\b", t):
        if "hour" in t:
            total += 1800
        elif "minute" in t:
            total += 30
    return int(total)


def say_duration(sec):
    sec = int(round(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h} hour{'s' if h > 1 else ''}")
    if m:
        parts.append(f"{m} minute{'s' if m > 1 else ''}")
    if s and not h:
        parts.append(f"{s} second{'s' if s > 1 else ''}")
    return " and ".join(parts) or "0 seconds"


# ---------------------------------------------------------------------------
# Letture del PC
# ---------------------------------------------------------------------------
def cpu_temp():
    base = "/sys/class/hwmon"
    try:
        for h in os.listdir(base):
            if open(os.path.join(base, h, "name")).read().strip() == "k10temp":
                return round(int(open(os.path.join(base, h, "temp1_input")).read()) / 1000)
    except OSError:
        pass
    return None


def gpu():
    """Dizionario con i dati della scheda video, vuoto se nvidia-smi non risponde."""
    keys = ["temp", "util", "mem_used", "mem_total", "power", "fan", "name", "driver"]
    out = sh(["nvidia-smi", "--query-gpu=temperature.gpu,utilization.gpu,memory.used,memory.total,"
              "power.draw,fan.speed,name,driver_version", "--format=csv,noheader,nounits"])
    if not out:
        return {}
    vals = [v.strip() for v in out.splitlines()[0].split(",")]
    d = dict(zip(keys, vals))
    for k in ("temp", "util", "mem_used", "mem_total", "fan"):
        try:
            d[k] = round(float(d[k]))
        except (ValueError, KeyError):
            d[k] = None
    try:
        d["power"] = round(float(d["power"]))
    except (ValueError, KeyError):
        d["power"] = None
    return d


def cpu_usage():
    def snap():
        f = open("/proc/stat").readline().split()[1:]
        v = list(map(int, f))
        return sum(v), v[3] + v[4]
    t1, i1 = snap()
    time.sleep(0.3)
    t2, i2 = snap()
    return round(100 * (1 - (i2 - i1) / max(1, t2 - t1)))


def ram():
    info = {}
    for line in open("/proc/meminfo"):
        k, v = line.split(":")
        info[k] = int(v.split()[0])
    total, avail = info["MemTotal"], info["MemAvailable"]
    return round((total - avail) / 1048576, 1), round(total / 1048576), round(100 * (total - avail) / total)


def disk():
    u = shutil.disk_usage(os.path.expanduser("~"))
    return round(u.free / 1e9), round(u.total / 1e9), round(100 * u.used / u.total)


def uptime():
    return float(open("/proc/uptime").read().split()[0])


def top_process(sort="%cpu"):
    out = sh(["ps", "-eo", f"comm,{sort}", f"--sort=-{sort}"])
    lines = out.splitlines()[1:]
    for line in lines:
        name, val = line.rsplit(None, 1)
        if name not in ("ps",):
            return name, float(val)
    return None, 0


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("1.1.1.1", 80))          # UDP: non manda niente, serve solo a sapere da che scheda si esce
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def ping(host="1.1.1.1"):
    out = sh(["ping", "-c", "1", "-W", "2", host], timeout=4)
    m = re.search(r"time=([\d.]+)", out)
    return round(float(m.group(1))) if m else None


def running(name):
    return bool(sh(["pgrep", "-if", name]))


def now_playing():
    """(titolo, artista, stato) di quello che EchoPad mostra (il lettore giusto anche con piu' lettori aperti)."""
    st = echopad_json("/api/status")
    m = (st or {}).get("media") or {}
    if m.get("title"):
        return m["title"], m.get("artist", ""), m.get("status", "").title()
    title = sh(["playerctl", "metadata", "title"])
    artist = sh(["playerctl", "metadata", "artist"])
    status = sh(["playerctl", "status"])
    return title, artist, status


def volume():
    out = sh(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    m = re.search(r"([\d.]+)", out)
    return (round(float(m.group(1)) * 100) if m else None), "MUTED" in out


_updates = {"count": None, "at": 0}


def updates_count(refresh=False):
    """Aggiornamenti disponibili (calcolato in sottofondo, al massimo ogni ora)."""
    if refresh or time.time() - _updates["at"] > 3600:
        out = sh(["apt", "list", "--upgradable"], timeout=30)
        _updates["count"] = max(0, len([ln for ln in out.splitlines() if "/" in ln]))
        _updates["at"] = time.time()
    return _updates["count"]


# ---------------------------------------------------------------------------
# Notifiche (ZapZap, Discord, ...): ascoltate dal bus di sistema, per il report
# ---------------------------------------------------------------------------
NOTES = []
NOTES_LOCK = threading.Lock()
_last_report = [time.time()]
IGNORE_APPS = {"notify-send", "assistant", "echo-voice", "cinnamon", "mintupdate", "blueman", ""}


def _watch_notifications():
    cmd = ["dbus-monitor", "--session",
           "interface='org.freedesktop.Notifications',member='Notify'"]
    while True:
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        except OSError:
            return
        strings, collecting = [], False
        for line in proc.stdout:
            if "member=Notify" in line:
                strings, collecting = [], True
                continue
            if collecting and line.strip().startswith('string "'):
                strings.append(line.strip()[8:].rstrip('"'))
                if len(strings) == 3:          # app, icona, titolo (di solito chi scrive)
                    app, _, summary = strings
                    collecting = False
                    if app.lower() not in IGNORE_APPS:
                        with NOTES_LOCK:
                            NOTES.append((time.time(), app, summary))
                            del NOTES[:-200]
        time.sleep(5)


def notes_since(t):
    with NOTES_LOCK:
        return [n for n in NOTES if n[0] >= t]


def app_label(app):
    a = app.lower()
    if "zapzap" in a or "whatsapp" in a:
        return "WhatsApp"
    if "discord" in a:
        return "Discord"
    if "signal" in a:
        return "Signal"
    if "telegram" in a:
        return "Telegram"
    return app


def messages_summary(since):
    notes = notes_since(since)
    if not notes:
        return None
    by_app = {}
    for _, app, who in notes:
        by_app.setdefault(app_label(app), []).append(who)
    parts = []
    for app, whos in by_app.items():
        names = []
        for w in whos:
            w = re.sub(r"\s*\(.*\)\s*$", "", w).strip()   # "Marco (#generale, Server)" -> "Marco"
            if w and w not in names:
                names.append(w)
        n = len(whos)
        txt = f"{n} on {app}"
        if names:
            txt += " from " + ", ".join(names[:3]) + (" and others" if len(names) > 3 else "")
        parts.append(txt)
    total = len(notes)
    return f"You have {total} new notification{'s' if total > 1 else ''}: " + "; ".join(parts) + "."


def unread_from_titles():
    """Ripiego: conta i '(3)' nei titoli delle finestre di Discord e ZapZap."""
    out = sh(["wmctrl", "-l", "-x"])
    found = {}
    for line in out.splitlines():
        low = line.lower()
        m = re.search(r"\((\d+)\)", line)
        if not m:
            continue
        if "discord" in low:
            found["Discord"] = int(m.group(1))
        elif "zapzap" in low or "whatsapp" in low:
            found["WhatsApp"] = int(m.group(1))
    return found


# ---------------------------------------------------------------------------
# Meteo (Open-Meteo)
# ---------------------------------------------------------------------------
_weather = {"data": None, "at": 0}
WMO = {0: "clear skies", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy",
       48: "foggy", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain",
       63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain", 71: "light snow",
       73: "snow", 75: "heavy snow", 77: "snow grains", 80: "showers", 81: "showers",
       82: "violent showers", 85: "snow showers", 86: "snow showers", 95: "a thunderstorm",
       96: "a thunderstorm with hail", 99: "a thunderstorm with hail"}


# abilita' che usano internet: con la modalita' offline di EchoPad rispondono "offline_mode"
# abilita' che usano wmctrl/xdotool (30/11/2026): su Wayland non vedono le finestre native e risponderebbero
# il falso ("0 windows", "Minimized"): rispondono "wayland_unsupported"
X11_INTENTS = {"windows", "active_window", "desktop", "close_app", "win_min_except", "win_min", "win_max",
               "win_unmax", "win_switch", "type_text", "press_key"}
WAYLAND = os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))

ONLINE_INTENTS = {"weather", "weather_rank", "weather_tomorrow", "rain", "sun", "temp_outside", "internet"}


def weather():
    import echo_config
    if echo_config.offline():
        return None                        # modalita' offline: niente Open-Meteo (il resoconto salta il meteo)
    if _weather["data"] and time.time() - _weather["at"] < 600:
        return _weather["data"]
    if LAT is None or LON is None:
        raise RuntimeError("no city: set it in EchoPad (Settings -> Weather) or in ~/.config/echo-voice/config.json")
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={LAT}&longitude={LON}"
           "&current=temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m"
           "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code,"
           "sunrise,sunset&timezone=auto&forecast_days=8")
    try:
        with urllib.request.urlopen(url, timeout=6) as r:
            data = json.load(r)
    except Exception:
        return None
    _weather.update(data=data, at=time.time())
    return data


def weather_now():
    w = weather()
    if not w:
        return None
    c, d = w["current"], w["daily"]
    return (round(c["temperature_2m"]), WMO.get(c["weather_code"], "mixed weather"),
            round(d["temperature_2m_max"][0]), round(d["temperature_2m_min"][0]),
            d["precipitation_probability_max"][0] or 0)





# ===========================================================================
#  ABILITA'
# ===========================================================================

# --- Report ----------------------------------------------------------------
@skill("report", "report*10", "status*4 report*6", "system*4 report*6", "status*10",
       "brief*4 me*6", "briefing*10", "what*3 did*2 miss*5", "anything*4 new*6")
def s_report(ctx):
    parts = []
    msg = messages_summary(_last_report[0])
    if msg:
        parts.append(msg)
    else:
        unread = unread_from_titles()
        if unread:
            parts.append("Unread: " + ", ".join(f"{n} on {a}" for a, n in unread.items()) + ".")
    _last_report[0] = time.time()

    c, g = cpu_temp(), gpu()
    alerts = []
    if c is not None and c >= HOT:
        alerts.append(f"the CPU is at {c} degrees")
    if g.get("temp") is not None and g["temp"] >= HOT:
        alerts.append(f"the GPU is at {g['temp']} degrees")
    used, total, pct = ram()
    if pct >= 85:
        alerts.append(f"memory is {pct} percent full")
    free, _, dpct = disk()
    if dpct >= 90:
        alerts.append(f"only {free} gigabytes of disk left")
    if alerts:
        parts.append("Heads up: " + ", ".join(alerts) + ".")

    up = _updates["count"]
    if up:
        parts.append(f"{up} system update{'s are' if up > 1 else ' is'} waiting.")

    r = (ctx.state() or {}).get("robot")
    if r and time.time() - r.get("updated", 0) < 6 * 3600:
        if r.get("cleaning"):
            parts.append(f"The robot is cleaning, {r.get('progress', 0)} percent done.")
        elif r.get("docked"):
            parts.append(f"The robot is docked at {r.get('battery')} percent.")
    if TIMERS:
        t = min(TIMERS, key=lambda x: x["end"])
        parts.append(f"Your {t['label']} has {say_duration(t['end'] - time.time())} left.")
    today = [e for e in cal_items("event") if e_date(e) == datetime.date.today()
             and (e["all_day"] or e_dt(e) >= datetime.datetime.now())]
    if today:
        parts.append("Today: " + join_and([e_short(e) for e in today[:3]]) + ".")
    rem = [r for r in cal_items("reminder") if e_date(r) == datetime.date.today()]
    if rem:
        parts.append(f"Next reminder at {e_dt(rem[0]):%H:%M}: {rem[0]['title']}.")

    try:
        wn = weather_now()
    except Exception:                      # senza citta' o senza internet il resoconto va avanti senza meteo (19/12/2026)
        wn = None
    if wn:
        temp, desc, hi, lo, rain = wn
        txt = f"Outside it's {temp} degrees with {desc}"
        txt += f", {rain} percent chance of rain." if rain >= 40 else "."
        parts.append(txt)

    title, artist, status = now_playing()
    if status == "Playing" and title:
        parts.append(f"Now playing: {title}" + (f" by {artist}." if artist else "."))

    if not parts or (len(parts) == 1 and parts[0].startswith("Outside")):
        parts.insert(0, say("report_quiet"))
    else:
        parts.insert(0, say("report_intro"))
    return " ".join(parts[:7])


@skill("messages", "any*4 messages*6", "new*4 messages*6", "messages*10", "notifications*10",
       "did*3 anyone*4 write*3", "who*3 texted*7", "check*4 messages*6", "unread*10")
def s_messages(ctx):
    msg = messages_summary(_last_report[0])
    if msg:
        return msg
    unread = unread_from_titles()
    if unread:
        return "Unread: " + ", ".join(f"{n} on {a}" for a, n in unread.items()) + "."
    return say("messages_none")


@skill("clear_notes", "clear*5 notifications*5", "mark*3 all*2 read*5", "dismiss*5 notifications*5")
def s_clear_notes(ctx):
    return say("clear_notes")


# --- Temperature e hardware --------------------------------------------------
@skill("cpu_temp", "cpu*5 temperature*5", "cpu*5 temp*5", "processor*5 temperature*5",
       "how*2 hot*4 cpu*4")
def s_cpu_temp(ctx):
    c = cpu_temp()
    if c is None:
        return say("err_cpu")
    return say("cpu_temp_hot" if c >= HOT else "cpu_temp", c=c)


@skill("gpu_temp", "gpu*5 temperature*5", "gpu*5 temp*5", "graphics*4 card*2 temperature*4",
       "how*2 hot*4 gpu*4")
def s_gpu_temp(ctx):
    g = gpu()
    if g.get("temp") is None:
        return say("err_gpu")
    return say("gpu_temp_hot" if g["temp"] >= HOT else "gpu_temp", t=g["temp"])


@skill("temps", "temperatures*10", "temps*10", "how*3 hot*4 computer*3", "is*2 pc*3 hot*5",
       "how*3 hot*4 pc*3")
def s_temps(ctx):
    c, g = cpu_temp(), gpu()
    if c is None and not g:
        return say("err_sensors")
    hot = max(c or 0, g.get("temp") or 0) >= HOT
    return say("temps_hot" if hot else "temps", c=c if c is not None else "unknown", g=g.get("temp", "unknown"))


@skill("cpu_usage", "cpu*5 usage*5", "cpu*5 load*5", "processor*5 usage*5", "how*2 busy*5 cpu*3")
def s_cpu_usage(ctx):
    return say("cpu_usage", p=cpu_usage())


@skill("gpu_usage", "gpu*5 usage*5", "gpu*5 load*5", "graphics*4 usage*6")
def s_gpu_usage(ctx):
    g = gpu()
    if g.get("util") is None:
        return say("err_gpu")
    return say("gpu_usage", p=g["util"], w=g.get("power"))


@skill("vram", "vram*10", "video*4 memory*6", "gpu*4 memory*6")
def s_vram(ctx):
    g = gpu()
    if g.get("mem_used") is None:
        return say("err_gpu")
    return say("vram", used=round(g["mem_used"] / 1024, 1), total=round(g["mem_total"] / 1024))


@skill("gpu_power", "gpu*4 power*6", "how*2 many*2 watts*6", "power*5 draw*5")
def s_gpu_power(ctx):
    g = gpu()
    return say("gpu_power", w=g.get("power")) if g.get("power") is not None else say("err_gpu")


@skill("fans", "fan*5 speed*5", "fans*10", "how*3 loud*4 fans*3")
def s_fans(ctx):
    g = gpu()
    if g.get("fan") is None:
        return say("err_gpu")
    return say("fans_off") if g["fan"] == 0 else say("fans", p=g["fan"])


@skill("gpu_info", "what*3 graphics*4 card*3", "which*3 gpu*7", "driver*5 version*5", "nvidia*5 driver*5")
def s_gpu_info(ctx):
    g = gpu()
    if not g:
        return say("err_gpu")
    return say("gpu_info", name=g.get("name"), driver=g.get("driver"))


@skill("ram", "ram*10", "memory*6 usage*4", "how*2 much*2 memory*6", "memory*10")
def s_ram(ctx):
    used, total, pct = ram()
    return say("ram", used=used, total=total, p=pct)


@skill("disk", "disk*5 space*5", "storage*10", "how*2 much*2 space*6", "free*4 space*6", "disk*10")
def s_disk(ctx):
    free, total, pct = disk()
    return say("disk_low" if pct >= 90 else "disk", free=free, total=total)


@skill("uptime", "uptime*10", "how*3 long*3 been*2 on*2", "since*4 when*3 on*3")
def s_uptime(ctx):
    return say("uptime", d=say_duration(uptime()))


@skill("top_cpu", "what*3 using*4 cpu*3", "top*5 process*5", "what*3 slowing*7", "heaviest*6 process*4")
def s_top_cpu(ctx):
    name, val = top_process("%cpu")
    return say("top_cpu", name=name, p=round(val)) if name else say("nothing_stands_out")


@skill("top_ram", "what*3 using*4 memory*3", "memory*5 hog*5", "most*4 memory*6")
def s_top_ram(ctx):
    name, val = top_process("%mem")
    return say("top_ram", name=name, p=round(val)) if name else say("nothing_stands_out")


@skill("processes", "how*3 many*3 processes*4", "processes*10", "process*4 count*6")
def s_processes(ctx):
    return say("processes", n=len([p for p in os.listdir("/proc") if p.isdigit()]))


@skill("system_info", "system*5 info*5", "what*3 system*3 running*4", "linux*5 version*5",
       "which*3 distro*7", "kernel*5 version*5")
def s_system_info(ctx):
    try:
        desc = [ln.split("=", 1)[1].strip('"\n') for ln in open("/etc/linuxmint/info")
                if ln.startswith("DESCRIPTION")][0]
    except (OSError, IndexError):
        try:
            desc = next(ln.split("=", 1)[1].strip().strip('"') for ln in open("/etc/os-release")
                        if ln.startswith("PRETTY_NAME="))
        except (OSError, StopIteration):
            desc = "Linux"
    return say("system_info", desc=desc, kernel=os.uname().release)


def cpu_name():
    """'AMD Ryzen 5 5600X 6-Core Processor' -> 'AMD Ryzen 5 5600X'."""
    try:
        name = next(ln.split(":", 1)[1].strip() for ln in open("/proc/cpuinfo") if ln.startswith("model name"))
    except (OSError, StopIteration):
        return "processor"
    name = re.sub(r"\((R|TM)\)", "", name)
    name = re.sub(r"\s+(\d+-Core Processor|CPU @.*|with Radeon.*)$", "", name)
    return " ".join(name.split())


@skill("specs", "specs*10", "what*3 pc*3 specs*4", "hardware*10", "computer*4 specs*6")
def s_specs(ctx):
    _, total, _ = ram()
    name = gpu().get("name")                  # senza nome della GPU diceva "...and graphics card" (19/12/2026)
    return say("specs", ram=total, gpu=name, cpu=cpu_name()) if name else say("specs_nogpu", ram=total, cpu=cpu_name())


@skill("updates", "updates*10", "any*4 updates*6", "system*4 updates*6", "check*4 updates*6")
def s_updates(ctx):
    n = updates_count(refresh=True)
    if n is None:
        return say("err_check")
    return say("updates_none") if n == 0 else say("updates_some", n=n)


@skill("internet", "internet*10", "am*2 i*2 online*6", "is*2 internet*5 working*3", "ping*10",
       "connection*10")
def s_internet(ctx):
    ms = ping()
    return say("internet_down") if ms is None else say("internet_ok", ms=ms)


@skill("ip", "ip*7 address*3", "my*3 ip*7", "local*4 ip*6")
def s_ip(ctx):
    ip = local_ip()
    return say("ip", ip=ip) if ip else say("err_check")


@skill("active_window", "what*3 window*7", "which*3 window*7", "active*5 window*5", "what*3 am*2 i*2 doing*3")
def s_active_window(ctx):
    t = sh(["xdotool", "getactivewindow", "getwindowname"])
    return say("active_window", t=t) if t else say("err_check")


@skill("windows", "how*3 many*3 windows*4", "open*4 windows*6")
def s_windows(ctx):
    return say("windows", n=len(sh(["wmctrl", "-l"]).splitlines()))


def _is_running(label, pattern):
    return say("app_running" if running(pattern) else "app_not_running", label=label)


@skill("steam_running", "is*2 steam*5 running*3", "steam*4 running*6", "is*2 steam*5 on*3")
def s_steam_running(ctx):
    return _is_running("Steam", "steam")


@skill("discord_running", "is*2 discord*5 running*3", "discord*4 running*6", "is*2 discord*5 on*3")
def s_discord_running(ctx):
    return _is_running("Discord", "discord")


@skill("obs_recording", "am*2 i*2 recording*6", "is*2 obs*5 recording*3", "obs*5 running*5")
def s_obs(ctx):
    return _is_running("OBS", "obs")


# --- App -------------------------------------------------------------------
def _open(action, label):
    def fn(ctx):
        return say("app_open", label=label) if echopad(action) else say("app_fail", label=label)
    return fn


skill("open_discord", "open*4 discord*6", "launch*4 discord*6", "start*3 discord*7", "put*4 discord*6")(_open("discord", "Discord"))
skill("open_firefox", "open*4 firefox*6", "launch*4 firefox*6", "open*4 browser*6",
      "open*4 internet*6")(_open("firefox", "Firefox"))
skill("open_music", "open*4 youtube*3 music*3", "open*4 music*6", "youtube*5 music*5")(_open("ytmusic", "YouTube Music"))
skill("open_files", "open*4 files*6", "file*4 manager*6", "open*4 folder*6")(_open("files", "the file manager"))
skill("open_whatsapp", "open*4 whatsapp*6", "open*4 zapzap*6", "whatsapp*10")(_open("zapzap", "WhatsApp"))
skill("open_obs", "open*4 obs*6", "launch*4 obs*6")(_open("obs", "OBS"))
skill("open_signal", "open*4 signal*6", "launch*4 signal*6")(_open("signal", "Signal"))


def _launch(cmd, label):
    def fn(ctx):
        return say("app_open", label=label) if launch(cmd) else say("app_fail", label=label)
    return fn


skill("open_steam", "open*4 steam*6", "launch*4 steam*6", "steam*10")(_launch(["steam"], "Steam"))
skill("open_terminal", "open*4 terminal*6", "terminal*10")(_launch(["gnome-terminal"], "a terminal"))
skill("open_calculator", "open*4 calculator*6", "calculator*10")(_launch(["gnome-calculator"], "the calculator"))
skill("open_editor", "open*4 text*3 editor*3", "text*4 editor*6", "notepad*10")(_launch(["xed"], "the text editor"))
skill("open_monitor", "system*4 monitor*6", "task*4 manager*6")(_launch(["gnome-system-monitor"], "the system monitor"))


@skill("desktop", "show*4 desktop*6", "minimize*4 everything*6", "desktop*10")
def s_desktop(ctx):
    return say("desktop") if echopad("desktop") else say("err_echopad")


@skill("lock", "lock*6 screen*4", "lock*6 computer*4", "lock*6 pc*4", "lock*10")
def s_lock(ctx):
    # Cinnamon ha il suo comando; altrimenti systemd-logind blocca la sessione (GNOME, KDE...)
    if shutil.which("cinnamon-screensaver-command"):
        launch(["cinnamon-screensaver-command", "-l"])
    else:
        launch(["loginctl", "lock-session"])
    return say("lock")


@skill("screenshot", "screenshot*10", "take*3 screenshot*7", "screen*5 capture*5")
def s_screenshot(ctx):
    folder = sh(["xdg-user-dir", "PICTURES"]) or os.path.expanduser("~")
    path = os.path.join(folder, time.strftime("echo-%Y%m%d-%H%M%S.png"))
    if shutil.which("gnome-screenshot") and launch(["gnome-screenshot", "-f", path]):
        return say("screenshot")
    return say("error")


# --- Musica e volume -------------------------------------------------------
# 26/11/2026: "start music" finiva su play_something (playlist a caso): "music" li' vale 7, qui 6
@skill("music_play", "play*4 music*6", "resume*4 music*6", "play*6 song*4", "unpause*4 music*6",
       "start*4 music*6", "start*4 the*1 music*6", "continue*4 music*6", "music*6 on*4", "start*4 song*6",
       "keep*5 playing*5", "continue*4 playing*6", "carry*4 on*2 playing*4", "resume*5 song*5")
def s_music_play(ctx):
    # da EchoPad: fa ripartire YouTube Music dallo script (con Firefox MPRIS non basta), o il lettore attivo
    # EchoPad risponde ma non c'e' niente da far ripartire: prima diceva "EchoPad non risponde" (19/12/2026)
    ok = echopad_try("music_play")
    return say("err_echopad") if ok is None else say("music_play") if ok else say("music_nothing")


@skill("music_pause", "pause*4 music*6", "stop*4 music*6", "pause*4 song*6", "silence*10")
def s_music_pause(ctx):
    return say("music_pause") if echopad("music_pause") else say("nothing_playing")


@skill("music_next", "next*5 song*5", "skip*10", "next*5 track*5", "skip*5 song*5", "next*6 one*4",
       "another*5 song*5", "change*5 song*5")
def s_music_next(ctx):
    echopad("next")
    return say("music_next")


@skill("music_prev", "previous*5 song*5", "previous*5 track*5", "go*3 back*3 song*4", "last*4 song*6")
def s_music_prev(ctx):
    echopad("prev")
    return say("music_prev")


@skill("now_playing", "what*3 song*7", "what*3 playing*7", "song*4 name*6", "who*3 sings*7",
       "what*3 song*4 is*1 this*2", "what*3 listening*7", "who*3 is*1 singing*6")
def s_now_playing(ctx):
    title, artist, status = now_playing()
    if not title:
        return say("nothing_playing")
    return say("now_playing", song=title + (f" by {artist}" if artist else ""))


@skill("vol_up", "volume*5 up*5", "louder*10", "turn*3 it*2 up*5", "increase*5 volume*5", "too*5 quiet*5",
       "more*6 volume*4")
def s_vol_up(ctx):
    for _ in range(2):
        echopad("vol_up")
    return say("vol_up")


@skill("vol_down", "volume*5 down*5", "quieter*10", "turn*3 it*2 down*5", "lower*5 volume*5", "too*5 loud*5",
       "less*6 volume*4", "softer*10")
def s_vol_down(ctx):
    for _ in range(2):
        echopad("vol_down")
    return say("vol_down")


@skill("vol_set", "set*3 volume*4 to*1 percent*2", "volume*5 to*2 percent*3", "volume*6 percent*4")
def s_vol_set(ctx):
    n = numbers(ctx.text)
    if not n:
        return say("ask_volume")
    v = max(0, min(100, n[0]))
    sh(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{v / 100:.2f}"])
    return say("vol_set", v=fmt(v))


@skill("vol_get", "what*3 volume*7", "how*3 loud*7", "current*4 volume*6")
def s_vol_get(ctx):
    v, muted = volume()
    if v is None:
        return say("audio_unknown")
    return say("muted") if muted else say("vol_get", v=v)


def _set_mute(on):
    sh(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if on else "0"])


# Mute e unmute separati (prima erano un unico interruttore: "unmute" ad audio acceso lo spegneva)
@skill("mute", "mute*10", "mute*5 audio*5", "mute*5 sound*5", "mute*5 pc*5", "mute*5 speakers*5",
       "silence*6 pc*4", "silence*6 computer*4", "silence*5 everything*5")
def s_mute(ctx):
    _, muted = volume()
    if muted:
        return say("already_muted")
    if (ctx.state() or {}).get("private"):
        # in modalita' privata Echo parla nelle cuffie: prima risponde, poi toglie l'audio
        threading.Timer(3.0, _set_mute, (True,)).start()
    elif _set_mute(True) is False:                       # False solo su Windows, se EchoPad non ce la fa
        return say("err_echopad")
    return say("muted")


@skill("unmute", "unmute*10", "unmute*5 audio*5", "unmute*5 sound*5", "sound*5 back*5", "audio*5 back*5",
       "turn*3 sound*4 on*3")
def s_unmute(ctx):
    _, muted = volume()
    if not muted:
        return say("already_unmuted")
    if _set_mute(False) is False:
        return say("err_echopad")
    return say("unmuted")


# Come Whisper sente spesso "mute" / "unmute" quando la frase e' solo quella
_MUTE_WORDS = r"(mute|mutes|muted|moot|mood|mewt|mewd|mud|muth|newt|mute it)"
_UNMUTE_RE = re.compile(rf"^(un|on|an|and|in|a|un\s+)\s*{_MUTE_WORDS}( audio| sound| it| the pc)?$")
_MUTE_RE = re.compile(rf"^{_MUTE_WORDS}( audio| sound| the pc| pc| speakers)?$")


def detect_mute(text):
    t = re.sub(r"[^a-z ]+", " ", text.lower())
    t = re.sub(r"^(please|echo|hey echo)\s+|\s+(please|echo)$", "", " ".join(t.split())).strip()
    if t in ("unmute", "un mute") or _UNMUTE_RE.match(t):
        return "unmute"
    if _MUTE_RE.match(t):
        return "mute"
    return None


@skill("dc_mute", "mute*4 discord*6", "mute*4 mic*6", "mute*4 microphone*6", "mute*4 me*6",
       "unmute*4 discord*6", "unmute*4 mic*6", "unmute*4 microphone*6", "unmute*4 me*6")
def s_dc_mute(ctx):
    echopad("dc_mute")
    return say("dc_mute")


@skill("dc_deafen", "deafen*10", "deafen*5 discord*5", "deafen*5 me*5", "undeafen*10")
def s_dc_deafen(ctx):
    echopad("dc_deafen")
    return say("dc_deafen")


@skill("dc_leave", "leave*5 call*5", "hang*6 up*4", "disconnect*5 discord*5", "leave*5 discord*5",
       "out*5 of*1 call*4", "end*5 call*5")
def s_dc_leave(ctx):
    echopad("dc_leave")
    return say("dc_leave")


# --- Ora e date ------------------------------------------------------------
@skill("time", "what*2 time*8", "time*10", "what*2 time*6 is*1 it*1", "tell*3 time*7")
def s_time(ctx):
    now = datetime.datetime.now()
    return say("time_late" if now.hour < 5 else "time", t=now.strftime("%H:%M"))


@skill("date", "what*2 date*8", "date*10", "today*4 date*6", "what*3 is*1 today*6")
def s_date(ctx):
    return say("date", d=datetime.date.today().strftime("%A, %B %d").replace(" 0", " "))


@skill("day", "what*2 day*8", "which*3 day*7", "day*5 of*2 week*3", "what*2 day*5 today*3", "what*2 day*5 is*1 today*2")
def s_day(ctx):
    return say("day", d=datetime.date.today().strftime("%A"))


@skill("tomorrow", "what*2 day*3 tomorrow*5", "tomorrow*10")
def s_tomorrow(ctx):
    d = datetime.date.today() + datetime.timedelta(days=1)
    return say("tomorrow", d=d.strftime("%A, %B %d").replace(" 0", " "))


@skill("year", "what*2 year*8", "year*10")
def s_year(ctx):
    return say("year", y=datetime.date.today().year)


@skill("month", "what*2 month*8", "month*10")
def s_month(ctx):
    return say("month", m=datetime.date.today().strftime("%B"))


@skill("week", "week*4 number*6", "what*2 week*8")
def s_week(ctx):
    return say("week", w=datetime.date.today().isocalendar()[1])


def _days_until(month, day):
    today = datetime.date.today()
    target = datetime.date(today.year, month, day)
    if target < today:
        target = datetime.date(today.year + 1, month, day)
    return (target - today).days


@skill("christmas", "days*3 until*2 christmas*5", "christmas*10", "how*2 long*2 until*2 christmas*4")
def s_christmas(ctx):
    n = _days_until(12, 25)
    return "It's Christmas! Merry Christmas." if n == 0 else say("christmas", n=n)


@skill("new_year", "new*4 year*6", "days*3 until*2 new*2 year*3", "how*2 long*2 until*2 new*2 year*2")
def s_new_year(ctx):
    n = _days_until(1, 1)
    return "Happy new year!" if n == 0 else say("new_year", n=n)


@skill("weekend", "weekend*10", "days*3 until*2 weekend*5", "is*2 it*2 weekend*6", "how*2 long*2 until*2 weekend*4")
def s_weekend(ctx):
    wd = datetime.date.today().weekday()
    if wd >= 5:
        return say("weekend_now")
    n = 5 - wd
    return say("weekend", n=n, days="days" if n > 1 else "day")


# --- Meteo -----------------------------------------------------------------
@skill("weather", "weather*10", "what*2 weather*8", "how*3 weather*7", "weather*6 like*2 outside*2",
       "forecast*10")
def s_weather(ctx):
    wn = weather_now()
    if not wn:
        return say("no_weather")
    temp, desc, hi, lo, rain = wn
    return say("weather", city=CITY, temp=temp, desc=desc, lo=lo, hi=hi, rain=rain)


@skill("temp_outside", "temperature*5 outside*5", "how*3 cold*4 outside*3", "how*3 warm*4 outside*3",
       "is*2 it*2 cold*6")
def s_temp_outside(ctx):
    wn = weather_now()
    if not wn:
        return say("no_weather")
    temp = wn[0]
    return say("temp_cold" if temp < 12 else "temp_mild" if temp < 28 else "temp_hot", temp=temp)


@skill("rain", "will*3 it*2 rain*5", "rain*10", "umbrella*10", "is*2 it*2 raining*6")
def s_rain(ctx):
    wn = weather_now()
    if not wn:
        return say("no_weather")
    rain = wn[4]
    return say("rain_high" if rain >= 60 else "rain_mid" if rain >= 25 else "rain_low", p=rain)


_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_WEATHER_WORDS = r"\b(weather|forecast|rain|raining|rainy|snow|snowing|hot|cold|warm|chilly|temperature|" \
                 r"degrees|sunny|cloudy|windy|umbrella|jacket|storm)\b"


def forecast_day(low):
    """Quanti giorni da oggi chiede la frase (1 = domani); None se non parla di un giorno futuro."""
    if re.search(r"\bday after tomorrow\b", low):
        return 2
    if re.search(r"\btomorrow\b", low):
        return 1
    for i, name in enumerate(_WEEKDAYS):
        if re.search(rf"\b{name}s?\b", low):
            return (i - datetime.date.today().weekday()) % 7 or 7
    if re.search(r"\b(this|the) weekend\b", low):
        return (5 - datetime.date.today().weekday()) % 7 or 7
    return None


# --- La domanda al contrario: "qual e' il giorno piu' piovoso / caldo / freddo / asciutto?"
_RANK_RAIN = r"\b(most|highest|biggest|greatest|best|more)\b.{0,25}\brain|\b(rainiest|wettest|worst weather|worst day)\b"
_RANK_HOT = r"\b(hottest|warmest|hot test|highest temperature)\b"
_RANK_COLD = r"\b(coldest|chilliest|coolest|lowest temperature)\b"
_RANK_DRY = r"\b(least|lowest|smallest)\b.{0,25}\brain|\b(driest|sunniest|best weather|best day|nicest)\b"
_NEXT_RAIN = r"\b(when|which day|what day)\b.*\b(rain|raining)\b"


def detect_weather_rank(low):
    for pat, kind in ((_RANK_DRY, "dry"), (_RANK_RAIN, "rain"), (_RANK_HOT, "hot"), (_RANK_COLD, "cold")):
        if re.search(pat, low):
            return kind
    if re.search(_NEXT_RAIN, low):
        return "next_rain"
    return None


def _day_name(n):
    if n == 0:
        return "today"
    if n == 1:
        return "tomorrow"
    if n == 7:
        return "next " + datetime.date.today().strftime("%A")
    return (datetime.date.today() + datetime.timedelta(days=n)).strftime("%A")


@skill("weather_rank", "rainiest*10", "hottest*5 day*5", "coldest*5 day*5", "sunniest*5 day*5",
       "best*4 weather*6", "when*4 rain*6")
def s_weather_rank(ctx):
    w = weather()
    if not w:
        return say("no_weather")
    d = w["daily"]
    days = list(range(len(d["weather_code"])))
    if re.search(r"\bweekend\b", ctx.low):        # solo il prossimo sabato e domenica
        sat = (5 - datetime.date.today().weekday()) % 7
        days = [n for n in (sat, sat + 1) if n < len(days)] or days
    rain = lambda n: d["precipitation_probability_max"][n] or 0
    kind = detect_weather_rank(ctx.low) or "rain"
    if kind == "next_rain":
        wet = [n for n in days if rain(n) >= 50]
        if not wet:
            best = max(days, key=rain)
            return say("week_no_rain", p=rain(best), day=_day_name(best))
        n = wet[0]
    elif kind == "rain":
        n = max(days, key=rain)
        if rain(n) < 20:
            return say("week_no_rain", p=rain(n), day=_day_name(n))
    elif kind == "hot":
        n = max(days, key=lambda i: d["temperature_2m_max"][i])
    elif kind == "cold":
        n = min(days, key=lambda i: d["temperature_2m_min"][i])
    else:                                            # asciutto: meno pioggia, a parita' il piu' caldo
        n = min(days, key=lambda i: (rain(i), -d["temperature_2m_max"][i]))
    day = _day_name(n)
    return say({"next_rain": "week_next_rain", "rain": "week_rain", "hot": "week_hot",
                "cold": "week_cold", "dry": "week_dry"}[kind],
               day=day, Day=day[0].upper() + day[1:], p=rain(n),
               desc=WMO.get(d["weather_code"][n], "mixed weather"),
               hi=round(d["temperature_2m_max"][n]), lo=round(d["temperature_2m_min"][n]))


def detect_weather_day(low):
    if re.search(r"\b(remind|reminder|alarm|calendar|schedule|event|add|note)\b", low):
        return None                  # "remind me tomorrow to take the umbrella" resta un promemoria
    return "weather_tomorrow" if re.search(_WEATHER_WORDS, low) and forecast_day(low) else None


@skill("weather_tomorrow", "weather*5 tomorrow*5", "forecast*5 tomorrow*5", "tomorrow*4 rain*6")
def s_weather_tomorrow(ctx):
    w = weather()
    if not w:
        return say("no_weather")
    d = w["daily"]
    n = min(forecast_day(ctx.low) or 1, len(d["weather_code"]) - 1)
    kw = dict(desc=WMO.get(d["weather_code"][n], "mixed weather"),
              lo=round(d["temperature_2m_min"][n]), hi=round(d["temperature_2m_max"][n]),
              rain=d["precipitation_probability_max"][n] or 0)
    if n == 1:
        return say("weather_tomorrow", **kw)
    day = "the day after tomorrow" if n == 2 else \
        (datetime.date.today() + datetime.timedelta(days=n)).strftime("%A")
    return say("weather_day", day=day, Day=day[0].upper() + day[1:], city=CITY, **kw)


@skill("sun", "sunset*10", "sunrise*10", "when*3 sun*4 set*3", "when*3 dark*7")
def s_sun(ctx):
    w = weather()
    if not w:
        return say("no_weather")
    return say("sun", rise=w["daily"]["sunrise"][0][-5:], set=w["daily"]["sunset"][0][-5:])


# --- Timer e promemoria ----------------------------------------------------
TIMERS = []          # [{"end": t, "label": "...", "msg": "..."}]
TIMERS_LOCK = threading.Lock()


HOOKS = {"ring": None, "alarm": None, "timer": None, "log": print}      # impostati da echo_voice.py in setup()

# I timer stanno anche su file: se Echo si riavvia (o il PC si spegne e riaccende) li riprende.
# Quelli scaduti mentre Echo era spento suonano solo se sono scaduti da meno di un minuto.
TIMERS_FILE = os.path.expanduser("~/.cache/echo-voice/timers.json")


def save_timers():
    try:
        with TIMERS_LOCK:
            data = [dict(t) for t in TIMERS]
        os.makedirs(os.path.dirname(TIMERS_FILE), exist_ok=True)
        with open(TIMERS_FILE + ".tmp", "w") as f:
            json.dump(data, f)
        os.replace(TIMERS_FILE + ".tmp", TIMERS_FILE)
    except Exception as e:
        HOOKS["log"]("timer: salvataggio non riuscito:", repr(e))


def _restore_timers(speak):
    try:
        with open(TIMERS_FILE) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return
    now = time.time()
    for t in data:
        if not isinstance(t, dict) or "end" not in t or t["end"] < now - 60:
            continue
        entry = {"end": float(t["end"]), "start": float(t.get("start", now)), "label": t.get("label", "timer"),
                 "msg": t.get("msg", "")}
        with TIMERS_LOCK:
            TIMERS.append(entry)
        threading.Thread(target=_timer_thread, args=(entry, speak), daemon=True).start()
    save_timers()


def _timer_thread(entry, speak):
    while time.time() < entry["end"]:
        time.sleep(0.5)
        if entry not in TIMERS:
            return
    with TIMERS_LOCK:
        if entry not in TIMERS:
            return
        TIMERS.remove(entry)
    save_timers()
    try:
        if HOOKS["timer"]:
            HOOKS["timer"](entry)           # echo_voice.py: squillo e frase nelle cuffie o sull'Echo
            return
        if HOOKS["ring"]:
            HOOKS["ring"]()                 # piccolo squillo di 3 secondi, poi l'annuncio
        speak(entry["msg"])
    except Exception as e:
        HOOKS["log"]("timer: annuncio non riuscito:", repr(e))


def _add_timer(sec, label, msg, speak):
    entry = {"end": time.time() + sec, "start": time.time(), "label": label, "msg": msg}
    with TIMERS_LOCK:
        TIMERS.append(entry)
    save_timers()
    threading.Thread(target=_timer_thread, args=(entry, speak), daemon=True).start()


@skill("timer", "set*3 timer*7", "timer*10", "start*3 timer*7", "countdown*10")
def s_timer(ctx):
    sec = duration_seconds(ctx.text)
    if not sec:
        return say("ask_timer")
    _add_timer(sec, "timer", say("timer_done", d=say_duration(sec)), ctx.speak)
    return say("timer_set", d=say_duration(sec))


@skill("timer_left", "how*3 long*3 left*4", "time*3 left*7", "timer*5 status*5", "check*4 timer*6")
def s_timer_left(ctx):
    if not TIMERS:
        return say("no_timers")
    t = min(TIMERS, key=lambda x: x["end"])
    return say("timer_left", d=say_duration(t["end"] - time.time()))


@skill("timer_cancel", "cancel*5 timer*5", "stop*4 timer*6", "delete*5 timer*5", "cancel*5 countdown*5",
       "remove*5 timer*5", "timer*5 off*5")        # "remove the timer" / "timer off": prima chiedevano un timer nuovo
def s_timer_cancel(ctx):
    with TIMERS_LOCK:
        n = len(TIMERS)
        TIMERS.clear()
    save_timers()
    return say("timer_cancel") if n else say("no_timer_to_cancel")


# --- Calcoli e caso ----------------------------------------------------------
MATH_WORDS = [
    (r"\bmultiplied by\b|\btimes\b|×|·|(?<=\d) x (?=\d)", " * "),
    (r"\bdivided by\b|\bover\b|÷", " / "),
    (r"\bplus\b|\badd\b", " + "),
    (r"\bminus\b|\bsubtract\b|−", " - "),
    (r"\bto the power of\b|\braised to( the)?\b|\bpower of\b|\^", " ** "),
    (r"\bsquared\b", " ** 2 "), (r"\bcubed\b", " ** 3 "),
    (r"\bsquare root of\b|\bsquare root\b|\broot of\b", " sqrt "),
    (r"\bpercent of\b|% of\b", " % "),
    (r"\bopen (bracket|parenthesis)\b", " ( "), (r"\bclose (bracket|parenthesis)\b", " ) "),
]
SAY_OP = {"+": "plus", "-": "minus", "*": "times", "/": "divided by", "**": "to the power of",
          "%": "percent of", "sqrt": "the square root of", "(": "", ")": ""}


def math_tokens(text):
    t = words_to_digits(text)
    t = re.sub(r"(?<=\d) ?\. ?(?=\d)", ".", t)          # "3 . 5" -> "3.5"
    for pattern, rep in MATH_WORDS:
        t = re.sub(pattern, rep, t)
    toks = re.findall(r"\d+(?:\.\d+)?|\*\*|sqrt|[-+*/()%]", t)
    while toks and toks[-1] in "+-*/%(":                     # "what's 5 plus" -> niente coda
        toks.pop()
    return toks


class _Calc:
    """Calcolatrice con la precedenza giusta: prima potenze, poi * e /, poi + e -."""

    def __init__(self, toks):
        self.t, self.i = toks, 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self):
        self.i += 1
        return self.t[self.i - 1]

    def expr(self):
        v = self.term()
        while self.peek() in ("+", "-"):
            v = v + self.term() if self.take() == "+" else v - self.term()
        return v

    def term(self):
        v = self.power()
        while self.peek() in ("*", "/", "%"):
            op, r = self.take(), self.power()
            v = v * r if op == "*" else v / r if op == "/" else v / 100 * r
        return v

    def power(self):
        v = self.unary()
        if self.peek() == "**":
            self.take()
            e = self.power()
            if abs(e) > 1000:
                raise OverflowError
            v = v ** e
        return v

    def unary(self):
        tok = self.peek()
        if tok == "-":
            self.take()
            return -self.unary()
        if tok == "sqrt":
            self.take()
            x = self.unary()
            if x < 0:
                raise ValueError
            return x ** 0.5
        return self.atom()

    def atom(self):
        tok = self.take() if self.peek() is not None else None
        if tok == "(":
            v = self.expr()
            if self.peek() == ")":
                self.take()
            return v
        return float(tok)


def calculate(text):
    """Restituisce (risultato, frase dell'operazione) oppure None se non c'e' un calcolo."""
    toks = math_tokens(text)
    if not any(t in SAY_OP and t not in "()" for t in toks) or not any(t[0].isdigit() for t in toks):
        return None
    calc = _Calc(toks)
    result = calc.expr()
    if calc.i != len(toks):
        raise SyntaxError
    words = []
    for k, t in enumerate(toks):
        if t == "**" and k + 1 < len(toks) and toks[k + 1] in ("2", "3"):
            words.append("squared" if toks[k + 1] == "2" else "cubed")
        elif k > 0 and toks[k - 1] == "**" and t in ("2", "3") and words[-1] in ("squared", "cubed"):
            continue
        elif t == ")" and k + 1 < len(toks) and toks[k + 1] in ("*", "/", "**", "%"):
            words[-1] += ", all"                # "(8 plus 10) times 12" -> "8 plus 10, all times 12"
        elif t in SAY_OP:
            if SAY_OP[t]:
                words.append(SAY_OP[t])
        else:
            words.append(fmt(float(t)))
    return result, " ".join(words)


def say_number(x):
    if abs(x) >= 1e15:
        return f"{x:.3e}".replace("e+", " times ten to the ")
    if abs(x - round(x)) < 1e-9:
        return f"{int(round(x)):,}".replace(",", " ")  if abs(x) >= 10000 else str(int(round(x)))
    return f"{x:.4f}".rstrip("0").rstrip(".")


@skill("math", "plus*10", "minus*10", "times*10", "divided*10", "multiplied*10", "calculate*10",
       "squared*10", "square*4 root*6", "percent*6 of*4", "power*10", "cubed*10")
def s_math(ctx):
    try:
        found = calculate(ctx.text)
    except ZeroDivisionError:
        return say("math_div0")
    except OverflowError:
        return say("math_big")
    except (ValueError, SyntaxError, TypeError, IndexError):
        found = None
    if not found:
        return say("math_fail")
    result, spoken = found
    alt = _left_to_right(math_tokens(ctx.text))
    if alt is not None and abs(alt - result) > 1e-9:
        return say("math_order", expr=spoken, res=say_number(result), alt=say_number(alt))
    return say("math", expr=spoken, res=say_number(result))


def _order_matters(toks, result):
    alt = _left_to_right(toks)
    return alt is not None and abs(alt - result) > 1e-9


def _left_to_right(toks):
    """Il risultato facendo i conti da sinistra a destra (None se non ha senso confrontare)."""
    if any(t in ("(", ")", "**", "sqrt", "%") for t in toks) or len(toks) < 5:
        return None
    try:
        v = float(toks[0])
        for op, n in zip(toks[1::2], toks[2::2]):
            n = float(n)
            v = v + n if op == "+" else v - n if op == "-" else v * n if op == "*" else v / n
        return v
    except (ValueError, ZeroDivisionError):
        return None


@skill("coin", "flip*5 coin*5", "toss*5 coin*5", "heads*5 tails*5", "coin*10")
def s_coin(ctx):
    return say("coin", side=random.choice(["heads", "tails"]))


@skill("dice", "roll*5 dice*5", "roll*5 die*5", "dice*10", "roll*5 d20*5", "roll*4 a*1 d*5")
def s_dice(ctx):
    low = ctx.low
    m = re.search(r"\bd\s?(\d+)\b", low)               # "roll a d20", "roll 2 d 6"
    faces = int(m.group(1)) if m and 2 <= int(m.group(1)) <= 1000 else 6
    cnt = re.search(r"\b(\d+|two|three|four|five)\s+(?:dice|d\s?\d)", low)
    count = 1
    if cnt:
        count = {"two": 2, "three": 3, "four": 4, "five": 5}.get(cnt.group(1)) or int(cnt.group(1))
    count = max(1, min(count, 10))
    rolls = [random.randint(1, faces) for _ in range(count)]
    if count == 1:
        return say("dice", n=rolls[0]) if faces == 6 else say("dice_custom", n=rolls[0], f=faces)
    return say("dice_many", rolls=", ".join(map(str, rolls)), total=sum(rolls))


@skill("random_number", "random*5 number*5", "pick*5 number*5", "number*4 between*6")
def s_random_number(ctx):
    n = numbers(ctx.text)
    lo, hi = (int(min(n[:2])), int(max(n[:2]))) if len(n) >= 2 else (0, 1000)   # senza limiti: 0-1000
    return say("random_number", n=random.randint(lo, hi))


def choice_options(text):
    """'should I play minecraft or geometry dash' -> ['minecraft', 'geometry dash']; niente se e' un si'/no."""
    low = re.sub(r"[?!.]", "", text.lower()).strip()
    low = re.sub(r"^((?:hey )?echo\s+)?(should i|do i|shall i|choose|pick|decide)\s+(between\s+)?", "", low)
    low = re.sub(r"^(between|either)\s+", "", low)
    for verb in ("play", "watch", "eat", "do", "go with", "pick", "get", "buy", "use"):
        low = re.sub(rf"^{verb}\s+", "", low)
    parts = [p.strip(" ,") for p in re.split(r"\s*,\s*|\s+or\s+|\s+and\s+(?=.*\bbetween\b)?", low) if p.strip(" ,")]
    if len(parts) < 2 or set(parts) <= {"yes", "no", "not"} or any(len(p.split()) > 5 for p in parts):
        return None
    return parts[:6]


@skill("choose", "yes*4 or*2 no*4", "should*5 i*5", "decide*5 for*2 me*3", "make*3 decision*7",
       "choose*5 between*5", "pick*5 between*5", "pick*4 one*6")
def s_choose(ctx):
    opts = choice_options(ctx.text)
    if opts:
        return say("choose_option", pick=random.choice(opts))
    return say("choose")


# --- Su Echo ---------------------------------------------------------------
@skill("who_are_you", "who*5 are*2 you*3", "your*4 name*6", "what*3 your*3 name*4", "introduce*6 yourself*4")
def s_who(ctx):
    return say("who_are_you")


@skill("who_made_you", "who*4 made*6 you*0", "who*4 created*6", "who*4 built*6", "who*4 programmed*6")
def s_maker(ctx):
    return say("who_made_you")


@skill("how_old", "how*3 old*7 are*0 you*0", "your*3 age*7", "when*3 born*7")
def s_age(ctx):
    return say("how_old")


@skill("where_live", "where*5 do*1 you*2 live*2", "where*5 are*1 you*2 from*2")
def s_where_live(ctx):
    return say("where_live")


@skill("are_you_real", "are*2 you*2 real*6", "are*2 you*2 alive*6", "are*2 you*2 human*6", "are*2 you*2 ai*6")
def s_real(ctx):
    return say("are_you_real")


@skill("do_you_sleep", "do*2 you*2 sleep*6", "are*2 you*2 tired*6", "do*2 you*2 dream*6")
def s_sleep(ctx):
    return say("do_you_sleep")


@skill("favourite_colour", "favourite*4 colour*6", "favorite*4 color*6", "favorite*4 colour*6")
def s_colour(ctx):
    return say("favourite_colour")


@skill("favourite_game", "favourite*4 game*6", "favorite*4 game*6", "what*3 game*5 should*2")
def s_game(ctx):
    return say("favourite_game")


@skill("favourite_food", "favourite*4 food*6", "favorite*4 food*6", "do*2 you*2 eat*6")
def s_food(ctx):
    return say("favourite_food")


@skill("favourite_movie", "favourite*4 movie*6", "favorite*4 movie*6", "favourite*4 film*6")
def s_movie(ctx):
    return say("favourite_movie")


@skill("what_can_you_do", "what*3 can*3 you*1 do*3", "help*10", "commands*10", "what*3 do*3 you*1 do*3")
def s_help(ctx):
    return say("what_can_you_do")


@skill("smart", "are*2 you*2 smart*6", "smarter*4 than*2 alexa*4", "better*3 than*2 siri*5", "alexa*10", "siri*10")
def s_smart(ctx):
    return say("smart")


# --- Conversazione ----------------------------------------------------------
@skill("joke", "tell*3 joke*7", "joke*10", "make*3 me*2 laugh*5", "something*3 funny*7")
def s_joke(ctx):
    return say("joke")


@skill("fact", "fun*4 fact*6", "fact*10", "tell*3 something*3 interesting*4", "did*3 you*2 know*5")
def s_fact(ctx):
    return say("fact")


@skill("quote", "quote*10", "motivate*7 me*3", "motivation*10", "inspire*7 me*3", "inspiring*10")
def s_quote(ctx):
    return say("quote")


@skill("bored", "i*2 m*1 bored*7", "bored*10", "what*3 should*3 i*1 do*3")
def s_bored(ctx):
    return say("bored")


@skill("tired", "i*2 m*1 tired*7", "tired*10", "sleepy*10", "exhausted*10")
def s_tired(ctx):
    h = datetime.datetime.now().hour
    return say("tired_night" if h >= 23 or h < 5 else "tired_day")


@skill("hungry", "i*2 m*1 hungry*7", "hungry*10", "what*3 should*3 eat*4", "food*10", "gonna*3 eat*7",
       "going*2 to*1 eat*7")
def s_hungry(ctx):
    return say("hungry")


@skill("sad", "i*2 m*1 sad*7", "sad*10", "bad*4 day*6", "feel*3 down*7")
def s_sad(ctx):
    return say("sad")


@skill("happy", "i*2 m*1 happy*7", "great*4 day*6", "feeling*3 good*7")
def s_happy(ctx):
    return say("happy")


@skill("compliment", "compliment*7 me*3", "compliment*10", "say*3 something*3 nice*4", "am*3 i*2 cool*5")
def s_compliment(ctx):
    return say("compliment")


@skill("roast", "roast*7 me*3", "roast*10", "insult*7 me*3")
def s_roast(ctx):
    return say("roast")


@skill("love", "i*3 love*7 you*0", "love*10 you*0", "marry*7 me*3")
def s_love(ctx):
    return say("love")


@skill("sorry", "sorry*10", "my*3 bad*7", "apologize*10")
def s_sorry(ctx):
    return say("sorry")


@skill("nevermind", "never*5 mind*5", "nevermind*10", "cancel*10", "forget*7 it*3", "nothing*10")
def s_nevermind(ctx):
    return say("nevermind")


@skill("shut_up", "shut*6 up*4", "be*3 quiet*7", "stop*4 talking*6", "quiet*10")
def s_shut_up(ctx):
    return say("shut_up")


@skill("ready", "are*2 you*2 there*3 ready*3", "you*3 awake*7", "wake*6 up*4", "are*3 you*2 listening*5")
def s_ready(ctx):
    return say("ready")


@skill("meaning_life", "meaning*6 of*1 life*3", "why*4 are*2 we*2 here*2")
def s_meaning(ctx):
    return say("meaning_life")


@skill("sing", "sing*7 song*3", "sing*10", "can*3 you*2 sing*5")
def s_sing(ctx):
    return say("sing")


@skill("story", "tell*3 story*7", "story*10", "bedtime*10")
def s_story(ctx):
    return say("story")


@skill("rate_setup", "rate*6 my*2 setup*2", "how*3 is*1 my*2 setup*4", "my*3 setup*7")
def s_rate_setup(ctx):
    return say("rate_setup")


@skill("good_luck", "wish*5 me*2 luck*3", "good*3 luck*7")
def s_luck(ctx):
    return say("good_luck")


@skill("welcome_back", "i*3 m*1 back*6", "i*3 m*1 home*6", "honey*4 home*6")
def s_back(ctx):
    return say("welcome_back")


@skill("leaving", "i*3 m*2 leaving*5", "goodbye*10", "bye*10", "see*4 you*2 later*4")
def s_leaving(ctx):
    return say("leaving")


@skill("gaming", "i*3 m*1 gaming*6", "game*4 time*6", "let*3 s*1 play*6", "time*4 to*2 game*4")
def s_gaming(ctx):
    return say("gaming")


# ===========================================================================
#  CALENDARIO, PROMEMORIA E SVEGLIE (salvati su file: sopravvivono ai riavvii)
# ===========================================================================
CAL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "calendar.json")
CAL_LOCK = threading.Lock()
EVENT_WARNING_MIN = 10           # avviso prima di un appuntamento
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december"]


def cal_load():
    try:
        with open(CAL_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def cal_save(items):
    tmp = CAL_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(items, f, indent=1)
    os.replace(tmp, CAL_FILE)


def cal_items(kind):
    """Elementi futuri (o di oggi) di un tipo, in ordine di tempo."""
    now = datetime.datetime.now()
    with CAL_LOCK:
        items = [e for e in cal_load() if e["kind"] == kind]
    keep = [e for e in items if (e["all_day"] and e_date(e) >= now.date())
            or (not e["all_day"] and e_dt(e) >= now - datetime.timedelta(minutes=1))]
    return sorted(keep, key=e_dt)


def cal_add(kind, title, when, all_day, priority=False, repeat=None):
    with CAL_LOCK:
        items = cal_load()
        new_id = int(time.time() * 1000)
        new_id = max([new_id] + [x.get("id", 0) + 1 for x in items])   # mai due uguali (cal_remove le toglierebbe insieme)
        e = {"id": new_id, "kind": kind, "title": title,
             "when": when.isoformat(timespec="minutes"), "all_day": all_day, "done": False}
        if priority:
            e["priority"] = True                    # sveglia prioritaria: suono forte (vedi alarm_fire in echo_voice.py)
        if repeat:
            e["repeat"] = repeat                    # sveglia che si ripete: giorni della settimana (0 = lunedi')
        items.append(e)
        cal_save(items)


def cal_remove(item_id):
    with CAL_LOCK:
        cal_save([e for e in cal_load() if e["id"] != item_id])


def e_dt(e):
    return datetime.datetime.fromisoformat(e["when"])


def e_date(e):
    return e_dt(e).date()


# ---- Sveglie che si ripetono (23/11/2026): "repeat" = giorni della settimana, 0 = lunedi' ... 6 = domenica
REPEAT_LATE_MIN = 30             # una sveglia ripetuta persa da piu' di 30 min (PC spento) non suona: passa alla prossima


def clean_repeat(rep):
    try:
        days = sorted({int(d) for d in rep or [] if 0 <= int(d) <= 6})
    except (TypeError, ValueError):
        return []
    return days


def next_repeat(when, rep, after):
    """Prima data dopo 'after' con l'ora di 'when' e il giorno della settimana tra quelli di 'rep'."""
    d = after.date()
    for _ in range(9):
        cand = datetime.datetime.combine(d, when.time())
        if cand.weekday() in rep and cand > after:
            return cand
        d += datetime.timedelta(days=1)
    return when


def repeat_words(rep):
    rep = clean_repeat(rep)
    if len(rep) == 7:
        return "every day"
    if rep == [0, 1, 2, 3, 4]:
        return "on weekdays"
    if rep == [5, 6]:
        return "on weekends"
    return "every " + join_and([WEEKDAYS[d].capitalize() for d in rep])


def parse_repeat(text):
    """'every day', 'daily', 'on weekdays', 'every weekend', 'every monday and friday', 'on mondays' -> giorni."""
    t = text.lower()
    if re.search(r"\b(every ?day|daily|each day|every morning|every night)\b", t):
        return list(range(7))
    if re.search(r"\b(week ?days|working days|work days|every weekday|monday to friday)\b", t):
        return [0, 1, 2, 3, 4]
    if re.search(r"\b(week ?ends?|every weekend)\b", t):
        return [5, 6]
    if re.search(r"\b(every|each|repeat|repeating)\b", t) or re.search(r"\b(" + "|".join(WEEKDAYS) + r")s\b", t):
        days = [i for i, w in enumerate(WEEKDAYS) if re.search(rf"\b{w}s?\b", t)]
        if days:
            return days
    return []


def day_words(d):
    today = datetime.date.today()
    if d == today:
        return "today"
    if d == today + datetime.timedelta(days=1):
        return "tomorrow"
    if 0 < (d - today).days < 7:
        return "on " + d.strftime("%A")
    return "on " + d.strftime("%A, %B %d").replace(" 0", " ")


def e_short(e):
    return e["title"] if e["all_day"] else f"{e['title']} at {e_dt(e):%H:%M}"


def e_long(e):
    return f"{e['title']} {day_words(e_date(e))}" + ("" if e["all_day"] else f" at {e_dt(e):%H:%M}")


def join_and(items):
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _prep(text):
    low = text.lower()
    for a, b in (("p.m.", "pm"), ("a.m.", "am"), ("p. m.", "pm"), ("a. m.", "am")):
        low = low.replace(a, b)
    # "the 8 o'clock alarm" era letto come "l'8 del mese" (19/12/2026): ora diventa "at 8"
    low = words_to_digits(low)
    low = re.sub(r"\b(?:at )?(\d{1,2}) ?o ?'? ?clock\b", r"at \1", low)
    low = re.sub(r"\bo ?'? ?clock\b", "", low)
    low = re.sub(r"(\d)(am|pm)\b", r"\1 \2", low)
    low = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", low)
    low = low.replace("half an hour", "30 minutes")
    low = re.sub(r"\ban? (hour|minute|second)", r"1 \1", low)
    return words_to_digits(low)


def parse_when(text, prefer_am=False):
    """Capisce data e ora in inglese. Restituisce (datetime o None, c'e' l'ora?, testo senza data/ora).
    prefer_am: per le sveglie, "at 6:45" senza am/pm vuol dire la mattina."""
    t = _prep(text)
    now = datetime.datetime.now()
    day, hour, minute = None, None, 0
    spans = []

    def eat(m):
        spans.append(m.span())
        return m

    # --- giorno
    if m := re.search(r"\bday after tomorrow\b", t):
        eat(m); day = now.date() + datetime.timedelta(days=2)
    elif m := re.search(r"\btomorrow\b", t):
        eat(m); day = now.date() + datetime.timedelta(days=1)
    elif m := re.search(r"\b(today|tonight)\b", t):
        eat(m); day = now.date()
        if m.group(1) == "tonight":
            hour = 20
    if day is None and (m := re.search(r"\bin (\d+) days?\b", t)):
        eat(m); day = now.date() + datetime.timedelta(days=int(m.group(1)))
    if day is None and (m := re.search(r"\b(in a|next) week\b", t)):
        eat(m); day = now.date() + datetime.timedelta(days=7)
    if day is None and (m := re.search(r"\b(?:on )?(next |this )?(" + "|".join(WEEKDAYS) + r")\b", t)):
        eat(m)
        ahead = (WEEKDAYS.index(m.group(2)) - now.weekday()) % 7 or 7
        day = now.date() + datetime.timedelta(days=ahead)
    if day is None:
        mon = "|".join(MONTHS)
        m = (re.search(rf"\b(?:on )?(?:the )?(\d{{1,2}}) (?:of )?({mon})\b", t)
             or re.search(rf"\b(?:on )?({mon}) (?:the )?(\d{{1,2}})\b", t))
        if m:
            eat(m)
            a, b = m.groups()
            d, mname = (int(a), b) if a.isdigit() else (int(b), a)
            try:
                day = datetime.date(now.year, MONTHS.index(mname) + 1, d)
                if day < now.date():
                    day = day.replace(year=now.year + 1)
            except ValueError:
                day = None
    if day is None and (m := re.search(r"\b(?:on )?the (\d{1,2})\b(?![.:]\d)(?! (?:minutes?|hours?|seconds?|am|pm))", t)):
        eat(m)
        d = int(m.group(1))
        try:
            day = now.date().replace(day=d)
            if day < now.date():
                nxt = (now.date().replace(day=1) + datetime.timedelta(days=32)).replace(day=d)
                day = nxt
        except ValueError:
            day = None

    # --- ora
    if m := re.search(r"\b(?:at )?(\d{1,2})\s*[:.]\s*(\d{2})\s*(am|pm)?\b", t):
        eat(m); hour, minute, ap = int(m.group(1)), int(m.group(2)), m.group(3)
    elif m := re.search(r"\b(?:at )?(\d{1,2}) (\d{2}) (am|pm)\b", t):
        eat(m); hour, minute, ap = int(m.group(1)), int(m.group(2)), m.group(3)
    elif m := re.search(r"\b(?:at )?(\d{1,2}) (am|pm)\b", t):
        eat(m); hour, ap = int(m.group(1)), m.group(2)
    elif m := re.search(r"\bat (\d{1,2})\b(?! (?:minutes?|hours?|seconds?|days?|percent))", t):
        eat(m); hour, ap = int(m.group(1)), None
    elif m := re.search(r"\bfor (\d{1,2})\b(?! (?:minutes?|hours?|seconds?|days?|percent|people|persons?))", t):
        eat(m); hour, ap = int(m.group(1)), None
    elif m := re.search(r"\b(?:at )?(noon|midday|midnight)\b", t):
        eat(m); hour, ap = (0 if m.group(1) == "midnight" else 12), "x"
    elif m := re.search(r"\b(?:in the |this )?(morning|afternoon|evening)\b", t):
        eat(m); hour, ap = {"morning": 9, "afternoon": 15, "evening": 19}[m.group(1)], "x"
    else:
        ap = "x"
    if hour is not None and ap != "x":
        if ap == "pm" and hour < 12:
            hour += 12
        elif ap == "am" and hour == 12:
            hour = 0
        elif ap is None and 1 <= hour <= 7 and not prefer_am:
            hour += 12           # "at 5" = alle 17, non alle 5 di notte

    # --- "in 2 hours" / "in 10 minutes"
    rel = None
    if m := re.search(r"\bin (\d+(?:[.,]\d+)?) ?(seconds?|minutes?|hours?)\b(?: and a half)?", t):
        eat(m)
        rel = duration_seconds(m.group(0))

    rest = t
    for a, b in sorted(spans, reverse=True):
        rest = rest[:a] + " " + rest[b:]
    rest = re.sub(r"\s+", " ", rest).strip()

    if rel:
        return now + datetime.timedelta(seconds=rel), True, rest
    if day is None and hour is None:
        return None, False, rest
    if hour is not None and not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None, False, rest
    if day is None:
        day = now.date()
        if datetime.datetime.combine(day, datetime.time(hour, minute)) <= now:
            day += datetime.timedelta(days=1)          # "at 9" quando sono gia' le 10: domani
    if hour is None:
        return datetime.datetime.combine(day, datetime.time(9, 0)), False, rest
    return datetime.datetime.combine(day, datetime.time(hour, minute)), True, rest


TITLE_STOP = set("""hey echo please add schedule put create new an a the to my calendar on at in for event
don't dont let forget
called named set remind me reminder alarm that i have got there is it s can you could would will an
appointment book make note write down agenda""".split())


def title_from(rest, keep_appointment=False):
    rest = re.sub(r"\s*'\s*", "'", rest)          # "mum ' s" -> "mum's"
    words = [w for w in re.findall(r"[a-z0-9']+", rest)
             if w not in TITLE_STOP or (keep_appointment and w == "appointment")]
    return " ".join(words).strip()


say_line = say      # nel controllo del calendario "say" e' la lista delle frasi da dire


def _watch_calendar(speak):
    while True:
        try:
            now = datetime.datetime.now()
            with CAL_LOCK:
                items = cal_load()
            changed, say, alarms = False, [], {}
            for e in items:
                if e["done"] or e["all_day"]:
                    continue
                when = e_dt(e)
                if e["kind"] == "event":
                    if now >= when - datetime.timedelta(minutes=EVENT_WARNING_MIN):
                        e["done"] = changed = True
                        mins = round((when - now).total_seconds() / 60)
                        if mins > 0:
                            say.append(say_line("event_soon", mins=mins, title=e["title"]))
                        elif mins > -60:
                            say.append(say_line("event_now", title=e["title"]))
                elif now >= when and e["kind"] == "alarm" and clean_repeat(e.get("repeat")):
                    # sveglia ripetuta: passa alla prossima volta; se e' stata persa da troppo (PC spento) non suona
                    e["when"] = next_repeat(when, clean_repeat(e["repeat"]), now).isoformat(timespec="minutes")
                    changed = True
                    if (now - when).total_seconds() <= REPEAT_LATE_MIN * 60:
                        say.append(say_line("alarm_fire" if when.hour < 12 else "alarm_fire_later",
                                            t=f"{when:%H:%M}"))
                        alarms[say[-1]] = e
                elif now >= when:
                    e["done"] = changed = True
                    late = (now - when).total_seconds() > 300
                    if e["kind"] == "alarm":
                        say.append(say_line("alarm_fire" if when.hour < 12 else "alarm_fire_later",
                                            t=f"{when:%H:%M}"))
                        alarms[say[-1]] = e
                    else:
                        say.append(say_line("reminder_late" if late else "reminder_fire", what=e["title"]))
            week_ago = now - datetime.timedelta(days=7)
            fresh = [e for e in items if e_dt(e) >= week_ago and not (e["kind"] != "event" and e["done"])]
            if changed or len(fresh) != len(items):
                with CAL_LOCK:
                    current = {e["id"]: e for e in cal_load()}
                    for e in items:
                        if e["id"] in current:
                            current[e["id"]]["done"] = e["done"]
                            current[e["id"]]["when"] = e["when"]        # le sveglie ripetute vanno avanti
                    cal_save([e for e in current.values() if e_dt(e) >= week_ago
                              and not (e["kind"] != "event" and e["done"])])
            for line in say:
                if line in alarms and HOOKS["alarm"]:
                    HOOKS["alarm"](alarms[line], line)   # echo_voice.py: squillo (forte se prioritaria) e frase
                    continue
                if HOOKS["ring"] and line in alarms:
                    HOOKS["ring"]()             # la sveglia squilla prima di parlare
                speak(line)
        except Exception as e:
            HOOKS["log"]("calendario:", repr(e))
        time.sleep(15)


@skill("cal_add", "add*4 event*6", "add*4 calendar*6", "schedule*10", "new*4 event*6", "add*3 appointment*7",
       "add*6 at*4", "add*6 on*4", "add*6 tomorrow*4", "schedule*6 at*4", "schedule*5 tomorrow*3 at*2",
       "put*3 calendar*7", "create*4 event*6", "book*4 appointment*6", "i*2 have*3 appointment*5")
def s_cal_add(ctx):
    when, has_time, rest = parse_when(ctx.text)
    if not when:
        return say("ask_event")
    title = title_from(rest, keep_appointment=True) or "an appointment"
    cal_add("event", title, when, all_day=not has_time)
    return say("cal_added", what=f"{title} {day_words(when.date())}" + (f" at {when:%H:%M}" if has_time else ""))


def _events_on(d):
    return [e for e in cal_items("event") if e_date(e) == d]


def _say_events(events, label):
    if not events:
        return say("cal_clear", label=label)
    n = len(events)
    return say("cal_events", n=n, events="events" if n > 1 else "event", label=label,
               list=join_and([e_short(e) for e in events]))


@skill("cal_today", "calendar*6 today*4", "what*2 do*1 i*1 have*3 today*3", "anything*4 today*6", "what*2 on*2 today*6", "my*2 schedule*6 today*2", "agenda*10",
       "events*4 today*6", "plans*4 today*6", "what*2 my*2 schedule*6", "calendar*10", "my*3 day*7")
def s_cal_today(ctx):
    return _say_events(_events_on(datetime.date.today()), "today")


@skill("cal_tomorrow", "calendar*5 tomorrow*5", "events*4 tomorrow*6", "plans*4 tomorrow*6",
       "what*2 on*2 tomorrow*6", "schedule*4 tomorrow*6", "agenda*4 tomorrow*6")
def s_cal_tomorrow(ctx):
    return _say_events(_events_on(datetime.date.today() + datetime.timedelta(days=1)), "tomorrow")


@skill("cal_week", "calendar*5 week*5", "events*4 week*6", "plans*4 week*6", "schedule*4 week*6",
       "agenda*4 week*6", "this*3 week*7", "what*2 my*2 schedule*3 week*3",
       # "what's on this week" / "what do I have this week" davano il numero della settimana (19/12/2026)
       "on*2 this*2 week*6", "have*2 this*2 week*6")
def s_cal_week(ctx):
    end = datetime.date.today() + datetime.timedelta(days=7)
    events = [e for e in cal_items("event") if e_date(e) < end]
    if not events:
        return say("cal_week_none")
    n = len(events)
    return say("cal_week", n=n, events="events" if n > 1 else "event",
               list=join_and([e_long(e) for e in events[:5]]) + (", and more" if n > 5 else ""))


@skill("cal_next", "next*4 event*6", "next*4 appointment*6", "what*2 next*8", "what*2 s*1 next*7")
def s_cal_next(ctx):
    events = cal_items("event")
    return say("cal_next", what=e_long(events[0])) if events else say("cal_none")


def _pick_item(kind, text):
    items = cal_items(kind)
    if not items:
        return None
    words = set(re.findall(r"[a-z0-9']+", text.lower())) - TITLE_STOP - {"cancel", "delete", "remove", "clear"}
    best = max(items, key=lambda e: len(words & set(e["title"].split())))
    if words & set(best["title"].split()):
        return best
    return max(items, key=lambda e: e["id"])          # nessun nome: l'ultimo aggiunto


@skill("cal_cancel", "cancel*4 event*6", "delete*4 event*6", "remove*4 event*6", "cancel*4 appointment*6",
       "remove*4 calendar*6", "delete*4 appointment*6")
def s_cal_cancel(ctx):
    e = _pick_item("event", ctx.text)
    if not e:
        return say("cal_nothing_to_cancel")
    cal_remove(e["id"])
    return say("cal_removed", what=e_long(e))


@skill("reminder", "remind*7 me*3", "reminder*10", "set*3 reminder*7", "don*3 t*1 let*2 me*1 forget*3")
def s_reminder(ctx):
    when, has_time, rest = parse_when(ctx.text)
    if not when:
        return say("ask_reminder")
    m = re.search(r"\bto (.+)$", rest)
    what = title_from(m.group(1)) if m else title_from(rest)
    if not has_time:
        when = when.replace(hour=9, minute=0)
    cal_add("reminder", what or "the thing you asked me to remind you about", when, all_day=False)
    left = (when - datetime.datetime.now()).total_seconds()
    if when.date() == datetime.date.today():
        return say("reminder_in", d=say_duration(left + 30)) if left < 3600 else say("reminder_at", t=f"{when:%H:%M}")
    return say("reminder_day", day=day_words(when.date()), t=f"{when:%H:%M}")


@skill("reminder_list", "list*4 reminders*6", "my*3 reminders*7", "what*3 reminders*7", "any*4 reminders*6",
       "reminders*10")
def s_reminder_list(ctx):
    items = cal_items("reminder")
    if not items:
        return say("no_reminders")
    return (f"You have {len(items)} reminder{'s' if len(items) > 1 else ''}: "
            + join_and([f"{e['title']} {day_words(e_date(e))} at {e_dt(e):%H:%M}" for e in items[:4]]) + ".")


@skill("reminder_cancel", "cancel*5 reminder*5", "delete*5 reminder*5", "remove*5 reminder*5",
       "forget*5 reminder*5")
def s_reminder_cancel(ctx):
    e = _pick_item("reminder", ctx.text)
    if not e:
        return say("no_reminder_to_cancel")
    cal_remove(e["id"])
    return say("reminder_cancel", what=e["title"])


@skill("alarm", "set*3 alarm*7", "alarm*10", "wake*4 me*2 up*4", "set*3 alarm*5 for*2")
def s_alarm(ctx):
    when, has_time, rest = parse_when(ctx.text, prefer_am=True)
    if not when or not has_time:
        return say("ask_alarm")
    # "set a priority alarm for 7" / "important alarm": suona piu' forte
    priority = bool(re.search(r"\b(priority|important|urgent|loud)\b", ctx.text.lower()))
    # "every day at 7", "on weekdays", "every monday and friday": si ripete
    repeat = parse_repeat(ctx.text)
    if repeat:
        when = next_repeat(when, repeat, datetime.datetime.now())
    cal_add("alarm", "alarm", when, all_day=False, priority=priority, repeat=repeat)
    return say("alarm_set_priority" if priority else "alarm_set", t=f"{when:%H:%M}",
               day=repeat_words(repeat) if repeat else day_words(when.date()))


# "turn off" senza "alarm" valeva 6 e cancellava TUTTE le sveglie ("turn off the lights", "turn it off"): ora la
# parola "alarm" pesa di piu' e "turn off" da solo resta sotto la soglia (19/12/2026)
@skill("alarm_cancel", "cancel*5 alarm*5", "delete*5 alarm*5", "stop*4 alarm*6", "turn*2 off*2 alarm*6",
       "no*4 alarm*6", "remove*5 alarm*5", "alarm*5 off*5", "turn*2 off*3 alarms*5", "switch*2 off*3 alarm*5",
       "off*3 my*2 alarms*5")
def s_alarm_cancel(ctx):
    items = cal_items("alarm")
    if not items:
        return say("no_alarm")
    low = ctx.text.lower()
    # 19/12/2026: "cancel the alarm" con piu' sveglie toglieva tutto. Ora: "all/alarms" = tutte,
    # "cancel the 7 o'clock alarm" = quelle a quell'ora, "cancel the alarm" = solo la prossima
    if not re.search(r"\b(all|every|alarms|both)\b", low) and len(items) > 1:
        try:
            when, has_time, _ = parse_when(ctx.text, prefer_am=True)
        except Exception:
            when, has_time = None, False
        if has_time and when:
            hit = [e for e in items if (e_dt(e).hour, e_dt(e).minute) == (when.hour, when.minute)]
            if not hit:
                return say("alarm_none_at", at=f"{when:%H:%M}")
        else:
            hit = items[:1]
        for e in hit:
            cal_remove(e["id"])
        left = len(items) - len(hit)
        return say("alarm_cancel_one", at=f"{e_dt(hit[0]):%H:%M}", n=left,
                   s="" if left == 1 else "s")
    for e in items:
        cal_remove(e["id"])
    return say("alarm_cancel")


@skill("alarm_list", "what*3 alarms*7", "my*3 alarm*7", "alarms*10", "when*3 alarm*7", "do*2 i*1 have*3 alarm*4",
       "any*4 alarm*6")
def s_alarm_list(ctx):
    items = cal_items("alarm")
    if not items:
        return say("no_alarm")
    return say("alarm_list", list=join_and([f"{e_dt(e):%H:%M} " + (repeat_words(e["repeat"]) if e.get("repeat")
                                                                   else day_words(e_date(e))) for e in items]))


# ===========================================================================
#  ORE NEL MONDO E CONVERSIONI (riconosciute anche senza punti: vedi DETECTORS)
# ===========================================================================
CITIES = {
    "london": "Europe/London", "paris": "Europe/Paris", "berlin": "Europe/Berlin", "madrid": "Europe/Madrid",
    "rome": "Europe/Rome", "italy": "Europe/Rome", "amsterdam": "Europe/Amsterdam", "lisbon": "Europe/Lisbon",
    "stockholm": "Europe/Stockholm", "helsinki": "Europe/Helsinki", "finland": "Europe/Helsinki",
    "athens": "Europe/Athens", "moscow": "Europe/Moscow", "istanbul": "Europe/Istanbul", "cairo": "Africa/Cairo",
    "dubai": "Asia/Dubai", "mumbai": "Asia/Kolkata", "delhi": "Asia/Kolkata", "india": "Asia/Kolkata",
    "bangkok": "Asia/Bangkok", "singapore": "Asia/Singapore", "hong kong": "Asia/Hong_Kong",
    "beijing": "Asia/Shanghai", "shanghai": "Asia/Shanghai", "china": "Asia/Shanghai", "seoul": "Asia/Seoul",
    "korea": "Asia/Seoul", "tokyo": "Asia/Tokyo", "japan": "Asia/Tokyo", "sydney": "Australia/Sydney",
    "australia": "Australia/Sydney", "new york": "America/New_York", "miami": "America/New_York",
    "toronto": "America/Toronto", "chicago": "America/Chicago", "los angeles": "America/Los_Angeles",
    "san francisco": "America/Los_Angeles", "california": "America/Los_Angeles", "mexico city": "America/Mexico_City",
    "sao paulo": "America/Sao_Paulo", "brazil": "America/Sao_Paulo", "rio": "America/Sao_Paulo",
    "buenos aires": "America/Argentina/Buenos_Aires",
}


def _city_in(text):
    low = " " + re.sub(r"[^a-z ]", " ", text.lower()) + " "
    for c in sorted(CITIES, key=len, reverse=True):
        if f" {c} " in low:
            return c
    return None


@skill("world_time", "time*6 in*2 tokyo*2", "time*6 in*2 new*1 york*1", "world*5 clock*5", "time*6 zone*4")
def s_world_time(ctx):
    from zoneinfo import ZoneInfo
    c = _city_in(ctx.text)
    if not c:
        return say("ask_city")
    there = datetime.datetime.now(ZoneInfo(CITIES[c]))
    here = datetime.datetime.now().astimezone()
    diff = round((there.utcoffset() - here.utcoffset()).total_seconds() / 3600)
    rel = "the same time as here" if diff == 0 else f"{abs(diff)} hour{'s' if abs(diff) > 1 else ''} " + \
        ("ahead" if diff > 0 else "behind")
    return say("world_time", t=f"{there:%H:%M}", city=c.title(), rel=rel)


UNITS = {   # alias -> (dimensione, fattore verso l'unita' base)
    "km": ("len", 1000), "kilometer": ("len", 1000), "kilometre": ("len", 1000), "kilometers": ("len", 1000),
    "kilometres": ("len", 1000), "mile": ("len", 1609.344), "miles": ("len", 1609.344),
    "m": ("len", 1), "meter": ("len", 1), "metre": ("len", 1), "meters": ("len", 1), "metres": ("len", 1),
    "cm": ("len", 0.01), "centimeter": ("len", 0.01), "centimeters": ("len", 0.01), "centimetres": ("len", 0.01),
    "mm": ("len", 0.001), "millimeters": ("len", 0.001), "millimetres": ("len", 0.001),
    "foot": ("len", 0.3048), "feet": ("len", 0.3048), "ft": ("len", 0.3048),
    "inch": ("len", 0.0254), "inches": ("len", 0.0254), "yard": ("len", 0.9144), "yards": ("len", 0.9144),
    "kg": ("mass", 1), "kilo": ("mass", 1), "kilos": ("mass", 1), "kilogram": ("mass", 1), "kilograms": ("mass", 1),
    "g": ("mass", 0.001), "gram": ("mass", 0.001), "grams": ("mass", 0.001),
    "pound": ("mass", 0.45359237), "pounds": ("mass", 0.45359237), "lb": ("mass", 0.45359237),
    "lbs": ("mass", 0.45359237), "ounce": ("mass", 0.0283495), "ounces": ("mass", 0.0283495),
    "oz": ("mass", 0.0283495), "stone": ("mass", 6.35029),
    "liter": ("vol", 1), "litre": ("vol", 1), "liters": ("vol", 1), "litres": ("vol", 1), "l": ("vol", 1),
    "ml": ("vol", 0.001), "milliliters": ("vol", 0.001), "millilitres": ("vol", 0.001),
    "gallon": ("vol", 3.78541), "gallons": ("vol", 3.78541), "cup": ("vol", 0.24), "cups": ("vol", 0.24),
    "celsius": ("temp", "C"), "centigrade": ("temp", "C"), "fahrenheit": ("temp", "F"), "kelvin": ("temp", "K"),
    "kb": ("data", 1e-6), "kilobytes": ("data", 1e-6), "mb": ("data", 1e-3), "megabytes": ("data", 1e-3),
    "gb": ("data", 1), "gigabytes": ("data", 1), "gigs": ("data", 1), "tb": ("data", 1000), "terabytes": ("data", 1000),
    "kmh": ("speed", 1), "kph": ("speed", 1), "mph": ("speed", 1.609344),
}
_U = "|".join(sorted((re.escape(u) for u in UNITS), key=len, reverse=True))
CONVERT_A = re.compile(rf"(-?\d+(?:\.\d+)?) ?(?:degrees? )?({_U})\b.*?\b(?:to|in|into) (?:degrees? )?({_U})\b")
CONVERT_B = re.compile(rf"\bhow many ({_U})\b.*?\b(?:is|are|in) (-?\d+(?:\.\d+)?) ?(?:degrees? )?({_U})\b")


def _conv_prep(text):
    low = text.lower().replace("km/h", "kmh").replace("°", " degrees ")
    low = re.sub(r"(\d),(\d{3})\b", r"\1\2", low)
    return words_to_digits(low)


def find_conversion(text):
    t = _conv_prep(text)
    if m := CONVERT_A.search(t):
        return float(m.group(1)), m.group(2), m.group(3)
    if m := CONVERT_B.search(t):
        return float(m.group(2)), m.group(3), m.group(1)
    return None


def _temp(v, a, b):
    c = v if a == "C" else (v - 32) * 5 / 9 if a == "F" else v - 273.15
    return c if b == "C" else c * 9 / 5 + 32 if b == "F" else c + 273.15


@skill("convert", "convert*10", "conversion*10", "how*2 many*2 miles*6", "how*2 many*2 kilometers*6",
       "how*2 many*2 pounds*6", "how*2 many*2 kilos*6", "fahrenheit*10", "celsius*10")
def s_convert(ctx):
    found = find_conversion(ctx.text)
    if not found:
        return say("convert_fail")
    v, a, b = found
    (da, fa), (db, fb) = UNITS[a], UNITS[b]
    if da != db:
        return say("convert_mismatch", a=a, b=b)
    res = _temp(v, fa, fb) if da == "temp" else v * fa / fb
    nice = f"{res:.1f}".rstrip("0").rstrip(".") if abs(res) >= 10 else f"{res:.2f}".rstrip("0").rstrip(".")
    return say("convert", v=fmt(v), a=a, res=nice, b=b)


def detect(text):
    """Riconoscimenti sicuri prima del sistema a punti (ore nel mondo, conversioni)."""
    low = text.lower()
    geo = detect_geo(text)
    if geo:
        return geo
    if re.search(r"\btime\b", low) and _city_in(low):
        return "world_time"
    if find_conversion(text):
        return "convert"
    m = detect_mute(text)
    if m:
        return m
    # 26/11/2026: Whisper scrive spesso "timer" come "time" ("Time for five minutes.",
    # "for a time of five minutes"): con una durata e senza domande sull'ora e' un timer
    if re.search(r"\btime\b", low) and duration_seconds(text) and not re.search(
            r"\b(what|when|how|left|remain\w*|remind\w*|alarm|shut\w*|turn|power|record\w*|clip|ago|last|"
            r"every|each|times|next|until|till|since|screen|play\w*)\b", low):
        return "timer"
    if re.search(r"^(see you|see ya|goodbye|bye bye)\b", low):
        return "leaving"                      # "see you next time" non e' l'ora (19/12/2026)
    if re.search(r"^(is it|is today|it is|today is)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", low):
        return "day"                          # "is it Saturday today?" (19/12/2026)
    if not WINDOWS and detect_close(text):
        return "close_app"
    import echo_pc                            # controllo del PC: giochi, finestre, tastiera, spegnimento
    pc = echo_pc.detect(text)
    if pc:
        return pc
    if detect_weather_rank(low) and not re.search(r"\b(remind|alarm|calendar|cpu|gpu|pc|computer)\b", low):
        return "weather_rank"
    if detect_weather_day(low):
        return "weather_tomorrow"
    try:
        toks = math_tokens(text)
        if sum(t[0].isdigit() for t in toks) >= 1 and any(t in ("+", "-", "*", "/", "**", "%", "sqrt") for t in toks) \
                and calculate(text):
            return "math"
    except Exception:
        pass
    return None


# ===========================================================================
#  MUSICA (in piu'), APP E SCHERMO
# ===========================================================================
def _player(*args):
    return sh(["playerctl", *args])


@skill("shuffle", "shuffle*10", "shuffle*5 on*5", "shuffle*5 off*5", "random*4 order*6")
def s_shuffle(ctx):
    _player("shuffle", "Toggle")
    state = _player("shuffle")
    return say("shuffle", state=state.lower()) if state else say("player_unsupported")


@skill("loop", "loop*10", "repeat*4 song*6", "repeat*4 this*2 song*4", "loop*5 song*5", "on*3 repeat*7")
def s_loop(ctx):
    current = _player("loop")
    if not current:
        return say("player_unsupported")
    new = "None" if current == "Track" else "Track"
    _player("loop", new)
    return say("loop_on" if new == "Track" else "loop_off")


@skill("seek_fwd", "skip*3 forward*7", "fast*4 forward*6", "forward*10", "seconds*4 forward*6", "jump*4 ahead*6")
def s_seek_fwd(ctx):
    n = numbers(ctx.text)
    sec = int(n[0]) if n else 10
    _player("position", f"{sec}+")
    return say("seek_fwd", s=sec)


@skill("seek_back", "rewind*10", "go*2 back*3 seconds*5", "back*4 seconds*6", "seconds*4 back*6", "jump*4 back*6")
def s_seek_back(ctx):
    n = numbers(ctx.text)
    sec = int(n[0]) if n else 10
    _player("position", f"{sec}-")
    return say("seek_back", s=sec)


@skill("restart_song", "restart*5 song*5", "from*3 beginning*7", "start*4 over*6", "song*4 again*6",
       "play*3 again*7", "from*4 the*1 start*5", "start*4 song*3 again*3", "song*3 from*3 start*4")
def s_restart_song(ctx):
    _player("position", "0")
    return say("restart_song")


@skill("play_something", "play*4 something*6", "put*3 music*4 on*3", "some*3 music*7", "i*2 want*3 music*5")
def s_play_something(ctx):
    import echo_pc
    return echo_pc.s_random_playlist(ctx)


_CLOSE_RE = re.compile(r"^(?:(?:hey|ok|okay|echo|can you|could you|would you|please)\s+)*(?:close|quit|exit|kill|terminate|shut|get rid of)\s+"
                       r"(?:down\s+)?(?:the |my )?(.+?)(?:\s+(?:please|for me|now|app|application))?$")


def close_target(text):
    m = _CLOSE_RE.match(" ".join(re.sub(r"[^a-z0-9 ]+", " ", text.lower().replace("'", "")).split()))
    return m.group(1) if m else ""


def detect_close(text):
    """"quit Discord", "kill Telegram", "exit OBS": close_app solo se il nome e' un'app conosciuta (19/12/2026)."""
    t = close_target(text)
    if not t or re.match(r"(up|down|it down|the pc|pc|computer|the computer|everything|all|quiz|the quiz)$", t):
        return None
    if any(re.search(rf"\b{a}\b", t) for a in APP_CLASSES):
        return "close_app"
    import echo_pc
    return "close_app" if echo_pc.find_app(t) else None


APP_CLASSES = {"discord": "discord", "firefox": "firefox", "browser": "firefox", "steam": "steam",
               "whatsapp": "zapzap", "zapzap": "zapzap", "signal": "signal", "obs": "obs", "files": "nemo", "terminal": "terminal",
               "calculator": "calculator", "editor": "xed"}


@skill("close_app", "close*5 discord*5", "close*5 firefox*5", "close*5 steam*5", "close*5 whatsapp*5",
       "close*5 obs*5", "close*5 signal*5", "close*5 window*5", "quit*5 discord*5", "quit*5 steam*5", "close*5 browser*5",
       "close*5 this*5", "close*5 files*5", "close*5 terminal*5")
def s_close_app(ctx):
    low = ctx.text.lower()
    app = next((a for a in APP_CLASSES if re.search(rf"\b{a}\b", low)), None)
    if not app:
        import echo_pc
        target = close_target(ctx.text)
        if target in ("", "this", "it", "that", "window", "this window", "the window", "that window", "current window",
                      "the current window", "this app", "that app"):
            sh(["wmctrl", "-c", ":ACTIVE:"])        # "close this window": solo se lo si dice (prima anche "close X")
            return say("close_window")
        hit = echo_pc.find_app(target)
        if not hit:
            return say("launch_unknown", name=target)
        _, name, _, wm = hit
        wins = [ln for ln in sh(["wmctrl", "-l", "-x"]).splitlines() if wm and wm.split()[0] in ln.lower()]
        if not wins:
            return say("not_open", label=name)
        for ln in wins:
            sh(["wmctrl", "-i", "-c", ln.split()[0]])
        return say("close_app", label=name)
    closed = 0
    for _ in range(6):
        if not any(APP_CLASSES[app] in line.lower() for line in sh(["wmctrl", "-l", "-x"]).splitlines()):
            break
        sh(["wmctrl", "-x", "-c", APP_CLASSES[app]])
        closed += 1
        time.sleep(0.3)
    return say("close_app" if closed else "not_open", label=app.title())


@skill("screen", "refresh*5 rate*5", "resolution*10", "monitor*4 info*6", "screen*4 resolution*6",
       "how*3 many*3 hertz*4", "hertz*10")
def s_screen(ctx):
    out = sh(["xrandr", "--current"])
    for line in out.splitlines():
        if "*" in line:
            res = line.split()[0].replace("x", " by ")
            hz = re.search(r"([\d.]+)\*", line)
            return say("screen", res=res, hz=round(float(hz.group(1))) if hz else "unknown")
    return say("err_check")


@skill("empty_trash", "empty*5 trash*5", "empty*5 bin*5", "clear*5 trash*5", "empty*5 recycle*3 bin*2")
def s_empty_trash(ctx):
    sh(["gio", "trash", "--empty"])
    return say("empty_trash")


@skill("time_until", "how*3 long*3 until*4", "time*3 until*7", "how*3 much*2 time*2 until*3")
def s_time_until(ctx):
    when, has_time, _ = parse_when(ctx.text)
    if not when:
        if "midnight" in ctx.text.lower():
            when = datetime.datetime.combine(datetime.date.today() + datetime.timedelta(days=1), datetime.time())
        else:
            return say("ask_until")
    left = (when - datetime.datetime.now()).total_seconds()
    if left <= 0:
        return say("time_passed")
    return say("time_until", d=say_duration(left + 30), t=f"{when:%H:%M}")


# ===========================================================================
#  GEOGRAFIA: capitali, continenti, monete, regioni italiane, record, quiz
#  (i dati stanno in echo_geo.py; le domande si riconoscono in detect())
# ===========================================================================
import unicodedata  # noqa: E402
from difflib import SequenceMatcher  # noqa: E402

import echo_geo as GEO  # noqa: E402


def _gn(text):
    t = unicodedata.normalize("NFD", text.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return " " + re.sub(r"[^a-z0-9]+", " ", t).strip() + " "


def _index(pairs):
    return sorted(((_gn(a).strip(), v) for a, v in pairs if _gn(a).strip()), key=lambda x: -len(x[0]))


COUNTRY_INDEX = _index([(a, c) for c in GEO.COUNTRIES for a in [c[0]] + c[5]])
CAPITAL_INDEX = _index([(a, c) for c in GEO.COUNTRIES for a in [c[1]] + c[6]])
REGION_INDEX = _index([(a, r) for r in GEO.ITALIAN_REGIONS for a in [r[0]] + r[2]])
QUIZ_POOL = [c for c in GEO.COUNTRIES if c[0] not in GEO.NOT_UN_COUNT]


def _find(index, text, fuzzy=True):
    t = _gn(text)
    for alias, item in index:
        if f" {alias} " in t:
            return item
    if not fuzzy:
        return None
    words = t.split()
    grams = {" ".join(words[i:i + n]) for n in (1, 2, 3) for i in range(len(words) - n + 1)}
    best, best_r = None, 0.0
    for alias, item in index:
        if len(alias) < 5:
            continue
        for g in grams:
            if abs(len(g) - len(alias)) > 3:
                continue
            r = SequenceMatcher(None, g, alias).ratio()
            if r > best_r:
                best, best_r = item, r
    return best if best_r >= 0.85 else None


def find_country(text, fuzzy=True):
    return _find(COUNTRY_INDEX, text, fuzzy)


def find_capital(text, fuzzy=True):
    return _find(CAPITAL_INDEX, text, fuzzy)


def find_region(text):
    return _find(REGION_INDEX, text, fuzzy=False)


def find_fact(text):
    t = _gn(text)
    for key, (keys, _) in GEO.WORLD_FACTS.items():
        if any(f" {_gn(k).strip()} " in t for k in keys):
            return key
    return None


def _with_note(text, c):
    return text + (" " + c[4] if c[4] else "")


# --- quiz sulle capitali
QUIZ = {"active": False, "country": None, "right": 0, "total": 0, "asked": set(), "at": 0.0, "pool": []}
QUIZ_LEN = 10
QUIZ_TIMEOUT = 300
QUIZ_SKIP = re.compile(r"\b(pass|skip|don ?t know|no idea|not sure|i give up|next)\b")
QUIZ_STOP = re.compile(r"\b(stop|end|quit|finish|enough)\b.*\b(quiz|game)\b|\b(stop|enough|quit)\b$")


def quiz_active():
    if QUIZ["active"] and time.time() - QUIZ["at"] > QUIZ_TIMEOUT:
        QUIZ["active"] = False
    return QUIZ["active"]


def _quiz_next():
    left = [c for c in QUIZ["pool"] if c[0] not in QUIZ["asked"]] or QUIZ["pool"]
    c = random.choice(left)
    QUIZ.update(country=c, at=time.time())
    QUIZ["asked"].add(c[0])
    return say("quiz_ask", country=c[0])


def _quiz_end():
    QUIZ["active"] = False
    return say("quiz_end", right=QUIZ["right"], total=QUIZ["total"])


@skill("geo_quiz", "capital*6 quiz*4", "quiz*6 me*4", "geography*5 quiz*5", "quiz*10", "test*4 me*2 capitals*4",
       "capitals*6 game*4")
def s_geo_quiz(ctx):
    low = ctx.text.lower()
    conts = {"europ": GEO.E, "africa": GEO.AF, "asia": GEO.AS, "north america": GEO.NA, "south america": GEO.SA,
             "oceania": GEO.OC, "australia": GEO.OC}
    cont = next((v for k, v in conts.items() if k in low), None)
    pool = [c for c in QUIZ_POOL if not cont or c[2] == cont]
    QUIZ.update(active=True, right=0, total=0, asked=set(), pool=pool)
    return say("quiz_start") + " " + _quiz_next()


@skill("geo_answer", "pass*10 quiz*0", "skip*4 question*6", "i*2 don*3 t*1 know*4")
def s_geo_answer(ctx):
    if not quiz_active():
        return say("quiz_none")
    t = _gn(ctx.text)
    c = QUIZ["country"]
    if QUIZ_STOP.search(t.strip()):
        return _quiz_end()
    QUIZ["total"] += 1
    answers = [_gn(a).strip() for a in [c[1]] + c[6]]
    words = t.split()
    grams = {" ".join(words[i:i + n]) for n in (1, 2, 3, 4) for i in range(len(words) - n + 1)}
    good = any(f" {a} " in t for a in answers) or any(
        SequenceMatcher(None, g, a).ratio() >= 0.8 for g in grams for a in answers if len(a) >= 4)
    if good:
        QUIZ["right"] += 1
        reply = say("quiz_right", capital=c[1])
    elif QUIZ_SKIP.search(t):
        reply = say("quiz_skip", capital=c[1], country=c[0])
    else:
        reply = say("quiz_wrong", capital=c[1], country=c[0])
    if QUIZ["total"] >= QUIZ_LEN:
        return reply + " " + _quiz_end()
    return reply + " " + _quiz_next()


@skill("geo_quiz_stop", "stop*5 quiz*5", "end*5 quiz*5", "quit*5 quiz*5", "enough*5 quiz*5")
def s_geo_quiz_stop(ctx):
    return _quiz_end() if quiz_active() else say("quiz_none")


# --- domande (riconosciute da detect, non dai punti)
@skill("geo_capital", "capital*10")
def s_geo_capital(ctx):
    r = find_region(ctx.text)
    c = find_country(ctx.text)
    if r and not (c and c[0] != "Italy" and _gn(c[0]).strip() in _gn(ctx.text)):
        return say("geo_region", capital=r[1], region=r[0])
    if not c:
        return say("geo_unknown")
    return _with_note(say("geo_capital", capital=c[1], country=c[0]), c)


@skill("geo_reverse", "capital*5 which*3 country*2")
def s_geo_reverse(ctx):
    c = find_capital(ctx.text)
    if not c:
        return say("geo_unknown")
    return _with_note(say("geo_reverse", capital=c[1], country=c[0], continent=c[2]), c)


@skill("geo_continent", "continent*10", "which*3 continent*7")
def s_geo_continent(ctx):
    c = find_country(ctx.text)
    return say("geo_continent", country=c[0], continent=c[2]) if c else say("geo_unknown")


@skill("geo_currency", "currency*10", "what*3 money*7")
def s_geo_currency(ctx):
    c = find_country(ctx.text)
    return say("geo_currency", country=c[0], currency=c[3]) if c else say("geo_unknown")


@skill("geo_fact", "largest*5 country*5", "smallest*5 country*5", "highest*5 mountain*5", "longest*5 river*5",
       "largest*5 ocean*5", "largest*5 desert*5", "how*2 many*3 countries*5", "how*2 many*3 continents*5",
       "largest*5 lake*5", "largest*5 island*5", "tallest*5 building*5", "deepest*5 point*5", "biggest*5 city*5")
def s_geo_fact(ctx):
    key = find_fact(ctx.text)
    if not key:
        return say("geo_unknown")
    return random.choice(GEO.WORLD_FACTS[key][1])


def detect_geo(text):
    """Le domande di geografia: hanno nomi di paesi e citta', quindi le riconosco qui."""
    t = _gn(text)
    if quiz_active():
        if QUIZ_STOP.search(t.strip()):
            return "geo_quiz_stop"
        if QUIZ_SKIP.search(t) or find_capital(text):
            return "geo_answer"         # (una risposta che non e' nessun comando la passa echo_voice.py)
    if re.search(r" (capital|capitals|capitol|capoluogo) ", t) and re.search(r" (quiz|test me|game) ", t):
        return "geo_quiz"
    if find_fact(text):
        return "geo_fact"
    if re.search(r" (capital|capitol|capoluogo) ", t):
        if re.search(r" (which|what) (country|nation) ", t) or re.search(r" is (the )?capital of (which|what) ", t):
            return "geo_reverse"
        if find_region(text) or find_country(text):
            return "geo_capital"
        if find_capital(text):
            return "geo_reverse"
        return "geo_capital"
    if re.search(r" (continent|part of the world) ", t) and find_country(text):
        return "geo_continent"
    if re.search(r" (currency|money|pay with|pay in) ", t) and find_country(text):
        return "geo_currency"
    if re.search(r" (where is|where s|where are) ", t):
        if find_country(text, fuzzy=False):
            return "geo_continent"
        if find_capital(text, fuzzy=False):
            return "geo_reverse"
    return None


def screen_extras():
    """Per il reattore sull'Echo: timer in corso e prossimo promemoria/sveglia/appuntamento (entro 1 ora)."""
    now = time.time()
    timers = [{"label": t["label"], "start": t.get("start", now), "end": t["end"]}
              for t in list(TIMERS) if t["end"] > now]
    upcoming, alarms, reminders, events = None, [], [], []
    try:
        # tutte le sveglie e i promemoria futuri, per la scheda Timers dell'Echo
        for kind, out in (("alarm", alarms), ("reminder", reminders)):
            for e in cal_items(kind):
                if not e["all_day"] and not e["done"]:
                    out.append({"id": e["id"], "title": e["title"], "at": e_dt(e).timestamp(),
                                "priority": bool(e.get("priority")), "repeat": clean_repeat(e.get("repeat"))})
        # appuntamenti (anche "tutto il giorno") dei prossimi 60 giorni, per la scheda Agenda dell'Echo
        limit = datetime.datetime.now() + datetime.timedelta(days=60)
        for e in cal_items("event"):
            if e_dt(e) <= limit:
                events.append({"id": e["id"], "title": e["title"], "at": e_dt(e).timestamp(), "all_day": e["all_day"]})
    except Exception:
        pass
    try:
        soon = []
        for kind in ("reminder", "alarm", "event"):
            for e in cal_items(kind):
                if e["all_day"]:
                    continue
                when = e_dt(e).timestamp()
                if now <= when <= now + 3600:
                    soon.append({"kind": kind, "title": e["title"], "at": when})
        if soon:
            upcoming = min(soon, key=lambda x: x["at"])
    except Exception:
        pass
    import echo_pc
    sd = echo_pc.SHUTDOWN
    shutdown = {"start": sd["start"], "end": sd["at"]} if sd["at"] > now else None
    try:
        dnd = echo_pc.dnd_active()
    except Exception:
        dnd = False
    return {"timers": sorted(timers, key=lambda t: t["end"]), "upcoming": upcoming,
            "alarms": alarms, "reminders": reminders, "events": events, "shutdown": shutdown, "dnd": dnd}


def setup(speak=None, ring=None, log=None, alarm=None, timer=None):
    """Avvia il necessario in sottofondo: notifiche, aggiornamenti, calendario."""
    HOOKS["ring"] = ring
    HOOKS["alarm"] = alarm
    HOOKS["timer"] = timer
    if log:
        HOOKS["log"] = log
    threading.Thread(target=_watch_notifications, daemon=True).start()
    if speak:
        threading.Thread(target=_watch_calendar, args=(speak,), daemon=True).start()
        _restore_timers(speak)

    def refresh_updates():
        while True:
            try:
                updates_count(refresh=True)
            except Exception:
                pass
            time.sleep(3600)
    threading.Thread(target=refresh_updates, daemon=True).start()


# ---------------------------------------------------------------------------
# Windows (02/12/2026): letture del PC con le librerie di Windows (echo_win.py), il resto passa da EchoPad,
# che su Windows sa gia' aprire app, comandare la musica, bloccare e spegnere il PC.
# Le abilita' che li' non hanno ancora un modo rispondono "windows_unsupported".
# ---------------------------------------------------------------------------
WIN_UNSUPPORTED = X11_INTENTS | {"screenshot", "empty_trash", "screen", "vol_set", "updates", "clip_read",
                                 "dnd_on", "dnd_off", "open_terminal", "open_editor", "open_monitor",
                                 "brightness"}     # luminosita' del monitor: diceva "I need ddcutil" (19/12/2026)

if WINDOWS:
    import echo_win

    def cpu_temp():
        """Windows la da' solo con un driver: la legge EchoPad da LibreHardwareMonitor, se e' aperto."""
        return ((echopad_json("/api/status") or {}).get("temps") or {}).get("cpu")

    def cpu_usage():
        i1, t1 = echo_win.cpu_times()
        time.sleep(0.3)
        i2, t2 = echo_win.cpu_times()
        return round(100 * (1 - (i2 - i1) / max(1, t2 - t1)))

    def ram():
        total, avail = echo_win.memory()
        return round((total - avail) / 2 ** 30, 1), round(total / 2 ** 30), round(100 * (total - avail) / total)

    def uptime():
        return echo_win.uptime()

    def top_process(sort="%cpu"):
        """Il programma che usa piu' CPU o RAM, da EchoPad (scheda "chi usa la CPU")."""
        items = (echopad_json("/api/procs") or {}).get("procs") or []      # i 10 che usano piu' CPU
        key = "cpu" if sort == "%cpu" else "mem"
        items = [i for i in items if i.get(key) is not None]
        if not items:
            return None, 0
        top = max(items, key=lambda i: i[key])
        val = top[key] if key == "cpu" else 100 * top[key] * 2 ** 20 / max(1, echo_win.memory()[0])   # MB -> %
        return top.get("name"), float(val)

    def ping(host="1.1.1.1"):
        out = sh(["ping", "-n", "1", "-w", "2000", host], timeout=4)
        m = re.search(r"[=<]\s*([\d.]+)\s*ms", out)
        return round(float(m.group(1))) if m else None

    def running(name):
        out = sh(["tasklist", "/FO", "CSV", "/NH"]).lower()
        return name.lower() in out

    def cpu_name():
        name = re.sub(r"\((R|TM)\)", "", echo_win.cpu_name() or "processor")
        return " ".join(re.sub(r"\s+(\d+-Core Processor|CPU @.*|with Radeon.*)$", "", name).split())

    def updates_count(refresh=False):
        return None

    def unread_from_titles():
        return {}

    def _watch_notifications():
        """Le notifiche le legge gia' EchoPad (centro notifiche di Windows): Echo gliele chiede ogni 10 s."""
        last = None
        while True:
            items = (echopad_json("/api/notifications") or {}).get("items")
            if items is not None:
                new = [i for i in items if last is not None and i["id"] > last]
                last = max([i["id"] for i in items] + [last or 0])
                with NOTES_LOCK:
                    for i in reversed(new):
                        NOTES.append((i.get("t") or time.time(), i.get("name") or i.get("app", ""), i.get("title", "")))
                    del NOTES[:-200]
            time.sleep(10)

    def _win_skill(name, fn):
        SKILLS[name] = (SKILLS[name][0], fn)

    def _pc(action):
        return echopad_json("/api/pc/" + action, "POST") is not None

    def volume():
        """(volume generale %, muto), da EchoPad (Core Audio)."""
        st = echopad_json("/api/pc") or {}
        return st.get("volume"), bool(st.get("muted"))

    def _set_mute(on):
        """Muto generale con EchoPad: prima usava wpctl anche qui, quindi diceva "Silence." senza fare niente (19/12/2026)."""
        return bool((echopad_json(f"/api/pc/mute?name={1 if on else 0}", "POST") or {}).get("ok"))

    def _vol_set(ctx):
        n = numbers(ctx.text)
        if not n:
            return say("ask_volume")
        v = max(0, min(100, n[0]))
        ok = (echopad_json(f"/api/pc/volume?name={v}", "POST") or {}).get("ok")
        return say("vol_set", v=fmt(v)) if ok else say("err_echopad")

    _win_skill("vol_set", _vol_set)
    _cpu_temp_skill = SKILLS["cpu_temp"][1]
    _win_skill("cpu_temp", lambda ctx: _cpu_temp_skill(ctx) if cpu_temp() is not None else say("err_cpu_windows"))
    WIN_UNSUPPORTED.discard("vol_set")
    _win_skill("lock", lambda ctx: say("lock") if _pc("lock") else say("err_echopad"))
    _win_skill("processes", lambda ctx: say("processes", n=echo_win.process_count()))
    _win_skill("system_info", lambda ctx: say("system_info", desc=echo_win.os_name(),
                                               kernel=__import__("platform").version()))
    _win_skill("open_steam", _launch(["steam", "steam://open/main"], "Steam"))
    _win_skill("open_calculator", _launch(["calc.exe"], "the calculator"))
    _win_skill("open_editor", _launch(["notepad.exe"], "Notepad"))
    _win_skill("open_monitor", _launch(["taskmgr.exe"], "the Task Manager"))
    _win_skill("open_terminal", _launch(["wt.exe"], "a terminal"))
    WIN_UNSUPPORTED -= {"open_editor", "open_monitor", "open_terminal"}

import echo_pc  # noqa: E402,F401  (registra le abilita' di controllo del PC)
