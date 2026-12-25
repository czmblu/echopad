"""Echo: controllo diretto del PC.

OBS (registrazione e clip), giochi Steam per nome, luminosita' del monitor (DDC/CI),
accensione/spegnimento con conferma, non disturbare, finestre, appunti e tastiera.
Le abilita' si registrano in echo_skills.SKILLS come tutte le altre.
"""

import glob
import logging
import os
import random
import re
import shutil
import subprocess
import threading
import time
from difflib import SequenceMatcher

from echo_config import WINDOWS
from echo_skills import (APP_CLASSES, HOOKS, duration_seconds, echopad, echopad_json, launch, numbers, running, say,
                           say_duration, sh, skill)

CONF_DIR = os.path.expanduser("~/echo-voice")
CACHE_DIR = os.path.expanduser("~/.cache/echo-voice")


def _log(*a):
    try:
        HOOKS["log"](*a)
    except Exception:
        print(*a)


def _clean(text):
    """minuscolo, senza punteggiatura (come la sente Whisper: 'Geometry Dash.' -> 'geometry dash')."""
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", text.lower().replace("'", "")).split())


# ===========================================================================
#  OBS: registrazione e "clip that" (replay buffer), tramite obs-websocket
# ===========================================================================
OBS_CONF = os.path.join(CONF_DIR, "obs.conf")


def _obs_settings():
    cfg = {"host": "localhost", "port": "4455", "password": ""}
    try:
        for line in open(OBS_CONF):
            k, sep, v = line.strip().partition(":")
            if sep and k.strip().lower() in cfg:
                cfg[k.strip().lower()] = v.strip()
    except OSError:
        pass
    return cfg


class ObsError(Exception):
    pass


def _obs():
    """Collegamento a OBS. Solleva ObsError con la chiave della frase da dire."""
    try:
        import obsws_python as obs
    except ImportError:
        raise ObsError("obs_no_lib")
    logging.getLogger("obsws_python").setLevel(logging.CRITICAL)
    cfg = _obs_settings()
    try:
        return obs.ReqClient(host=cfg["host"], port=int(cfg["port"]), password=cfg["password"], timeout=3)
    except (ConnectionRefusedError, OSError, TimeoutError):
        raise ObsError("obs_closed")
    except Exception as e:
        _log("OBS:", repr(e))
        raise ObsError("obs_auth" if "auth" in repr(e).lower() else "obs_closed")


def _obs_call(fn):
    try:
        cl = _obs()
    except ObsError as e:
        return say(str(e))
    try:
        return fn(cl)
    except Exception as e:
        _log("OBS:", repr(e))
        return say("obs_error")
    finally:
        try:
            cl.disconnect()
        except Exception:
            pass


@skill("obs_rec_start", "start*5 recording*5", "record*10", "begin*4 recording*6", "recording*5 on*5",
       "hit*3 record*7")
def s_obs_rec_start(ctx):
    def go(cl):
        if cl.get_record_status().output_active:
            return say("obs_rec_already")
        cl.start_record()
        return say("obs_rec_start")
    return _obs_call(go)


@skill("obs_rec_stop", "stop*5 recording*5", "end*4 recording*6", "finish*4 recording*6", "recording*5 off*5",
       "stop*4 the*1 recording*5")
def s_obs_rec_stop(ctx):
    def go(cl):
        st = cl.get_record_status()
        if not st.output_active:
            return say("obs_rec_not")
        dur = getattr(st, "output_duration", 0) or 0
        cl.stop_record()
        return say("obs_rec_stop", d=say_duration(dur / 1000) if dur > 1000 else "a few seconds")
    return _obs_call(go)


# Due clip dallo stesso replay buffer di OBS (impostato a 5 minuti):
#   "clip that"       -> ultimi 30 secondi (OBS salva i 5 minuti, poi ffmpeg taglia la coda e cancella il resto)
#   "clip the level"  -> tutti e 5 i minuti (per i livelli di Geometry Dash)
SHORT_CLIP = int(os.environ.get("ECHO_CLIP_CORTA", "30"))       # secondi
_LONG_CLIP = re.compile(r"\b(long|full|whole|level|levels|five minutes?|5 minutes?|5 min|five min|"
                        r"last minutes|completion|run)\b")


def _last_replay(cl):
    try:
        return cl.get_last_replay_buffer_replay().saved_replay_path
    except Exception:
        return None


