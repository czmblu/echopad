"""EchoPad: games (diviso da echopad.py l'01/12/2026)."""
import datetime
import hashlib
import json
import os
import math
import re
import random
import secrets
import shutil
import socket
import sys
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import urllib.parse
from urllib.parse import urlparse, parse_qs
import collections

from . import config, obs, routines, sensors, windowing


# ---------------------------------------------------------------------------
# Scheda Giochi (21/11/2026): giochi Steam installati, copertine dalla cache di Steam, ore totali (localconfig.vdf)
# e tempo di gioco contato da EchoPad (oggi, settimana) guardando quale gioco Steam e' aperto ("SteamLaunch AppId=N").
# Il conteggio e' generico: vale per ogni gioco Steam; i giochi fuori da Steam si potranno aggiungere dopo.
# ---------------------------------------------------------------------------
def _win_steam_dir():
    """Windows: la cartella di Steam dal registro (o quella predefinita)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            return os.path.normpath(winreg.QueryValueEx(k, "SteamPath")[0])
    except OSError:
        return os.path.expandvars(r"%ProgramFiles(x86)%\Steam")


STEAM_DIR = (config._first_dir(config.CFG["steam_dir"] or "", _win_steam_dir()) if config.WINDOWS else
             config._first_dir(config.CFG["steam_dir"] or "", "~/.steam/debian-installation", "~/.local/share/Steam",
                               "~/.var/app/com.valvesoftware.Steam/.local/share/Steam", "~/.steam/steam"))


PLAYTIME_FILE = os.path.join(config.CONFIG_DIR, "playtime.json")


NOT_GAMES = re.compile(r"Proton|Steam Linux Runtime|Steamworks Common|Steam Audio|SteamVR", re.I)


_play = {"now": None, "since": 0.0, "data": None, "dirty": False, "lock": threading.Lock()}


_games_cache = {"at": 0.0, "list": []}


def _vdf(text):
    toks = re.findall(r'"((?:[^"\\]|\\.)*)"|([{}])', text)
    def parse(i):
        d = {}
        while i < len(toks):
            s_, b = toks[i]
            if b == "}":
                return d, i + 1
            if i + 1 >= len(toks):
                break
            key, (s2, b2) = s_, toks[i + 1]
            if b2 == "{":
                val, i = parse(i + 2)
            else:
                val, i = s2, i + 2
            d[key] = val
        return d, i
    return parse(0)[0]


def _steam_libraries():
    libs = [STEAM_DIR]
    try:
        d = _vdf(open(os.path.join(STEAM_DIR, "steamapps", "libraryfolders.vdf"), encoding="utf-8").read())
        for v in (d.get("libraryfolders") or {}).values():
            if isinstance(v, dict) and v.get("path") and v["path"] not in libs:
                libs.append(v["path"])
    except (OSError, ValueError):
        pass
    return libs


def _steam_playtimes():
    out = {}
    try:
        for user in os.listdir(os.path.join(STEAM_DIR, "userdata")):
            p = os.path.join(STEAM_DIR, "userdata", user, "config", "localconfig.vdf")
            if not os.path.exists(p):
                continue
            d = _vdf(open(p, encoding="utf-8", errors="ignore").read())
            apps = d.get("UserLocalConfigStore", {}).get("Software", {}).get("Valve", {}).get("Steam", {}).get("apps", {})
            for appid, e in apps.items():
                if isinstance(e, dict):
                    out[appid] = {"min": int(e.get("Playtime") or 0), "last": int(e.get("LastPlayed") or 0)}
    except (OSError, ValueError):
        pass
    return out


def _cover_path(appid):
    base = os.path.join(STEAM_DIR, "appcache", "librarycache", str(appid))
    found = {}
    for root, _, files in os.walk(base):
        for f in files:
            found.setdefault(f, os.path.join(root, f))
    for name in ("library_600x900.jpg", "library_capsule.jpg", "library_header.jpg"):
        if name in found:
            return found[name]
    return None


def _playtime_data():
    if _play["data"] is None:
        try:
            with open(PLAYTIME_FILE) as f:
                _play["data"] = json.load(f)
        except (OSError, ValueError):
            _play["data"] = {}
    return _play["data"]


def _gdl_instances():
    """Cartella dei modpack di GDLauncher. Se l'utente ha spostato i dati, il posto nuovo e' scritto in
    "runtime_path_override" (GDLauncher stesso fa cosi')."""
    d = config._first_dir(config.CFG["gdlauncher_dir"] or "", os.path.expandvars(r"%APPDATA%\gdlauncher_carbon")
                          if config.WINDOWS else "~/.local/share/gdlauncher_carbon")
    try:
        with open(os.path.join(d, "runtime_path_override"), encoding="utf-8") as f:
            moved = f.read().strip()
        if os.path.isdir(os.path.join(moved, "instances")):
            return os.path.join(moved, "instances")
    except (OSError, ValueError):
        pass
    return os.path.join(d, "data", "instances")


GDL_INSTANCES = _gdl_instances()


GDL_DESKTOP = os.path.expanduser("~/.local/share/applications/GDLauncher.desktop")


PRISM_INSTANCES = os.path.join(config._first_dir(config.CFG["prism_dir"] or "", *(
    (os.path.expandvars(r"%APPDATA%\PrismLauncher"),) if config.WINDOWS else
    ("~/.local/share/PrismLauncher", "~/.var/app/org.prismlauncher.PrismLauncher/data/PrismLauncher"))), "instances")


PRISM_CMD = [["prismlauncher"], ["flatpak", "run", "org.prismlauncher.PrismLauncher"]]


# Windows (12/12/2026): l'installer per l'utente, quello per tutti, e la versione portatile (l'exe sta con i dati)
PRISM_EXE = (r"%LOCALAPPDATA%\Programs\PrismLauncher\prismlauncher.exe", r"%ProgramFiles%\PrismLauncher\prismlauncher.exe")


def _prism_command():
    if not config.WINDOWS:
        return windowing.pick_command(PRISM_CMD)
    exe = [os.path.expandvars(p) for p in PRISM_EXE] + [os.path.join(os.path.dirname(PRISM_INSTANCES), "prismlauncher.exe")]
    return next(([p] for p in exe if os.path.isfile(p)), None)


MC_LOADERS = {"net.fabricmc.fabric-loader": "Fabric", "net.minecraftforge": "Forge", "net.neoforged": "NeoForge",
              "org.quiltmc.quilt-loader": "Quilt"}


def _mc_instances():
    """Istanze (modpack) di GDLauncher come giochi: id "mc:<nome>", ore e ultima partita da instance.json."""
    out = []
    try:
        names = sorted(os.listdir(GDL_INSTANCES))
    except OSError:
        return out
    for n in names:
        try:
            with open(os.path.join(GDL_INSTANCES, n, "instance.json"), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        ver = (d.get("game_configuration") or {}).get("version") or {}
        loader = ((ver.get("modloaders") or [{}])[0] or {}).get("type")
        last = 0
        if d.get("last_played"):
            try:
                last = int(datetime.datetime.fromisoformat(d["last_played"][:19]).replace(
                    tzinfo=datetime.timezone.utc).timestamp())
            except ValueError:
                pass
        out.append({"appid": "mc:" + n, "name": d.get("name") or n, "kind": "mc",
                    "sub": "Minecraft " + str(ver.get("release", "")) + (" · " + loader if loader else ""),
                    "hours": round((d.get("seconds_played") or 0) / 3600, 1), "last": last, "cover": False})
    return out


def _prism_instances():
    """Istanze di Prism Launcher: id "mcp:<cartella>", nome, ore e ultima partita da instance.cfg."""
    out = []
    try:
        names = sorted(os.listdir(PRISM_INSTANCES))
    except OSError:
        return out
    for n in names:
        cfg = {}
        try:
            for line in open(os.path.join(PRISM_INSTANCES, n, "instance.cfg"), encoding="utf-8", errors="ignore"):
                k, sep, v = line.strip().partition("=")
                if sep:
                    cfg[k] = v
        except OSError:
            continue
        ver, loader = "", None
        try:
            with open(os.path.join(PRISM_INSTANCES, n, "mmc-pack.json"), encoding="utf-8") as f:
                for c in json.load(f).get("components", []):
                    if c.get("uid") == "net.minecraft":
                        ver = c.get("version", "")
                    loader = loader or MC_LOADERS.get(c.get("uid"))
        except (OSError, ValueError):
            pass
        try:
            hours = round(int(cfg.get("totalTimePlayed", 0)) / 3600, 1)
            last = int(cfg.get("lastLaunchTime", 0)) // 1000
        except ValueError:
            hours, last = 0, 0
        out.append({"appid": "mcp:" + n, "name": cfg.get("name") or n, "kind": "mc",
                    "sub": "Minecraft " + ver + (" · " + loader if loader else "") + " · Prism",
                    "hours": hours, "last": last, "cover": False})
    return out


_win_installdirs = {"at": 0.0, "map": {}}


def _win_minecraft(cmdline):
    """"mc:<modpack>" o "mcp:<istanza>" se questa riga di comando di java usa la cartella di un'istanza."""
    c = cmdline.replace("\\", "/")
    for prefix, top in (("mc:", GDL_INSTANCES), ("mcp:", PRISM_INSTANCES)):
        m = re.search(re.escape(top.replace("\\", "/")) + "/([^/\"]+)", c, re.I)
        if m:
            return prefix + m.group(1)
    return None


def _win_running_game():
    """Windows: un processo che parte da steamapps\\common\\<cartella> = il gioco con quella cartella."""
    if time.time() - _win_installdirs["at"] > 300:          # cartella -> appid dai manifest, ogni 5 minuti
        m = {}
        for lib in _steam_libraries():
            sa = os.path.join(lib, "steamapps")
            try:
                for f in os.listdir(sa):
                    if f.startswith("appmanifest_") and f.endswith(".acf"):
                        st = _vdf(open(os.path.join(sa, f), encoding="utf-8", errors="replace").read()).get("AppState") or {}
                        if st.get("installdir") and st.get("appid"):
                            m[st["installdir"].lower()] = str(st["appid"])
            except (OSError, ValueError):
                continue
        _win_installdirs.update(at=time.time(), map=m)
    for pid, exe in config.winsys.process_list():
        if not exe.lower().endswith(".exe") or exe.lower() in ("steam.exe", "steamwebhelper.exe"):
            continue
        if exe.lower() in ("java.exe", "javaw.exe"):
            mc = _win_minecraft(config.winsys.process_cmdline(pid))
            if mc:
                return mc
        path = (config.winsys.process_path(pid) or "").lower()
        mm = re.search(r"\\steamapps\\common\\([^\\]+)\\", path)
        if mm and mm.group(1) in _win_installdirs["map"]:
            return _win_installdirs["map"][mm.group(1)]
    return None


def _running_game():
    if config.WINDOWS:
        return _win_running_game()
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/cmdline", "rb") as f:
                c = f.read().replace(b"\0", b" ").decode("utf-8", "ignore")
        except OSError:
            continue
        if "SteamLaunch" in c:
            m = re.search(r"AppId=(\d+)", c)
            if m:
                return m.group(1)
        if "gdlauncher_carbon/data/instances/" in c and ("java" in c.split(" ", 1)[0]):
            m = re.search(r"gdlauncher_carbon/data/instances/([^/]+)/", c)
            if m:
                return "mc:" + m.group(1)
        if "PrismLauncher/instances/" in c and ("java" in c.split(" ", 1)[0]):
            m = re.search(r"PrismLauncher/instances/([^/]+)/", c)
            if m:
                return "mcp:" + m.group(1)
    return None


PLAY_EVERY = 5      # secondi tra un controllo e l'altro (le routine "quando parte un gioco" partono subito)


def watch_playtime():
    """Ogni 5 s: quale gioco e' aperto? Somma i secondi per giorno in playtime.json e, quando un gioco parte,
    fa partire le routine collegate a quel gioco."""
    last_save = time.time()
    while True:
        try:
            g = _running_game()
            started = None
            with _play["lock"]:
                if g != _play["now"]:
                    if g:
                        started = g
                    _play.update(now=g, since=time.time() if g else 0.0)
                if g:
                    day = time.strftime("%Y-%m-%d")
                    data = _playtime_data()
                    data.setdefault(day, {})
                    data[day][g] = data[day].get(g, 0) + PLAY_EVERY
                    _play["dirty"] = True
                if _play["dirty"] and time.time() - last_save > 60:
                    keep = time.strftime("%Y-%m-%d", time.localtime(time.time() - 400 * 86400))
                    data = {k: v for k, v in _playtime_data().items() if k >= keep}
                    _play["data"] = data
                    with open(PLAYTIME_FILE + ".tmp", "w") as f:
                        json.dump(data, f)
                    os.replace(PLAYTIME_FILE + ".tmp", PLAYTIME_FILE)
                    _play["dirty"] = False
                    last_save = time.time()
            if started:
                routines.routines_on_game(started)
        except Exception as e:
            print("tempo di gioco:", e)
        time.sleep(PLAY_EVERY)


def games_list():
    if time.time() - _games_cache["at"] > 60:
        times = _steam_playtimes()
        games = []
        for lib in _steam_libraries():
            sa = os.path.join(lib, "steamapps")
            try:
                files = [f for f in os.listdir(sa) if f.startswith("appmanifest_") and f.endswith(".acf")]
            except OSError:
                continue
            for f in files:
                try:
                    st = _vdf(open(os.path.join(sa, f), encoding="utf-8", errors="ignore").read()).get("AppState", {})
                except OSError:
                    continue
                appid, name = st.get("appid"), st.get("name", "")
                if not appid or NOT_GAMES.search(name) or appid in ("228980",):
                    continue
                t = times.get(appid, {})
                games.append({"appid": appid, "name": name, "hours": round(t.get("min", 0) / 60, 1),
                              "last": t.get("last") or int(st.get("LastPlayed") or 0),
                              "cover": bool(_cover_path(appid))})
        games += _mc_instances() + _prism_instances()
        games.sort(key=lambda g: -g["last"])
        _games_cache.update(at=time.time(), list=games)
    today = time.strftime("%Y-%m-%d")
    week = [time.strftime("%Y-%m-%d", time.localtime(time.time() - i * 86400)) for i in range(7)]
    with _play["lock"]:
        data = _playtime_data()
        out = []
        for g in _games_cache["list"]:
            out.append(dict(g, today=data.get(today, {}).get(g["appid"], 0),
                            week=sum(data.get(d, {}).get(g["appid"], 0) for d in week)))
        now = _play["now"]
        days = [{"day": d, "sec": sum(data.get(d, {}).values())} for d in reversed(week)]
    playing = None
    if now:
        g = next((x for x in out if x["appid"] == now), {"name": "App " + now, "appid": now})
        playing = {"appid": now, "name": g["name"], "since": _play["since"]}
    return {"games": out, "playing": playing, "days": days,
            "today": days[-1]["sec"] if days else 0, "week": sum(d["sec"] for d in days)}


def playing_now():
    g = _play["now"]
    if not g:
        return None
    name = next((x["name"] for x in _games_cache["list"] if x["appid"] == g), None) or game_name(g)
    return {"appid": g, "name": name, "since": _play["since"]}


def game_name(appid):
    if str(appid).startswith(("mc:", "mcp:")):
        return str(appid).split(":", 1)[1]
    for lib in _steam_libraries():
        try:
            st = _vdf(open(os.path.join(lib, "steamapps", f"appmanifest_{appid}.acf"), encoding="utf-8",
                           errors="ignore").read()).get("AppState", {})
            if st.get("name"):
                return st["name"]
        except OSError:
            continue
    return "Game"


def play_status():
    """Per la scheda di gioco: gioco, tempo della sessione e di oggi, CPU/GPU, OBS."""
    p = playing_now()
    today = 0
    if p:
        with _play["lock"]:
            today = _playtime_data().get(time.strftime("%Y-%m-%d"), {}).get(p["appid"], 0)
    t = sensors.temps_status()
    return {"playing": p, "today": today, "cpu": t.get("cpu"), "gpu": t.get("gpu"), "cpu_use": t.get("use"),
            "gpu_use": sensors._gpu_temp.get("use"), "hero": bool(p and _hero_path(p["appid"])),
            "obs": {"connected": obs._obs["ws"] is not None, "rec": obs._obs["rec"], "since": obs._obs["since"],
                    "replay": obs._obs["replay"], "paused": obs._obs["paused"]}, "now": time.time()}


def _hero_path(appid):
    base = os.path.join(STEAM_DIR, "appcache", "librarycache", str(appid))
    for root, _, files in os.walk(base):
        if "library_hero.jpg" in files:
            return os.path.join(root, "library_hero.jpg")
    return None


def _win_open_gdl():
    """Windows: porta davanti GDLauncher se e' aperto, se no lo avvia dal suo collegamento nel menu Start."""
    win = next((w for w in config.winsys.windows() if w["exe"] == "gdlauncher"), None)
    if win:
        config.winsys.activate(win["id"])
        return
    link = config.winsys.start_menu("GDLauncher")
    if not link:
        raise RuntimeError("GDLauncher not found")
    config.winsys.open_path(link, front=True)


def launch_game(appid):
    appid = str(appid)
    if appid.startswith("mcp:"):
        # Prism Launcher sa avviare un'istanza da fuori
        name = appid[4:]
        if not os.path.isdir(os.path.join(PRISM_INSTANCES, name)):
            raise RuntimeError("Instance not found")
        cmd = _prism_command()
        if not cmd:
            raise RuntimeError("Prism Launcher not found")
        config.launch(cmd + ["--launch", name])
        return f"Starting {game_name(appid)}…"
    if appid.startswith("mc:"):
        # GDLauncher non sa avviare un'istanza da fuori (accetta solo i link di condivisione): lo apro e basta
        name = appid[3:]
        if not os.path.isdir(os.path.join(GDL_INSTANCES, name)):
            raise RuntimeError("Modpack not found")
        if config.WINDOWS:
            _win_open_gdl()
            return f"GDLauncher: press Play on {name}"
        cmd = None
        try:
            for line in open(GDL_DESKTOP):
                if line.startswith("Exec="):
                    cmd = line[5:].strip().split()
        except OSError:
            pass
        if not cmd:
            raise RuntimeError("GDLauncher not found")
        windowing.open_app("GDLauncher", cmd, {"class": "@gddesktop"})
        return f"GDLauncher: press Play on {name}"
    if not re.fullmatch(r"\d+", appid):
        raise RuntimeError("Invalid game")
    # Steam .deb o di sistema; altrimenti (Flatpak) il link steam:// lo apre chi lo gestisce
    if config.WINDOWS:
        config.winsys.open_path(f"steam://rungameid/{appid}")
    else:
        config.launch(["steam", f"steam://rungameid/{appid}"] if shutil.which("steam") else ["xdg-open", f"steam://rungameid/{appid}"])
    name = next((g["name"] for g in _games_cache["list"] if g["appid"] == str(appid)), "the game")
    return f"Starting {name}…"