def _trim_clip(path, seconds):
    """Tiene solo gli ultimi `seconds` secondi del file salvato da OBS (senza ricodificare: istantaneo)."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg and WINDOWS:               # Windows (12/12/2026): quello del pacchetto imageio-ffmpeg
        try:
            import imageio_ffmpeg
            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            pass
    if not ffmpeg:
        _log("clip: ffmpeg missing, keeping the whole file")
        return
    base, ext = os.path.splitext(path)
    out = f"{base} ({seconds}s){ext}"
    try:
        r = subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-sseof", f"-{seconds}", "-i", path,
                            "-map", "0", "-c", "copy", out], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        _log("clip: cut failed", repr(e))
        return
    if r.returncode == 0 and os.path.getsize(out) > 0:
        os.remove(path)
        _log("clip saved:", out)
    else:
        _log("clip: cut failed, keeping the whole file:", r.stderr.strip()[-200:])


def _clip(ctx, long):
    def go(cl):
        try:
            active = cl.get_replay_buffer_status().output_active
        except Exception:
            return say("obs_no_buffer")
        if not active:
            try:
                cl.start_replay_buffer()          # da adesso registra in memoria: la prossima clip funziona
            except Exception:
                return say("obs_no_buffer")
            return say("obs_buffer_started")
        before = _last_replay(cl)
        cl.save_replay_buffer()
        if long:
            return say("obs_clip_long")

        def trim():                            # in sottofondo: Echo risponde subito
            path = None
            for _ in range(40):                 # OBS ci mette un attimo a scrivere il file
                time.sleep(0.5)
                try:
                    c2 = _obs()
                    path = _last_replay(c2)
                    c2.disconnect()
                except Exception:
                    path = None
                if path and path != before and os.path.exists(path):
                    break
            else:
                _log("clip: file saved by OBS not found")
                return
            size = -1
            for _ in range(20):                 # aspetta che il file smetta di crescere
                cur = os.path.getsize(path)
                if cur == size:
                    break
                size = cur
                time.sleep(0.5)
            _trim_clip(path, SHORT_CLIP)
        threading.Thread(target=trim, daemon=True).start()
        return say("obs_clip")
    return _obs_call(go)


@skill("obs_clip", "clip*10", "clip*6 that*4", "clip*6 it*4", "save*5 replay*5", "save*4 that*3 clip*3",
       "save*4 last*3 seconds*3")
def s_obs_clip(ctx):
    return _clip(ctx, long=bool(_LONG_CLIP.search(_clean(ctx.text))))


@skill("obs_clip_long", "long*5 clip*5", "clip*5 level*5", "clip*4 five*3 minutes*3", "clip*4 last*2 minutes*4",
       "full*5 clip*5", "save*3 level*7", "clip*4 the*1 run*5")
def s_obs_clip_long(ctx):
    return _clip(ctx, long=True)


@skill("obs_buffer_on", "start*4 replay*6", "replay*5 buffer*3 on*2", "enable*3 replay*7", "turn*2 on*2 replay*6")
def s_obs_buffer_on(ctx):
    def go(cl):
        if cl.get_replay_buffer_status().output_active:
            return say("obs_buffer_already")
        cl.start_replay_buffer()
        return say("obs_buffer_started")
    return _obs_call(go)


# ===========================================================================
#  Giochi Steam: "launch Geometry Dash", "play Subnautica"
# ===========================================================================
STEAM_ROOTS = ["~/.steam/debian-installation", "~/.steam/steam", "~/.local/share/Steam",
               "~/.var/app/com.valvesoftware.Steam/.local/share/Steam"]
if WINDOWS:
    STEAM_ROOTS = [os.path.expandvars(r"%ProgramFiles(x86)%\Steam"), os.path.expandvars(r"%ProgramFiles%\Steam")]
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as _k:
            STEAM_ROOTS.insert(0, winreg.QueryValueEx(_k, "SteamPath")[0])
    except OSError:
        pass
NOT_GAMES = re.compile(r"proton|steam linux runtime|steamworks|redistributable|steamvr|sniper|soldier|"
                       r"easy anti ?cheat|battleye", re.I)
_games = {"list": [], "at": 0}


def steam_games():
    """[(nome, appid)] dei giochi installati, letti dai file della libreria (aggiornati ogni 5 minuti)."""
    if _games["list"] and time.time() - _games["at"] < 300:
        return _games["list"]
    libs = set()
    for root in STEAM_ROOTS:
        root = os.path.expanduser(root)
        sa = os.path.join(root, "steamapps")
        if os.path.isdir(sa):
            libs.add(os.path.realpath(sa))
            try:
                vdf = open(os.path.join(sa, "libraryfolders.vdf"), errors="ignore").read()
                for p in re.findall(r'"path"\s+"([^"]+)"', vdf):
                    if os.path.isdir(os.path.join(p, "steamapps")):
                        libs.add(os.path.realpath(os.path.join(p, "steamapps")))
            except OSError:
                pass
    games = {}
    for lib in libs:
        for mf in glob.glob(os.path.join(lib, "appmanifest_*.acf")):
            try:
                txt = open(mf, errors="ignore").read()
            except OSError:
                continue
            name = re.search(r'"name"\s+"([^"]+)"', txt)
            appid = re.search(r'"appid"\s+"(\d+)"', txt)
            if name and appid and not NOT_GAMES.search(name.group(1)):
                games[appid.group(1)] = name.group(1)
    _games.update(list=sorted(((n, a) for a, n in games.items()), key=lambda x: x[0].lower()), at=time.time())
    return _games["list"]


def _game_score(query, name):
    q, n = _clean(query), _clean(re.sub(r"[™®©]", "", name))
    if not q:
        return 0.0
    if q == n:
        return 1.0
    short = _clean(re.split(r"[:\-–]", name)[0])          # "Subnautica: Below Zero" -> "subnautica"
    qw, nw = q.split(), n.split()
    if all(w in nw for w in qw):                           # "rainbow six" in "tom clancys rainbow six siege"
        return 0.9 - 0.01 * (len(nw) - len(qw))
    return max(SequenceMatcher(None, q, n).ratio(), SequenceMatcher(None, q, short).ratio())


def find_game(query):
    best = max(((_game_score(query, n), n, a) for n, a in steam_games()), default=None)
    return best if best and best[0] >= 0.75 else None


_LAUNCH_RE = re.compile(r"^(?:(?:hey|ok|okay|echo|can you|could you|would you|please|i want to|i wanna|lets|let s)\s+)*"
                        r"(launch|play|start|open|run|boot up|fire up|load|bring up)\s+(?:up\s+)?(?:the |my )?"
                        r"(.+?)(?:\s+(?:please|for me|on steam))?$")
_NOT_A_GAME = re.compile(r"\b(music|song|something|playlist|album|radio|again|recording|timer|cleaning|"
                         r"replay|quiz|discord|firefox|browser|obs|steam|whatsapp|files|terminal|"
                         # app che hanno gia' un loro comando (open_calculator, open_monitor...): 19/12/2026
                         r"signal|zapzap|calculator|system monitor|task manager|editor|notepad|internet|youtube|"
                         r"file manager|folder)\b")


def detect_game(text):
    m = _LAUNCH_RE.match(_clean(text))
    if not m or _NOT_A_GAME.search(m.group(2)):
        return None
    return "steam_game" if find_game(m.group(2)) else None


# ===========================================================================
#  Qualsiasi app installata (19/12/2026): "open Telegram", "launch Krita", "close GIMP"
# ===========================================================================
APP_DIRS = ["~/.local/share/applications", "~/.local/share/flatpak/exports/share/applications",
            "/var/lib/flatpak/exports/share/applications", "/usr/local/share/applications", "/usr/share/applications"]
_apps = {"list": [], "at": 0}
# app che Echo apre gia' con un suo comando (open_discord...) o che non sono "app" da aprire per nome
_APP_SKIP = re.compile(r"\b(echopad|echo voice|url handler|uninstall|settings daemon)\b", re.I)


def installed_apps():
    """[(nome, id del .desktop, classe della finestra)] delle app nel menu (aggiornate ogni 5 minuti)."""
    if WINDOWS:
        return []
    if _apps["list"] and time.time() - _apps["at"] < 300:
        return _apps["list"]
    found = {}
    for d in APP_DIRS:
        for f in glob.glob(os.path.join(os.path.expanduser(d), "*.desktop")):
            did = os.path.basename(f)[:-8]
            if did in found:
                continue                        # vale il primo (quelli dell'utente hanno la precedenza)
            try:
                txt = open(f, errors="ignore").read()
            except OSError:
                continue
            entry = txt.split("[Desktop Entry]", 1)[-1].split("\n[", 1)[0]
            kv = dict(re.findall(r"^([A-Za-z]+)=(.*)$", entry, re.M))
            if kv.get("Type", "Application") != "Application" or kv.get("NoDisplay") == "true" \
                    or kv.get("Hidden") == "true" or not kv.get("Name") or _APP_SKIP.search(kv.get("Name", "")):
                found[did] = None
                continue
            exe = os.path.basename((kv.get("Exec", "").split() or [""])[0])
            found[did] = (kv["Name"], did, (kv.get("StartupWMClass") or exe or did).lower())
    _apps.update(list=[v for v in found.values() if v], at=time.time())
    return _apps["list"]


def find_app(query):
    """(punti, nome, id, classe) dell'app che somiglia di piu' al nome detto, o None."""
    q = _clean(query)
    if not q or q in ("app", "apps", "application", "program", "it", "this", "that", "window", "the window"):
        return None
    best = None
    for name, did, wm in installed_apps():
        sc = max(_game_score(q, name), 0.95 if q == _clean(did.split(".")[-1]) else 0.0)
        if not best or sc > best[0]:
            best = (sc, name, did, wm)
    return best if best and best[0] >= 0.8 else None


def detect_app(text):
    m = _LAUNCH_RE.match(_clean(text))
    if not m or m.group(1) == "play" or _NOT_A_GAME.search(m.group(2)) or find_game(m.group(2)):
        return None
    return "open_app" if find_app(m.group(2)) else None


def launch_target(text):
    """Il nome dopo "launch/open/play..." se la frase e' proprio un "apri X"; "" altrimenti."""
    m = _LAUNCH_RE.match(_clean(text))
    if not m or _NOT_A_GAME.search(m.group(2)):
        return ""
    return m.group(2)


@skill("open_app", "open*5 app*5", "launch*5 app*5")
def s_open_app(ctx):
    target = launch_target(ctx.text)
    hit = find_app(target) if target else None
    if not hit:
        return say("launch_unknown", name=target or "that")
    _, name, did, _ = hit
    if not (shutil.which("gtk-launch") and launch(["gtk-launch", did])) and not launch(["xdg-open", did]):
        return say("err_check")
    return say("app_launch", app=name)


@skill("launch_unknown", "launchunknown*10")   # solo dalla regola in echo_voice, mai dalle parole
def s_launch_unknown(ctx):
    return say("launch_unknown", name=launch_target(ctx.text) or "that")


@skill("steam_game", "launch*5 game*5", "play*4 game*6", "start*4 game*6")
def s_steam_game(ctx):
    m = _LAUNCH_RE.match(_clean(ctx.text))
    hit = find_game(m.group(2)) if m else None
    if not hit:
        return say("game_unknown")
    _, name, appid = hit
    launch(["steam", f"steam://rungameid/{appid}"])
    return say("game_launch", game=re.sub(r"[™®©]", "", name))


@skill("games_list", "what*3 games*7", "how*3 many*3 games*4", "list*4 games*6", "my*3 games*7")
def s_games_list(ctx):
    games = steam_games()
    if not games:
        return say("games_none")
    names = [re.sub(r"[™®©]", "", n) for n, _ in games]
    some = ", ".join(names[:6]) + (" and more" if len(names) > 6 else "")
    return say("games_list", n=len(names), some=some)


# ===========================================================================
#  Luminosita' del monitor (DDC/CI con ddcutil)
# ===========================================================================
BRIGHT_DAY_FILE = os.path.join(CACHE_DIR, "brightness_day")
NIGHT_BRIGHTNESS = int(os.environ.get("ECHO_LUMINOSITA_NOTTE", "15"))
_ddc_lock = threading.Lock()


def get_brightness():
    if not shutil.which("ddcutil"):
        return None
    with _ddc_lock:
        out = sh(["ddcutil", "--brief", "getvcp", "10"], timeout=15)
    m = re.search(r"VCP 10 C (\d+) (\d+)", out)
    return round(int(m.group(1)) * 100 / max(1, int(m.group(2)))) if m else None


def set_brightness(v):
    if not shutil.which("ddcutil"):
        return False
    v = max(0, min(100, int(round(v))))
    with _ddc_lock:
        try:
            r = subprocess.run(["ddcutil", "setvcp", "10", str(v)], capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            return False
    if r.returncode != 0:
        _log("ddcutil:", (r.stderr or r.stdout).strip()[-200:])
    return r.returncode == 0


def night_brightness(on):
    """Night mode: salva la luminosita' di giorno e abbassa; spenta, rimette quella salvata."""
    if not shutil.which("ddcutil"):
        return
    try:
        if on:
            cur = get_brightness()
            if cur is not None and cur > NIGHT_BRIGHTNESS:
                os.makedirs(CACHE_DIR, exist_ok=True)
                with open(BRIGHT_DAY_FILE, "w") as f:
                    f.write(str(cur))
            set_brightness(NIGHT_BRIGHTNESS)
        else:
            try:
                set_brightness(int(open(BRIGHT_DAY_FILE).read().strip()))
            except (OSError, ValueError):
                pass
    except Exception as e:
        _log("brightness:", repr(e))


# Schermo dell'Echo (via ADB in rete, come lo sblocco dell'audio di EchoPad)
from echo_config import CFG  # noqa: E402
ECHO_IP = os.environ.get("ECHO_DEVICE_IP", CFG["device_ip"])       # tablet / Echo Show (vuoto = niente ADB)
ECHO_NIGHT = int(os.environ.get("ECHO_LUMINOSITA_DEVICE_NOTTE", "8"))      # 0-255
ECHO_DAY_FILE = os.path.join(CACHE_DIR, "echo_brightness_day")


def _adb_usb():
    """Il dispositivo sul cavo USB, riconosciuto dal numero di serie che EchoPad si ricorda (19/12/2026); "" se no."""
    try:
        with open(os.path.expanduser("~/.cache/echopad/echo_serial")) as f:
            serial = f.read().strip()
        out = subprocess.run(["adb", "devices"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return serial if serial and f"{serial}\tdevice" in out else ""


def _adb(*args):
    if not ECHO_IP or not CFG["device_adb"]:
        return None                            # niente tablet con ADB: luminosita' e volume restano com'erano
    target = _adb_usb() or f"{ECHO_IP}:5555"   # il cavo USB se c'e', altrimenti la rete
    try:
        if ":" in target:
            subprocess.run(["adb", "connect", target], capture_output=True, timeout=6)
        r = subprocess.run(["adb", "-s", target, "shell", *args], capture_output=True, text=True, timeout=6)
    except (OSError, subprocess.TimeoutExpired) as e:
        _log("Echo ADB:", repr(e))
        return None
    if r.returncode != 0:
        _log("Echo ADB:", (r.stderr or r.stdout).strip()[-200:])
        return None
    return r.stdout.strip()


def echo_night_brightness(on):
    """Night mode: schermo dell'Echo al minimo (luminosita' automatica spenta); poi rimette com'era."""
    if not shutil.which("adb"):
        return
    try:
        if on:
            level = _adb("settings", "get", "system", "screen_brightness")
            mode = _adb("settings", "get", "system", "screen_brightness_mode")
            if level and level.isdigit() and int(level) > ECHO_NIGHT:
                os.makedirs(CACHE_DIR, exist_ok=True)
                with open(ECHO_DAY_FILE, "w") as f:
                    f.write(f"{level} {mode if mode and mode.isdigit() else 0}")
            _adb("settings", "put", "system", "screen_brightness_mode", "0")
            _adb("settings", "put", "system", "screen_brightness", str(ECHO_NIGHT))
        else:
            # di notte ci pensa EchoPad (orologio scuro, impostazioni Night): rimette lui la luminosita' al mattino
            if os.path.exists(os.path.expanduser("~/.config/echopad/echo_day_brightness")):
                _log("device brightness: EchoPad night is on, leaving it low")
                return
            try:
                level, mode = open(ECHO_DAY_FILE).read().split()
            except (OSError, ValueError):
                level, mode = "160", "0"
            _adb("settings", "put", "system", "screen_brightness", level)
            _adb("settings", "put", "system", "screen_brightness_mode", mode)
    except Exception as e:
        _log("device brightness:", repr(e))


@skill("brightness", "brightness*10", "screen*4 brightness*6", "dim*10", "dim*5 screen*5", "brighter*10",
       "darker*10", "screen*4 brighter*6", "screen*4 darker*6", "monitor*4 brightness*6")
def s_brightness(ctx):
    if not shutil.which("ddcutil"):
        return say("bright_missing")
    low = ctx.low
    n = numbers(ctx.text)
    cur = None
    if n:
        target = n[0]
    elif re.search(r"\b(max|maximum|full|highest)\b", low):
        target = 100
    elif re.search(r"\b(min|minimum|lowest)\b", low):
        target = 0
    elif re.search(r"\b(up|brighter|increase|raise|more)\b", low):
        cur = get_brightness()
        target = (cur or 50) + 20
    elif re.search(r"\b(down|darker|decrease|lower|less)\b", low):
        cur = get_brightness()
        target = (cur or 50) - 20
    elif re.search(r"\bdim\b", low):
        target = 20
    else:
        cur = get_brightness()
        return say("bright_get", v=cur) if cur is not None else say("bright_fail")
    target = max(0, min(100, int(round(target))))
    if not set_brightness(target):
        return say("bright_fail")
    return say("bright_set", v=target)


# ===========================================================================
#  Accensione: sleep, spegni, riavvia (con conferma), spegnimento programmato
# ===========================================================================
PENDING = {"what": None, "until": 0.0}
SHUTDOWN = {"timer": None, "warn": None, "at": 0.0, "start": 0.0}
_YES = re.compile(r"^(yes|yeah|yep|yup|sure|confirm|confirmed|do it|go ahead|affirmative|correct|"
                  r"absolutely|of course|yes please|yes do it|proceed)\b")
_NO = re.compile(r"^(no|nope|nah|cancel|abort|don ?t|stop|wait|never ?mind|negative)\b")


def _power(action):
    if WINDOWS:                      # Windows: lo fa EchoPad (shutdown /s, /r, sospensione)
        _log("power via EchoPad:", action)
        echopad_json("/api/pc/" + {"off": "poweroff", "restart": "reboot", "sleep": "suspend"}[action], "POST")
        return
    cmd = {"off": ["systemctl", "poweroff"], "restart": ["systemctl", "reboot"],
           "sleep": ["systemctl", "suspend"]}[action]
    _log("launching:", " ".join(cmd))
    launch(cmd)


def answer_pending(text):
    """Chiamata da echo_voice.py prima di tutto il resto: se Echo aspetta un "yes/no", lo gestisce qui."""
    if not PENDING["what"] or time.time() > PENDING["until"]:
        PENDING["what"] = None
        return None
    t = _clean(text)
    what = PENDING["what"]
    if _YES.match(t):
        PENDING["what"] = None
        threading.Timer(4.0, _power, (what,)).start()       # il tempo di dire la frase
        return say({"off": "power_off_now", "restart": "power_restart_now", "sleep": "power_sleep"}[what])
    if _NO.match(t):
        PENDING["what"] = None
        return say("power_cancelled")
    return None                                              # altro comando: la domanda resta in sospeso


def _ask(what):
    PENDING.update(what=what, until=time.time() + 30)
    return say({"off": "power_confirm_off", "restart": "power_confirm_restart", "sleep": "power_confirm_sleep"}[what])


# "turn off" / "switch off" senza "pc" o "computer" valeva 6 e chiedeva di spegnere il PC ("turn off the lights"):
# ora servono tutte e due le parti: da sole ("turn off", "the computer is slow") restano sotto la soglia (19/12/2026)
@skill("power_off", "shut*5 down*5", "shutdown*10", "turn*2.5 off*2.5 pc*5", "turn*2.5 off*2.5 computer*5",
       "power*5 off*5", "power*4 down*6", "switch*2.5 off*2.5 pc*5", "switch*2.5 off*2.5 computer*5")
def s_power_off(ctx):
    return _ask("off")


@skill("power_restart", "restart*5 pc*5", "restart*5 computer*5", "reboot*10", "restart*4 system*6",
       "reboot*5 pc*5")
def s_power_restart(ctx):
    return _ask("restart")


@skill("power_sleep", "suspend*10", "go*2 to*2 sleep*6", "sleep*5 mode*5", "sleep*5 pc*5", "sleep*5 computer*5",
       "put*2 pc*4 to*1 sleep*3", "put*2 computer*4 to*1 sleep*3")
def s_power_sleep(ctx):
    # 19/12/2026: anche la sospensione chiede conferma (una frase capita male non deve spegnere lo schermo a meta' partita)
    return _ask("sleep")


_POWER_WORDS = re.compile(r"\b(shut ?down|shut (?:the )?(?:pc|computer) down|turn off (?:the )?(?:pc|computer)|"
                          r"power off|switch off (?:the )?(?:pc|computer))\b")


def _cancel_shutdown():
    had = SHUTDOWN["timer"] is not None
    for k in ("timer", "warn"):
        if SHUTDOWN[k]:
            SHUTDOWN[k].cancel()
        SHUTDOWN[k] = None
    SHUTDOWN["at"] = 0.0
    return had


@skill("power_timer", "shut*4 down*4 in*2", "shutdown*7 in*3")
def s_power_timer(ctx):
    sec = duration_seconds(ctx.text)
    if not sec:
        return _ask("off")
    schedule_shutdown(sec, ctx.speak)
    return say("power_timer_set", d=say_duration(sec))


def schedule_shutdown(sec, speak=None):
    _cancel_shutdown()
    t = threading.Timer(sec, _power, ("off",))
    t.daemon = True
    t.start()
    SHUTDOWN.update(timer=t, at=time.time() + sec, start=time.time())
    if sec > 90 and speak:
        w = threading.Timer(sec - 60, lambda: speak(say("power_timer_warn")))
        w.daemon = True
        w.start()
        SHUTDOWN["warn"] = w


@skill("power_cancel", "cancel*5 shutdown*5", "abort*5 shutdown*5", "cancel*4 shut*3 down*3",
       "stop*4 shutdown*6", "don*3 t*1 shut*3 down*3", "cancel*5 restart*5", "abort*5 restart*5")
def s_power_cancel(ctx):
    pending = PENDING["what"] is not None
    PENDING["what"] = None
    if _cancel_shutdown() or pending:
        return say("power_timer_cancel")
    return say("power_nothing_cancel")


@skill("power_when", "when*4 shutdown*6", "when*3 will*1 pc*2 shut*2 down*2", "shutdown*5 time*5")
def s_power_when(ctx):
    if not SHUTDOWN["at"]:
        return say("power_none_planned")
    return say("power_when", d=say_duration(SHUTDOWN["at"] - time.time()))


# ===========================================================================
#  Non disturbare (notifiche di Cinnamon)
# ===========================================================================
# 30/11/2026: anche GNOME (Ubuntu, Fedora...): la chiave "mostra i banner" fa da non disturbare
_DND_KEYS = (("CINNAMON", ["org.cinnamon.desktop.notifications", "display-notifications"]),
             ("GNOME", ["org.gnome.desktop.notifications", "show-banners"]))


def _dnd_key():
    desk = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    schemas = sh(["gsettings", "list-schemas"]).split()
    for name, key in _DND_KEYS:                      # prima quello del desktop in uso, poi quello che c'e'
        if name in desk and key[0] in schemas:
            return key
    return next((key for _, key in _DND_KEYS if key[0] in schemas), _DND_KEYS[0][1])


def _dnd(on):
    sh(["gsettings", "set", *_dnd_key(), "false" if on else "true"])


def dnd_active():
    return sh(["gsettings", "get", *_dnd_key()]).strip() == "false"


@skill("dnd_on", "do*2 not*3 disturb*5", "dnd*10", "silence*4 notifications*6", "notifications*5 off*5",
       "mute*4 notifications*6", "hide*4 notifications*6", "turn*2 off*3 notifications*5")
def s_dnd_on(ctx):
    if dnd_active():
        return say("dnd_already_on")
    _dnd(True)
    return say("dnd_on")


@skill("dnd_off", "do*1 not*2 disturb*4 off*3", "disable*3 do*1 not*2 disturb*4", "turn*2 off*2 do*1 not*2 disturb*3",
       "exit*3 do*1 not*2 disturb*4", "notifications*5 on*5", "notifications*5 back*5", "unmute*4 notifications*6",
       "show*4 notifications*6", "turn*2 on*3 notifications*5", "end*3 do*1 not*2 disturb*4")
def s_dnd_off(ctx):
    if not dnd_active():
        return say("dnd_already_off")
    _dnd(False)
    return say("dnd_off")


# ===========================================================================
#  Finestre
# ===========================================================================
_WIN_TARGET = re.compile(r"^(?:please\s+)?(?:maximi[sz]e|minimi[sz]e|unmaximi[sz]e|un maximi[sz]e|restore|hide)"
                         r"\s+(?:the\s+|my\s+)?(.+?)(?:\s+window)?(?:\s+please)?$")


# App che, chiuse con la X, restano in esecuzione nell'area di notifica (senza finestra).
# Per riaverle basta "riaprirle": l'app gia' in esecuzione rimostra la sua finestra.
TRAY_APPS = {"discord": ("discord", lambda: echopad("discord")),
             "steam": ("steam", lambda: launch(["steam"])),
             "whatsapp": ("zapzap", lambda: echopad("zapzap")), "zapzap": ("zapzap", lambda: echopad("zapzap")),
             "obs": ("obs", lambda: echopad("obs")),
             "signal": ("signal", lambda: echopad("signal")),
             "firefox": ("firefox", lambda: echopad("firefox"))}


def find_window_or_tray(target):
    """Come find_window, ma se l'app e' in esecuzione senza finestra (nascosta nell'area di notifica)
    la fa ricomparire e aspetta la sua finestra (al massimo 6 secondi)."""
    hit = find_window(target)
    if hit:
        return hit
    name = re.sub(r"^(the|my)\s+", "", _clean(target))
    app = TRAY_APPS.get(name)
    if not app or not running(app[0]):
        return None
    app[1]()
    for _ in range(12):
        time.sleep(0.5)
        hit = find_window(target)
        if hit:
            return hit
    return None


def _target_window(ctx):
    """'maximize firefox' -> (id, nome) della finestra di Firefox; None = la finestra attiva."""
    m = _WIN_TARGET.match(_clean(ctx.text))
    if not m or m.group(1) in ("window", "this", "it", "this window", "that", "everything", "all"):
        return None
    hit = find_window_or_tray(m.group(1))
    if not hit:
        return False                                   # ha nominato un'app che non e' aperta
    _, wid, title = hit
    return wid, re.split(r"\s[-–—|]\s", title)[-1].strip() or title


def _win_op(ctx, op):
    t = _target_window(ctx)
    if t is False:
        return say("win_none")
    wid = t[0] if t else None
    if op == "min":
        sh(["xdotool", "windowminimize", str(int(wid, 16))] if wid else ["xdotool", "getactivewindow", "windowminimize"])
    else:
        if wid:
            sh(["wmctrl", "-i", "-a", wid])            # prima davanti (anche se minimizzata o su un altro desktop)
        how = "add" if op == "max" else "remove"
        sel = ["-i", "-r", wid] if wid else ["-r", ":ACTIVE:"]
        sh(["wmctrl", *sel, "-b", f"{how},maximized_vert,maximized_horz"])
    key = {"min": "win_min", "max": "win_max", "unmax": "win_unmax"}[op]
    return say(key + "_app", app=t[1][:40]) if t else say(key)


_EXCEPT_RE = re.compile(r"^(?:please\s+)?(?:minimi[sz]e|hide)\s+(?:everything|all(?:\s+the)?(?:\s+windows)?|"
                        r"every\s+window|the\s+rest)\s+(?:except|but|apart\s+from|other\s+than|besides)\s+"
                        r"(?:for\s+)?(?:the\s+|my\s+)?(.+?)(?:\s+window)?(?:\s+please)?$")


def _current_desktop():
    for line in sh(["wmctrl", "-d"]).splitlines():
        parts = line.split()
        if len(parts) > 1 and parts[1] == "*":
            return parts[0]
    return "0"


@skill("win_min_except", "minimize*4 everything*3 except*3", "minimize*4 all*3 but*3", "hide*4 everything*3 except*3")
def s_win_min_except(ctx):
    m = _EXCEPT_RE.match(_clean(ctx.text))
    hit = find_window_or_tray(m.group(1)) if m else None
    if not hit:
        return say("win_none")
    _, keep, title = hit
    desk = _current_desktop()
    n = 0
    for line in sh(["wmctrl", "-l", "-x"]).splitlines():
        parts = line.split(None, 4)
        if len(parts) < 4 or parts[0] == keep or parts[1] != desk:
            continue
        cls = parts[2].lower()
        if "desktop" in cls or "cinnamon" in cls:
            continue
        sh(["xdotool", "windowminimize", str(int(parts[0], 16))])
        n += 1
    sh(["wmctrl", "-i", "-a", keep])
    name = re.split(r"\s[-–—|]\s", title)[-1].strip() or title
    return say("win_min_except", app=name[:40])


@skill("win_min", "minimize*10", "minimise*10", "minimize*5 window*5", "minimise*5 window*5", "hide*5 window*5",
       "hide*5 this*5")
def s_win_min(ctx):
    return _win_op(ctx, "min")


@skill("win_max", "maximize*10", "maximise*10", "maximize*5 window*5", "maximise*5 window*5",
       "make*3 it*2 bigger*5", "full*4 size*6")
def s_win_max(ctx):
    return _win_op(ctx, "max")


@skill("win_unmax", "unmaximize*10", "unmaximise*10", "restore*5 window*5", "make*3 it*2 smaller*5",
       "un*3 maximize*7")
def s_win_unmax(ctx):
    return _win_op(ctx, "unmax")


def _windows():
    """[(id, classe, titolo)] delle finestre aperte (senza desktop e pannelli)."""
    out = []
    for line in sh(["wmctrl", "-l", "-x"]).splitlines():
        parts = line.split(None, 4)
        if len(parts) < 4 or parts[1] == "-1":
            continue
        cls = parts[2].lower()
        if "desktop" in cls or "cinnamon" in cls:
            continue
        out.append((parts[0], cls, parts[4] if len(parts) > 4 else ""))
    return out


def _site_of(title):
    """'Video - YouTube — Mozilla Firefox' -> 'youtube'; 'YouTube Music — Mozilla Firefox' -> 'youtube music'."""
    title = re.sub(r"\s[—–-]\s(mozilla firefox|firefox)$", "", title.strip(), flags=re.I)
    return _clean(re.split(r"\s[-–—|]\s", title)[-1])


def find_window(target):
    t = _clean(target)
    t = re.sub(r"^(the|my)\s+", "", t)
    t = re.sub(r"\s+(window|app)$", "", t)
    if not t:
        return None
    cls_hint = APP_CLASSES.get(t, t.replace(" ", ""))
    best = None
    for wid, cls, title in _windows():
        ct = _clean(title)
        site = _site_of(title)
        if site == t:
            score = 1.0                      # il sito/app della finestra e' proprio quello: "youtube"
        elif cls_hint in cls:
            score = 0.95
        elif re.search(rf"\b{re.escape(t)}\b", ct):
            # c'e' la parola, ma dentro qualcos'altro ("youtube" in "youtube music"): vale meno
            score = 0.85 - 0.05 * max(0, len(site.split()) - len(t.split()))
        else:
            score = max(SequenceMatcher(None, t, cls.split(".")[-1]).ratio(),
                        SequenceMatcher(None, t, ct).ratio() * 0.9)
        if not best or score > best[0]:
            best = (score, wid, title)
    return best if best and best[0] >= 0.75 else None


# Siti che suonano: se sono in una scheda dietro, Firefox ci passa da solo (comando "Raise" del lettore)
SITE_HOSTS = {"youtube": "www.youtube.com", "youtube music": "music.youtube.com", "twitch": "www.twitch.tv",
              "spotify": "open.spotify.com", "soundcloud": "soundcloud.com", "netflix": "www.netflix.com"}


def raise_site(target):
    host = SITE_HOSTS.get(re.sub(r"^(the|my)\s+", "", _clean(target)))
    if not host:
        return False
    for name in sh(["playerctl", "-l"]).split():
        url = sh(["playerctl", "-p", name, "metadata", "xesam:url"]).strip()
        if re.match(r"https?://" + re.escape(host) + r"(/|$)", url):
            sh(["gdbus", "call", "--session", "--dest", "org.mpris.MediaPlayer2." + name,
                "--object-path", "/org/mpris/MediaPlayer2", "--method", "org.mpris.MediaPlayer2.Raise"])
            return True
    return False


_SWITCH_RE = re.compile(r"^(?:please\s+)?(?:switch|jump|focus|bring up|go back|change)\s+(?:to\s+|on\s+)?(.+)$|"
                        r"^go to\s+(.+)$")


def detect_window(text):
    m = _SWITCH_RE.match(_clean(text))
    if not m:
        return None
    target = m.group(1) or m.group(2)
    if re.search(r"\b(sleep|bed|dock|base|home|private|public|echo|night|quiet|normal|day)\b", target):
        return None
    if find_window(target) or re.sub(r"^(the|my)\s+", "", target) in SITE_HOSTS:
        return "win_switch"
    return None


@skill("win_switch", "switch*6 to*2 window*2", "focus*6 window*4")
def s_win_switch(ctx):
    m = _SWITCH_RE.match(_clean(ctx.text))
    target = (m.group(1) or m.group(2)) if m else ""
    hit = find_window(target) if m else None
    if (not hit or hit[0] < 1.0) and target and raise_site(target):
        return say("win_switch", app=target.title())   # era in una scheda dietro: Firefox ci e' passato
    if not hit:
        return say("win_none")
    _, wid, title = hit
    sh(["wmctrl", "-i", "-a", wid])
    return say("win_switch", app=(_site_of(title) or target).title()[:40])


# ===========================================================================
#  Appunti e tastiera
# ===========================================================================
def clipboard():
    for cmd in (["xclip", "-o", "-selection", "clipboard"], ["xsel", "-b", "-o"]):
        if shutil.which(cmd[0]):
            return sh(cmd)
    return None


@skill("clip_read", "read*5 clipboard*5", "clipboard*10", "what*3 did*2 i*1 copy*4", "what*3 copied*7",
       "read*5 what*2 i*1 copied*2")
def s_clip_read(ctx):
    text = clipboard()
    if text is None:
        return say("clip_fail")
    text = " ".join(text.split())
    if not text:
        return say("clip_empty")
    url = re.match(r"^https?://(?:www\.)?([^/\s]+)", text)
    if url and " " not in text:
        return say("clip_link", site=url.group(1))
    words = text.split()
    if len(words) > 45:
        part = " ".join(words[:40])
        return say("clip_long", text=part, n=len(words))
    return say("clip_read", text=text)


_TYPE_RE = re.compile(r"^\W*(?:please\s+)?(?:type|dictate)(?:\s+out)?(?:\s+this)?\s*[:,]?\s+(.+)$", re.I | re.S)


def detect_type(text):
    return "type_text" if _TYPE_RE.match(text.strip()) else None


@skill("type_text", "type*10", "dictate*10")
def s_type_text(ctx):
    m = _TYPE_RE.match(ctx.text.strip())
    if not m:
        return say("type_what")
    words = m.group(1).strip()
    if words.endswith(".") and words.count(".") == 1:
        words = words[:-1]                         # il punto finale lo aggiunge Whisper, non tu
    if not shutil.which("xdotool"):
        return say("type_fail")
    time.sleep(0.3)
    sh(["xdotool", "type", "--clearmodifiers", "--delay", "12", "--", words], timeout=30)
    return say("typed")


KEYS = {"enter": "Return", "return": "Return", "escape": "Escape", "esc": "Escape", "space": "space",
        "tab": "Tab", "backspace": "BackSpace", "delete": "Delete", "up": "Up", "down": "Down",
        "left": "Left", "right": "Right", "page up": "Prior", "page down": "Next", "home": "Home", "end": "End"}
_KEY_RE = re.compile(r"^(?:please\s+)?(?:press|hit|push)\s+(?:the\s+)?(" + "|".join(sorted(KEYS, key=len, reverse=True))
                     + r")(?:\s+key)?(?:\s+(\d+|two|three|four|five)\s+times)?$")


def detect_key(text):
    return "press_key" if _KEY_RE.match(_clean(text)) else None


@skill("press_key", "press*5 enter*5", "press*5 escape*5", "hit*5 enter*5")
def s_press_key(ctx):
    m = _KEY_RE.match(_clean(ctx.text))
    if not m:
        return say("type_what")
    times = {"two": 2, "three": 3, "four": 4, "five": 5}.get(m.group(2), int(m.group(2)) if m.group(2) else 1)
    sh(["xdotool", "key", "--clearmodifiers", "--repeat", str(min(times, 20)), KEYS[m.group(1)]])
    return say("key_pressed", k=m.group(1))


# ===========================================================================
#  Cose a caso: playlist, giochi, palla magica, "I'm feeling lucky"
# ===========================================================================
PLAYLISTS_FILE = os.path.join(CONF_DIR, "playlists.txt")
PLAYLISTS_HELP = """# Le tue playlist di YouTube Music per "play me some music" e "random playlist".
# Una per riga:  nome | link
# Il link si copia da YouTube Music: apri la playlist, Condividi -> Copia link.
#
# Esempi:
# Gaming | https://music.youtube.com/playlist?list=PLxxxxxxxxxxxxxxxx
# Chill  | https://music.youtube.com/playlist?list=PLyyyyyyyyyyyyyyyy
"""


def playlists():
    """[(nome, link)] dal file playlists.txt (lo crea con le istruzioni se non c'e')."""
    if not os.path.exists(PLAYLISTS_FILE):
        try:
            with open(PLAYLISTS_FILE, "w") as f:
                f.write(PLAYLISTS_HELP)
        except OSError:
            pass
        return []
    out = []
    for line in open(PLAYLISTS_FILE, errors="ignore"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, url = line.partition("|")
        url = (url if sep else name).strip()
        name = name.strip() if sep else "a playlist"
        if url.startswith("http"):
            out.append((name, url))
    return out


def _autoplay_url(url):
    """Link della playlist -> link che parte subito a suonare (watch?list=...)."""
    m = re.search(r"[?&]list=([\w-]+)", url)
    return f"https://music.youtube.com/watch?list={m.group(1)}" if m else url


_LAST_PL = [None]
YTM_HOST = "music.youtube.com"


def _ytm_player():
    """Il lettore (MPRIS) che sta suonando da music.youtube.com, anche se e' in una scheda dietro.
    Cosi' YouTube normale, Twitch ecc. non vengono mai toccati."""
    for name in sh(["playerctl", "-l"]).split():
        if not name.startswith("firefox"):
            continue
        url = sh(["playerctl", "-p", name, "metadata", "xesam:url"]).strip()
        if re.match(r"https?://" + re.escape(YTM_HOST) + r"(/|$)", url):
            return name
    return None


def _ytm_title():
    p = _ytm_player()
    return (p, sh(["playerctl", "-p", p, "metadata", "title"]).strip()) if p else (None, "")


def _ytm_playing():
    p = _ytm_player()
    return bool(p) and sh(["playerctl", "-p", p, "status"]).strip() == "Playing"


def _press_play_later(before):
    """Dopo il cambio di playlist si assicura che la musica parta, sempre e solo su YouTube Music:
    1) appena arriva la canzone nuova, se e' in pausa preme play (comando del lettore);
    2) se Firefox ha bloccato l'avvio automatico (la pagina nuova non compare neanche come lettore),
       preme la barra spaziatrice dentro YouTube Music, che per Firefox conta come un tuo tocco."""
    for _ in range(24):                          # fino a 12 secondi
        time.sleep(0.5)
        p, title = _ytm_title()
        if not p or not title or title == before:
            continue
        st = sh(["playerctl", "-p", p, "status"]).strip()
        if st == "Playing":
            return
        if st == "Paused":
            sh(["playerctl", "-p", p, "play"])
            time.sleep(1.2)
            if _ytm_playing():
                return
    if not _ytm_playing():
        _kick_play()


def _kick_play():
    wid = _ytm_window_by_title()
    if not wid:
        return
    prev = sh(["xdotool", "getactivewindow"]).strip()
    sh(["wmctrl", "-i", "-a", wid])
    time.sleep(0.5)
    sh(["xdotool", "key", "--clearmodifiers", "space"])          # play/pausa di YouTube Music
    time.sleep(0.4)
    now = sh(["xdotool", "getactivewindow"]).strip()
    if prev.isdigit() and prev != now:
        sh(["xdotool", "windowactivate", prev])
    _log("YouTube Music: play pressed with the space bar")


def _ytm_window_by_title():
    for wid, cls, title in _windows():
        if "firefox" in cls and "youtube music" in title.lower():
            return wid
    return None


def _open_in_ytm(url):
    """Porta davanti la scheda di YouTube Music (anche se e' dietro altre schede), ci scrive il link della
    playlist e rimette davanti la finestra di prima. Se YouTube Music non e' aperto, apre una finestra nuova:
    non trasforma mai altre pagine."""
    prev = sh(["xdotool", "getactivewindow"]).strip()
    player = _ytm_player()
    if player:
        # "Raise" di MPRIS: Firefox passa da solo alla scheda di YouTube Music e porta davanti la finestra
        sh(["gdbus", "call", "--session", "--dest", "org.mpris.MediaPlayer2." + player,
            "--object-path", "/org/mpris/MediaPlayer2", "--method", "org.mpris.MediaPlayer2.Raise"])
        time.sleep(0.7)
    else:
        wid = _ytm_window_by_title()
        if not wid:
            _log("YouTube Music not found. players:", sh(["playerctl", "-l"]) or "none",
                 "| windows:", [t for _, c, t in _windows() if "firefox" in c] or "none",
                 "| DISPLAY:", os.environ.get("DISPLAY"), "| DBUS:", bool(os.environ.get("DBUS_SESSION_BUS_ADDRESS")))
            launch(["firefox", "--new-window", url])
            return
        sh(["wmctrl", "-i", "-a", wid])
        time.sleep(0.5)
    sh(["xdotool", "key", "--clearmodifiers", "ctrl+l"])         # barra degli indirizzi
    time.sleep(0.15)
    sh(["xdotool", "type", "--clearmodifiers", "--delay", "2", url])
    sh(["xdotool", "key", "--clearmodifiers", "Return"])
    time.sleep(0.6)
    now = sh(["xdotool", "getactivewindow"]).strip()
    if prev.isdigit() and prev != now:
        sh(["xdotool", "windowactivate", prev])                    # torni dove eri


@skill("random_playlist", "random*5 playlist*5", "play*3 a*1 playlist*6", "play*3 me*2 some*2 music*3",
       "surprise*5 me*2 music*3", "shuffle*4 playlists*6", "any*3 playlist*7")
def s_random_playlist(ctx):
    # 24/11/2026: la sceglie EchoPad tra le tue playlist e quelle della libreria di YouTube Music, mai la stessa
    # di prima, e la apre nella scheda di YouTube Music gia' aperta (prima apriva una finestra nuova)
    import echo_skills as S
    r = S.echopad_json("/api/music/random", "POST")
    if r and r.get("ok"):
        return say("random_playlist", name=r.get("name") or "a playlist")
    pls = playlists()
    if not pls:
        return say("no_playlists")
    choices = [p for p in pls if p[1] != _LAST_PL[0]] or pls      # non la stessa di prima
    name, url = random.choice(choices)
    _LAST_PL[0] = url
    before = _ytm_title()[1]

    def go():
        _open_in_ytm(_autoplay_url(url))
        _press_play_later(before)
    threading.Thread(target=go, daemon=True).start()
    return say("random_playlist", name=name)


@skill("random_game", "what*3 should*3 i*1 play*3", "random*5 game*5", "pick*4 a*1 game*5", "suggest*5 game*5",
       "recommend*5 game*5")
def s_random_game(ctx):
    games = steam_games()
    if not games:
        return say("games_none")
    name, appid = random.choice(games)
    name = re.sub(r"[™®©]", "", name)
    if re.search(r"\b(launch|start|open|run)\b", ctx.low):        # "launch a random game": lo avvia anche
        launch(["steam", f"steam://rungameid/{appid}"])
        return say("random_game_launch", game=name)
    return say("random_game", game=name)


@skill("eight_ball", "magic*5 ball*5", "eight*4 ball*6", "8*4 ball*6", "crystal*5 ball*5")
def s_eight_ball(ctx):
    return say("eight_ball")


# "I'm feeling lucky": un'azione a caso. Lo spegnimento c'e', ma con 15 secondi per annullarlo.
LUCKY_SHUTDOWN = 15


def _lucky_actions():
    import echo_skills as S
    acts = [("joke", 3), ("fact", 3), ("coin", 2), ("dice", 2), ("random_number", 2), ("compliment", 2),
            ("roast", 2), ("eight_ball", 1), ("random_game", 2), ("shutdown", 1)]
    if playlists():
        acts.append(("random_playlist", 3))
    if steam_games():
        acts.append(("launch_game", 1))
    return [(a, w) for a, w in acts if a in ("shutdown", "launch_game") or a in S.SKILLS]


@skill("lucky", "feeling*5 lucky*5", "lucky*10", "surprise*6 me*4", "do*3 something*4 random*3")
def s_lucky(ctx):
    import echo_skills as S
    acts = _lucky_actions()
    pick = random.choices([a for a, _ in acts], weights=[w for _, w in acts])[0]
    intro = say("lucky_intro")
    if pick == "shutdown":
        schedule_shutdown(LUCKY_SHUTDOWN)
        return intro + " " + say("lucky_shutdown", s=LUCKY_SHUTDOWN)
    if pick == "launch_game":
        name, appid = random.choice(steam_games())
        launch(["steam", f"steam://rungameid/{appid}"])
        return intro + " " + say("random_game_launch", game=re.sub(r"[™®©]", "", name))
    sub = S.Ctx(ctx.text if pick != "random_number" else "random number", ctx.speak, ctx.state)
    return intro + " " + S.SKILLS[pick][1](sub)


# ===========================================================================
#  Batterie: mouse Corsair (OpenLinkHub), cuffie e altro Bluetooth (upower), robot
# ===========================================================================
OPENLINKHUB = os.environ.get("ECHO_OPENLINKHUB", "http://127.0.0.1:27003")
UPOWER_KINDS = {"mouse": "mouse", "keyboard": "keyboard", "headset": "headphones", "headphones": "headphones",
                "gaming-input": "controller", "phone": "phone", "tablet": "tablet", "speakers": "speaker",
                "pen": "pen", "touchpad": "touchpad"}
# parole che puoi dire -> tipo di dispositivo
DEVICE_WORDS = {"mouse": "mouse", "mice": "mouse", "keyboard": "keyboard", "headphones": "headphones",
                "headphone": "headphones", "headset": "headphones", "earbuds": "headphones", "cuffie": "headphones",
                "controller": "controller", "gamepad": "controller", "joystick": "controller", "phone": "phone",
                "robot": "robot", "vacuum": "robot", "narwal": "robot", "speaker": "speaker"}


def _olh_get(path):
    import json
    import urllib.request
    try:
        with urllib.request.urlopen(OPENLINKHUB + path, timeout=1.5) as r:
            return json.loads(r.read().decode())
    except Exception:
        return {}


def _olh_kind(name):
    n = name.lower()
    if re.search(r"\b(m\d+|mouse|scimitar|harpoon|sabre|katar|ironclaw|darkstar|nightsabre|nightsword|glaive|"
                 r"dark core)\b", n):
        return "mouse"
    if re.search(r"\b(virtuoso|hs\d+|void|headset)\b", n):
        return "headphones"
    if re.search(r"\b(k\d+|keyboard)\b", n):
        return "keyboard"
    return "device"


def _openlinkhub_batteries():
    """Batterie dei dispositivi Corsair da OpenLinkHub: prima il riepilogo batterie, poi (se e' vuoto)
    il campo BatteryLevel di ogni dispositivo. Lo 0 vuol dire 'non ancora ricevuto', non 'scarico'."""
    out, seen = [], set()
    for serial, dev in ((_olh_get("/api/batteryStats").get("data")) or {}).items():
        try:
            lvl = int(dev.get("Level"))
        except (TypeError, ValueError):
            continue
        if lvl > 0:
            name = str(dev.get("Device", "Corsair device")).title()
            out.append({"name": name, "kind": _olh_kind(name), "level": lvl})
            seen.add(serial)
    for serial, dev in ((_olh_get("/api/devices/").get("devices")) or {}).items():
        if serial in seen or dev.get("Hidden"):
            continue
        name = str(dev.get("Product", "")).title()
        if not name or name.lower() in ("cluster", "slipstream"):
            continue
        detail = _olh_get(f"/api/devices/{serial}")
        found = re.search(r'"BatteryLevel"\s*:\s*(\d+)', __import__("json").dumps(detail))
        if found and int(found.group(1)) > 0:
            out.append({"name": name, "kind": _olh_kind(name), "level": int(found.group(1))})
    return out


def _upower_batteries():
    out = []
    for path in sh(["upower", "-e"]).split():
        if "DisplayDevice" in path or "line_power" in path:
            continue
        info = sh(["upower", "-i", path])
        pct = re.search(r"percentage:\s+(\d+)", info)
        if not pct:
            continue
        model = re.search(r"model:\s+(.+)", info)
        kind_raw = path.rsplit("/", 1)[-1].split("_")[0]           # headset_dev_xx -> headset
        kind = UPOWER_KINDS.get(kind_raw)
        if not kind:
            m = re.search(r"^\s{2}(\S+)\s*$", info, re.M)           # la riga col tipo (mouse, headset...)
            kind = UPOWER_KINDS.get(m.group(1) if m else "", "device")
        if kind_raw == "battery" and "power supply: yes" in info:   # batteria del PC (portatili): la saltiamo
            continue
        out.append({"name": (model.group(1).strip() if model else kind.title()), "kind": kind,
                    "level": int(pct.group(1))})
    return out


OLH_DAY_FILE = os.path.join(CACHE_DIR, "olh_brightness_day.json")


def _olh_post(path, body):
    import json
    import urllib.request
    try:
        req = urllib.request.Request(OPENLINKHUB + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.loads(r.read().decode() or "{}")
    except Exception as e:
        _log("OpenLinkHub:", repr(e))
        return None


def _mouse_day_profile():
    """Profilo luci del mouse di giorno, dalla riga 'mouse: <profilo>' di ~/echo-voice/luci.conf (es. static)."""
    try:
        for line in open(os.path.join(CONF_DIR, "luci.conf")):
            k, sep, v = line.strip().partition(":")
            if sep and k.strip().lower() == "mouse" and v.strip():
                return v.strip().split()[0]
    except OSError:
        pass
    return None


def olh_night(on):
    """Night mode per i dispositivi Corsair tramite OpenLinkHub: di notte profilo luci "off",
    di giorno il profilo di prima (es. "mouse"). La luminosita' a 0 su questo mouse non basta a spegnerlo."""
    import json
    devs = (_olh_get("/api/devices/").get("devices")) or {}
    serials = [sid for sid, d in devs.items()
               if not d.get("Hidden") and str(d.get("Product", "")).lower() not in ("cluster", "slipstream", "")]
    if not serials:
        return
    try:
        day = json.load(open(OLH_DAY_FILE))
    except (OSError, ValueError):
        day = {}
    for sid in serials:
        if on:
            detail = json.dumps(_olh_get(f"/api/devices/{sid}"))
            m = re.search(r'"RGBProfile"\s*:\s*"([\w-]+)"', detail)
            cur = m.group(1) if m else day.get(sid, "mouse")
            if cur != "off":
                day[sid] = cur
            _olh_post("/api/color", {"deviceId": sid, "channelId": -1, "profile": "off"})
        else:
            profile = day.get(sid) or _mouse_day_profile() or "static"   # 25/11: prima quello di prima della notte
            _olh_post("/api/color", {"deviceId": sid, "channelId": -1, "profile": profile})
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        json.dump(day, open(OLH_DAY_FILE, "w"))
    except OSError:
        pass


BATTERY_CACHE = os.path.join(CACHE_DIR, "batteries.json")


def wired_headphones():
    """True se nel jack dietro il PC c'e' qualcosa (le cuffie col filo, 23/11/2026).
    Stessa regola della private in echo_voice.py: conta solo se PipeWire dice "available" per la presa attiva."""
    if os.environ.get("ECHO_CUFFIE_FILO", "1") == "0":
        return False
    try:
        out = subprocess.run(["pactl", "list", "sinks"], capture_output=True, text=True, timeout=3,
                             env=dict(os.environ, LC_ALL="C")).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    for block in out.split("Sink #")[1:]:
        name = re.search(r"Name:\s*(\S+)", block)
        act = re.search(r"Active Port:\s*(\S+)", block)
        if not (name and act and ".analog-" in name.group(1)):
            continue
        port = re.search(rf"^\s*{re.escape(act.group(1))}:.*$", block, re.M)
        if port and port.group(0).rstrip().endswith("available)") and "not available" not in port.group(0):
            return True
    return False


def _first_up(text):
    """"Current levels. headphones, ..." -> "Current levels. Headphones, ..." (19/12/2026)"""
    return text[:1].upper() + text[1:]


def _friendly(d):
    """'Harpoon Rgb' -> 'mouse (Harpoon)'; il tipo prima del modello, cosi' si capisce subito cos'e'."""
    kind = {"device": "", "robot": "robot"}.get(d["kind"], d["kind"])
    model = d["name"]
    if kind == "robot":
        return "robot"
    return f"{kind}, {model}" if kind and kind.lower() not in model.lower() else model


def batteries(ctx=None):
    """Tutti i dispositivi con batteria: quelli che rispondono adesso, piu' quelli visti in passato
    (spenti o scollegati) con l'ultimo valore e da quanto tempo. Cosi' il resoconto non mostra
    solo chi e' acceso in quel momento."""
    import json
    live = _openlinkhub_batteries()
    names = {d["name"].lower() for d in live}
    live += [d for d in _upower_batteries() if d["name"].lower() not in names]
    try:                                         # robot: l'ultimo valore che Echo ha visto
        r = (ctx.state() or {}).get("robot") if ctx else None
        if r and r.get("battery") is not None:
            live.append({"name": "Robot", "kind": "robot", "level": int(r["battery"]),
                         "seen": r.get("updated") or time.time()})
    except Exception:
        pass
    now = time.time()
    try:
        cache = json.load(open(BATTERY_CACHE))
    except (OSError, ValueError):
        cache = {}
    for d in live:
        d.setdefault("seen", now)
        cache[d["name"].lower()] = d
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        json.dump(cache, open(BATTERY_CACHE, "w"))
    except OSError:
        pass
    live_names = {d["name"].lower() for d in live}
    wired = wired_headphones()
    out = []
    for key, d in cache.items():
        d = dict(d)
        d["online"] = key in live_names and now - d.get("seen", 0) < 900
        d["age"] = 0 if d["online"] else now - d.get("seen", now)
        if d["age"] > 30 * 86400:                 # non visto da un mese: dimenticato
            continue
        if wired and d["kind"] == "headphones" and not d["online"]:
            continue                              # cuffie col filo attaccate: quelle Bluetooth spente non contano
        out.append(d)
    if wired and not any(d["kind"] == "headphones" and d["online"] for d in out):
        out.append({"name": "Wired headphones", "kind": "headphones", "wired": True, "online": True, "age": 0})
    out.sort(key=lambda d: (not d["online"], d["kind"]))
    return out


def _describe(d):
    if d.get("wired"):
        return "wired headphones, no battery needed"
    if d["online"]:
        return f"{_friendly(d)} at {d['level']} percent"
    when = "last checked" if d["kind"] == "robot" else "not connected, last seen"
    return f"{_friendly(d)} {d['level']} percent, {when} {say_duration(d['age'])} ago"


@skill("battery_status", "battery*5 status*5", "battery*4 level*3 devices*3", "batteries*10",
       "how*2 much*2 battery*6", "battery*5 percentage*5", "charge*4 mouse*6", "battery*4 mouse*6",
       "battery*4 headphones*6")
def s_battery_status(ctx):
    devs = batteries(ctx)
    low = _clean(ctx.text)
    wanted = {kind for word, kind in DEVICE_WORDS.items() if re.search(rf"\b{word}\b", low)}
    if wanted:
        hits = [d for d in devs if d["kind"] in wanted]
        if not hits:
            what = next(w for w, k in DEVICE_WORDS.items() if k in wanted and re.search(rf"\b{w}\b", low))
            return say("battery_unknown", device=what)
        if len(hits) == 1 and hits[0].get("wired"):
            return say("battery_wired")
        if len(hits) == 1 and hits[0]["online"]:
            d = hits[0]
            key = "battery_one_low" if d["level"] <= 20 else "battery_one"
            return say(key, device=d["name"], n=d["level"])
        return say("battery_all", list=_first_up("; ".join(_describe(d) for d in hits)))
    if not devs:
        return say("battery_none")
    text = say("battery_all", list=_first_up("; ".join(_describe(d) for d in devs)))
    lows = [_friendly(d) for d in devs if d["online"] and not d.get("wired") and d["level"] <= 20]
    if lows:
        text += " " + say("battery_low_warn", devices=" and ".join(lows))
    return text


# ===========================================================================
#  Riconoscimenti sicuri (chiamati da echo_skills.detect prima dei punti)
# ===========================================================================
_RANDOM_NUM_RE = re.compile(r"\b(random|pick|choose|give me)\b.*\bnumber\b")


def detect(text):
    t = _clean(text)
    if re.search(r"\bbatter(y|ies)\b", t) and not re.search(r"\b(robots?|narwal)\b", t):
        return "battery_status"                 # "battery status", "battery status mouse", "how much battery..."
    if _RANDOM_NUM_RE.search(t):               # "random number between 5 and 20": non e' un calcolo
        return "random_number"
    if re.search(r"^(should|shall) i\b", t):   # una domanda, non un ordine:
        return "choose"                         # "should I go to sleep" non deve sospendere il PC
    if re.search(r"\brandom (steam )?game\b|\bwhat (game )?should i play\b", t):
        return "random_game"
    if re.search(r"\b(feeling|feel) lucky\b|\bi m feeling lucky\b", t):
        return "lucky"
    if _POWER_WORDS.search(t) and duration_seconds(text) and not re.search(r"\b(cancel|abort|stop|don ?t)\b", t):
        return "power_timer"
    if _EXCEPT_RE.match(t):                   # "minimize everything except firefox"
        return "win_min_except"
    m = _WIN_TARGET.match(t)                  # "maximize firefox", "restore steam", "minimize discord"
    # "hide notifications" e' il non disturbare, non una finestra da ridurre (19/12/2026)
    if m and m.group(1) not in ("everything", "all", "all windows") and not re.match(r"(notifications?|messages|alerts|popups)$", m.group(1)):
        verb = t.split()[0] if t.split()[0] != "please" else t.split()[1]
        return "win_max" if verb.startswith("maxim") else "win_min" if verb.startswith(("minim", "hide")) \
            else "win_unmax"
    for fn in (detect_type, detect_key, detect_game, detect_app, detect_window):
        try:
            r = fn(text)
        except Exception:
            r = None
        if r:
            return r
    return None
