"""EchoPad: obs (diviso da echopad.py l'01/12/2026)."""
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

from . import app_buttons, config, discord, media, windowing


# ---------------------------------------------------------------------------
# OBS: sta registrando? (pallino nella barra in basso)
# Un collegamento obs-websocket sempre aperto: OBS avvisa da solo quando la
# registrazione parte o si ferma. Password in ~/echo-voice/obs.conf (la stessa di Echo).
# ---------------------------------------------------------------------------
# password di obs-websocket: config "obs_conf", poi ~/.config/echopad/obs.conf, poi quella di Echo
OBS_CONF = next((p for p in (os.path.expanduser(config.CFG["obs_conf"] or ""), os.path.join(config.CONFIG_DIR, "obs.conf"),
                             os.path.join(config.ASSISTANT_DIR, "obs.conf")) if p and os.path.isfile(p)),
                os.path.join(config.CONFIG_DIR, "obs.conf"))


_obs = {"rec": None, "since": 0.0, "replay": None,   # rec: True registra, False no, None = OBS chiuso
        "paused": False, "scene": None, "scenes": [],  # since: inizio registrazione; replay: replay buffer attivo
        "ws": None, "loop": None, "clip": None}        # ws/loop: per mandare comandi; clip: ultima clip salvata


_obs_pending = {}          # requestId -> {"ev": Event, "d": risposta}


_obs_next = [0]


def _obs_settings():
    cfg = {"host": "localhost", "port": "4455", "password": ""}
    try:
        for line in open(OBS_CONF, encoding="utf-8-sig"):
            k, sep, v = line.strip().partition(":")
            if sep and k.strip().lower() in cfg:
                cfg[k.strip().lower()] = v.strip()
    except OSError:
        pass
    return cfg


async def _obs_session():
    import base64
    import hashlib
    import websockets
    cfg = _obs_settings()
    url = f"ws://{cfg['host']}:{cfg['port']}"
    async with websockets.connect(url, subprotocols=["obswebsocket.json"],
                                  open_timeout=3, ping_interval=20) as ws:
        hello = json.loads(await ws.recv()).get("d", {})
        ident = {"rpcVersion": 1, "eventSubscriptions": 64 | 4}     # 64 = uscite, 4 = scene
        auth = hello.get("authentication")
        if auth:
            secret = base64.b64encode(hashlib.sha256((cfg["password"] + auth["salt"]).encode()).digest())
            ident["authentication"] = base64.b64encode(
                hashlib.sha256(secret + auth["challenge"].encode()).digest()).decode()
        await ws.send(json.dumps({"op": 1, "d": ident}))
        await ws.recv()                                         # Identified
        await ws.send(json.dumps({"op": 6, "d": {"requestType": "GetRecordStatus", "requestId": "rec"}}))
        await ws.send(json.dumps({"op": 6, "d": {"requestType": "GetReplayBufferStatus", "requestId": "rb"}}))
        await ws.send(json.dumps({"op": 6, "d": {"requestType": "GetSceneList", "requestId": "scenes"}}))
        import asyncio
        _obs.update(ws=ws, loop=asyncio.get_running_loop())
        async for raw in ws:
            msg = json.loads(raw)
            d = msg.get("d", {})
            if msg.get("op") == 7 and d.get("requestId") in _obs_pending:
                slot = _obs_pending.pop(d["requestId"])
                slot["d"] = d
                slot["ev"].set()
            elif msg.get("op") == 7 and d.get("requestId") == "scenes":
                rd = d.get("responseData") or {}
                _obs["scenes"] = [x.get("sceneName") for x in reversed(rd.get("scenes") or [])]
                _obs["scene"] = rd.get("currentProgramSceneName")
            elif msg.get("op") == 5 and d.get("eventType") == "CurrentProgramSceneChanged":
                _obs["scene"] = (d.get("eventData") or {}).get("sceneName")
            elif msg.get("op") == 5 and d.get("eventType") in ("SceneListChanged", "SceneNameChanged",
                                                               "SceneCreated", "SceneRemoved"):
                await ws.send(json.dumps({"op": 6, "d": {"requestType": "GetSceneList", "requestId": "scenes"}}))
            elif msg.get("op") == 7 and d.get("requestId") == "rec":
                rd = d.get("responseData") or {}
                _obs["rec"] = bool(rd.get("outputActive"))
                _obs["paused"] = bool(rd.get("outputPaused"))
                _obs["since"] = time.time() - (rd.get("outputDuration") or 0) / 1000 if _obs["rec"] else 0.0
            elif msg.get("op") == 7 and d.get("requestId") == "rb":
                _obs["replay"] = bool((d.get("responseData") or {}).get("outputActive"))
            elif msg.get("op") == 5 and d.get("eventType") == "RecordStateChanged":
                ed = d.get("eventData") or {}
                if ed.get("outputState") in ("OBS_WEBSOCKET_OUTPUT_STARTED", "OBS_WEBSOCKET_OUTPUT_STOPPED") \
                        or "outputState" not in ed:
                    _obs["rec"] = bool(ed.get("outputActive"))
                    _obs["since"] = time.time() if _obs["rec"] else 0.0
                    _obs["paused"] = False
                elif ed.get("outputState") == "OBS_WEBSOCKET_OUTPUT_PAUSED":
                    _obs["paused"] = True
                elif ed.get("outputState") == "OBS_WEBSOCKET_OUTPUT_RESUMED":
                    _obs["paused"] = False
            elif msg.get("op") == 5 and d.get("eventType") == "ReplayBufferStateChanged":
                _obs["replay"] = bool((d.get("eventData") or {}).get("outputActive"))


# ---------------------------------------------------------------------------
# Scheda OBS: comandi mandati sullo stesso collegamento obs-websocket (vale anche senza Echo).
# Le clip sono come quelle di Echo: il replay buffer di OBS tiene 5 minuti; "clip" salva e poi ffmpeg
# tiene solo gli ultimi 30 secondi (senza ricodificare), "clip_long" tiene tutti e 5 i minuti.
# ---------------------------------------------------------------------------
OBS_SHORT_CLIP = 30


def obs_request(rtype, data=None, timeout=4):
    import asyncio
    ws, loop = _obs["ws"], _obs["loop"]
    if not ws or not loop:
        raise RuntimeError("OBS is closed")
    _obs_next[0] += 1
    rid = f"echopad-{_obs_next[0]}"
    slot = {"ev": threading.Event(), "d": None}
    _obs_pending[rid] = slot
    d = {"requestType": rtype, "requestId": rid}
    if data:
        d["requestData"] = data
    asyncio.run_coroutine_threadsafe(ws.send(json.dumps({"op": 6, "d": d})), loop)
    if not slot["ev"].wait(timeout) or not slot["d"]:
        _obs_pending.pop(rid, None)
        raise RuntimeError("OBS didn't answer")
    st = slot["d"].get("requestStatus") or {}
    if not st.get("result"):
        code = st.get("code")
        raise RuntimeError(st.get("comment") or {500: "Already running", 501: "Not running"}.get(code, f"OBS error {code}"))
    return slot["d"].get("responseData") or {}


def _replay_active():
    """Il replay buffer sta registrando? None se in OBS non e' attivato (li' obs-websocket da' errore)."""
    try:
        return bool(obs_request("GetReplayBufferStatus").get("outputActive"))
    except RuntimeError as e:
        if "not available" in str(e).lower():
            return None
        raise


def _replay_start():
    """Accende il replay buffer e controlla che sia partito: OBS risponde subito, ma a volte prima chiede qualcosa
    in una finestra sul PC (es. "non hai aggiunto nessuna fonte")."""
    obs_request("StartReplayBuffer")
    limit = time.time() + 4
    while time.time() < limit:
        if _replay_active():
            return
        time.sleep(0.2)
    raise RuntimeError("It didn't start: look at OBS on the PC")


def _obs_trim(before, seconds):
    """Aspetta il file salvato dal replay buffer e, se seconds, ne tiene solo la coda."""
    path = None
    for _ in range(40):
        time.sleep(0.5)
        try:
            path = obs_request("GetLastReplayBufferReplay").get("savedReplayPath")
        except Exception:
            path = None
        if path and path != before and os.path.exists(path):
            break
    else:
        _obs["clip"] = {"ok": False, "t": time.time(), "text": "Clip not found"}
        return
    size = -1
    for _ in range(20):                      # aspetta che OBS finisca di scrivere
        cur = os.path.getsize(path)
        if cur == size:
            break
        size = cur
        time.sleep(0.5)
    out = path
    ffmpeg = config.ffmpeg()
    if seconds and not ffmpeg:
        _obs["clip"] = {"ok": True, "t": time.time(),
                        "text": os.path.basename(out) + " (full 5 min: ffmpeg is missing)"}
        return
    if seconds:
        base, ext = os.path.splitext(path)
        cand = f"{base} ({seconds}s){ext}"
        r = subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-sseof", f"-{seconds}", "-i", path,
                            "-map", "0", "-c", "copy", cand], capture_output=True, text=True, timeout=120)
        if r.returncode == 0 and os.path.exists(cand) and os.path.getsize(cand) > 0:
            os.remove(path)
            out = cand
    _obs["clip"] = {"ok": True, "t": time.time(), "text": os.path.basename(out)}


def obs_command(cmd, arg=None):
    if cmd == "open":
        label, _, launch_cmd, rule = app_buttons.APP_CATALOG["obs"]
        windowing.open_app(label, launch_cmd, rule)
        return "Opening OBS…"
    if cmd == "rec_start":
        obs_request("StartRecord")
        return "Recording started"
    if cmd == "rec_stop":
        # OBS a volte ci mette qualche secondo a chiudere il file: aspetto la conferma vera (evento
        # RecordStateChanged) e, se la registrazione e' ancora attiva, ci riprovo una volta
        if not obs_request("GetRecordStatus").get("outputActive"):
            _obs["rec"] = False
            return "Not recording"
        for attempt in range(2):
            try:
                obs_request("StopRecord", timeout=15)
            except RuntimeError as e:
                if "not active" in str(e).lower() or "not running" in str(e).lower():
                    break
                if attempt:
                    raise
            limit = time.time() + 10
            while time.time() < limit:
                if not obs_request("GetRecordStatus").get("outputActive"):
                    _obs.update(rec=False, since=0.0, paused=False)
                    return "Recording stopped"
                time.sleep(0.3)
        raise RuntimeError("OBS didn't stop the recording")
    if cmd == "rec_pause":
        obs_request("ResumeRecord" if _obs["paused"] else "PauseRecord")
        return "Recording resumed" if _obs["paused"] else "Recording paused"
    if cmd in ("replay_start", "clip", "clip_long") and _replay_active() is None:
        raise RuntimeError("Turn on the replay buffer in OBS: Settings → Output")
    if cmd == "replay_start":
        _replay_start()
        return "Replay buffer on"
    if cmd == "replay_stop":
        obs_request("StopReplayBuffer")
        return "Replay buffer off"
    if cmd in ("clip", "clip_long"):
        if not _replay_active():
            _replay_start()
            return "Replay buffer started: clips work from now on"
        try:
            before = obs_request("GetLastReplayBufferReplay").get("savedReplayPath")
        except Exception:
            before = None
        obs_request("SaveReplayBuffer")
        _obs["clip"] = {"ok": None, "t": time.time(), "text": "Saving…"}
        threading.Thread(target=_obs_trim, args=(before, OBS_SHORT_CLIP if cmd == "clip" else 0),
                         daemon=True).start()
        return "Clip saved (last 30 s)" if cmd == "clip" else "Clip saved (last 5 min)"
    if cmd == "settings":
        try:
            return obs_apply_settings(arg or "{}")
        finally:
            _obs["set_at"] = 0
    if cmd == "scene":
        if arg not in _obs["scenes"]:
            raise RuntimeError("Unknown scene")
        obs_request("SetCurrentProgramScene", {"sceneName": arg})
        return "Scene: " + arg
    raise KeyError(cmd)


# Impostazioni dall'Echo: FPS (SetVideoSettings), bitrate e qualita' (preset) dell'encoder della registrazione.
# obs-websocket non sa cambiare le impostazioni dell'encoder: le scrivo in recordEncoder.json del profilo e
# faccio ricaricare il profilo a OBS (passa a un profilo temporaneo e torna indietro, poi lo cancella).
# Si puo' solo a registrazione ferma (come nelle impostazioni di OBS); il replay buffer lo fermo e lo riaccendo.
OBS_PROFILES = (os.path.expandvars(r"%APPDATA%\obs-studio\basic\profiles") if config.WINDOWS
                else os.path.expanduser("~/.config/obs-studio/basic/profiles"))


OBS_PRESETS = ("p1", "p2", "p3", "p4", "p5", "p6", "p7")


OBS_FPS = (24, 30, 48, 60, 120, 144, 240)


def _obs_profile_dir():
    name = obs_request("GetProfileList").get("currentProfileName")
    try:
        for d in sorted(os.listdir(OBS_PROFILES)):
            ini = os.path.join(OBS_PROFILES, d, "basic.ini")
            try:
                for line in open(ini, encoding="utf-8-sig"):
                    if line.strip() == f"Name={name}":
                        return name, os.path.join(OBS_PROFILES, d)
            except OSError:
                continue
    except OSError:
        pass
    raise RuntimeError("OBS profile folder not found")


def _obs_encoder_file():
    """(profilo, percorso del json dell'encoder, impostazioni) della registrazione in modalita' Avanzata."""
    mode = obs_request("GetProfileParameter", {"parameterCategory": "Output", "parameterName": "Mode"})
    if (mode.get("parameterValue") or mode.get("defaultParameterValue")) != "Advanced":
        raise RuntimeError("Set OBS output mode to Advanced")
    enc = obs_request("GetProfileParameter", {"parameterCategory": "AdvOut", "parameterName": "RecEncoder"})
    name, d = _obs_profile_dir()
    use_stream = (enc.get("parameterValue") or "none") == "none"   # "come lo streaming"
    path = os.path.join(d, "streamEncoder.json" if use_stream else "recordEncoder.json")
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    if use_stream:
        enc = obs_request("GetProfileParameter", {"parameterCategory": "AdvOut", "parameterName": "Encoder"})
    return name, path, cfg, enc.get("parameterValue") or enc.get("defaultParameterValue")


def _is_nvenc(enc):
    """Modo CQ e qualita' P1-P7 sono di NVENC: con gli altri encoder (x264, AMD, Intel) si cambia solo il bitrate."""
    return "nvenc" in (enc or "").lower()


def obs_settings():
    v = obs_request("GetVideoSettings")
    fps = round((v.get("fpsNumerator") or 0) / max(1, v.get("fpsDenominator") or 1))
    out = {"fps": fps, "res": f"{v.get('outputWidth')}×{v.get('outputHeight')}"}
    try:
        _, _, cfg, enc = _obs_encoder_file()
        out.update(encoder=enc, nvenc=_is_nvenc(enc), rate=cfg.get("rate_control", "CBR"), bitrate=int(cfg.get("bitrate", 10000 if _is_nvenc(enc) else 2500)),
                   cqp=int(cfg.get("cqp", 20)), preset=cfg.get("preset", cfg.get("preset2", "p5")))
    except RuntimeError as e:
        out["error"] = str(e)
    return out


def _obs_wait_profile(name, seconds=8):
    limit = time.time() + seconds
    while time.time() < limit:
        if obs_request("GetProfileList").get("currentProfileName") == name:
            time.sleep(0.3)
            return True
        time.sleep(0.2)
    return False


def obs_apply_settings(raw):
    want = json.loads(raw)
    if obs_request("GetRecordStatus").get("outputActive"):
        raise RuntimeError("Stop the recording first")
    cur = obs_settings()
    replay = _replay_active()
    fps = int(want.get("fps", cur["fps"]))
    bitrate = int(want.get("bitrate", cur.get("bitrate", 10000)))
    preset = str(want.get("preset", cur.get("preset", "p5")))
    # CBR = bitrate fisso (il solito); CQP = qualita' costante, si sceglie il livello (piu' basso = piu' bello)
    rate = str(want.get("rate", "CBR")).upper()
    cqp = int(want.get("cqp", cur.get("cqp", 20)))
    nvenc = cur.get("nvenc", True)
    if not nvenc:
        rate, preset, cqp = "CBR", "p5", 20                      # non si toccano (vedi _is_nvenc)
    if fps not in OBS_FPS or not 1000 <= bitrate <= 150000 or preset not in OBS_PRESETS \
            or rate not in ("CBR", "CQP") or not 10 <= cqp <= 35:
        raise RuntimeError("Invalid settings")
    enc_changed = bitrate != cur.get("bitrate") if not nvenc else (rate != cur.get("rate") or preset != cur.get("preset") or
                   (rate == "CBR" and bitrate != cur.get("bitrate")) or (rate == "CQP" and cqp != cur.get("cqp")))
    if fps == cur["fps"] and not enc_changed:
        return "Nothing to change"
    if replay:
        obs_request("StopReplayBuffer")
        limit = time.time() + 8
        while time.time() < limit and _replay_active():
            time.sleep(0.3)
    try:
        if fps != cur["fps"]:
            obs_request("SetVideoSettings", {"fpsNumerator": fps, "fpsDenominator": 1})
            # SetVideoSettings salva gli FPS come "frazionari": per i valori del menu di OBS li rimetto "comuni",
            # cosi' nelle impostazioni di OBS si vede come prima (il video e' lo stesso)
            if fps in (30, 48, 60):
                for k, v in (("FPSCommon", str(fps)), ("FPSType", "0")):
                    obs_request("SetProfileParameter", {"parameterCategory": "Video", "parameterName": k,
                                                        "parameterValue": v})
        if enc_changed:
            name, path, cfg, _ = _obs_encoder_file()
            # NVENC di OBS 30+ legge "preset"; "preset2" e' quello del vecchio encoder (lo scrivo uguale)
            if nvenc:
                cfg.update(rate_control=rate, bitrate=bitrate, cqp=cqp, preset=preset, preset2=preset)
            else:
                cfg.update(rate_control="CBR", bitrate=bitrate)
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(cfg, f)
            os.replace(path + ".tmp", path)
            # OBS cambia profilo un attimo dopo aver risposto: ogni passaggio aspetta che sia finito davvero,
            # altrimenti si torna indietro prima di essere partiti e OBS resta sul profilo temporaneo
            tmp = "EchoPad reload"
            obs_request("CreateProfile", {"profileName": tmp}, timeout=10)     # ci passa sopra da solo
            _obs_wait_profile(tmp)
            obs_request("SetCurrentProfile", {"profileName": name}, timeout=10)
            if not _obs_wait_profile(name):
                raise RuntimeError("OBS didn't switch back to profile " + name)
            try:
                obs_request("RemoveProfile", {"profileName": tmp}, timeout=10)
            except RuntimeError:
                pass
    finally:
        if replay:
            time.sleep(0.5)
            try:
                obs_request("StartReplayBuffer")
            except RuntimeError:
                pass
    q = f"{bitrate / 1000:g} Mbps" if rate == "CBR" else f"CQ {cqp}"
    return f"Saved: {fps} FPS · {q}" + (f" · {preset.upper()}" if nvenc else "")


def obs_status():
    out = {"connected": _obs["ws"] is not None, "rec": _obs["rec"], "since": _obs["since"],
           "paused": _obs["paused"], "replay": _obs["replay"], "scene": _obs["scene"],
           "scenes": _obs["scenes"], "clip": _obs["clip"], "now": time.time()}
    if out["connected"]:
        try:
            st = obs_request("GetStats", timeout=2)
            # frame persi: rendering (GPU occupata) ed encoder (NVENC in ritardo). Durante una registrazione si
            # contano da quando e' partita (il primo controllo dopo l'avvio fa da punto zero), se no da quando
            # OBS e' aperto. pct = la peggiore delle due percentuali.
            cnt = [st.get("renderSkippedFrames") or 0, st.get("renderTotalFrames") or 0,
                   st.get("outputSkippedFrames") or 0, st.get("outputTotalFrames") or 0]
            if _obs["rec"]:
                if _obs.get("drop_since") != _obs["since"]:
                    _obs["drop_base"], _obs["drop_since"] = cnt, _obs["since"]
                base = _obs["drop_base"]
            else:
                base = [0, 0, 0, 0]
            d = [max(0, a - b) for a, b in zip(cnt, base)]
            pct = max(d[0] / d[1] if d[1] else 0, d[2] / d[3] if d[3] else 0) * 100
            out["stats"] = {"fps": round(st.get("activeFps") or 0), "cpu": round(st.get("cpuUsage") or 0, 1),
                            "disk": st.get("availableDiskSpace"), "dropped": d[0] + d[2],
                            "drop_pct": round(pct, 2), "drop_rec": bool(_obs["rec"])}
            if time.time() - _obs.get("set_at", 0) > 10:      # le impostazioni cambiano di rado
                _obs["set"] = obs_settings()
                _obs["set_at"] = time.time()
            out["settings"] = _obs.get("set")
            if _obs["rec"]:
                rs = obs_request("GetRecordStatus", timeout=2)
                out["bytes"] = rs.get("outputBytes")
                out["dur"] = (rs.get("outputDuration") or 0) / 1000
        except Exception:
            pass
    return out


def toggle_desktop():
    """Mostra il desktop (riduce a icona tutto); toccato di nuovo, riporta le finestre."""
    if config.WINDOWS:
        config.winsys.show_desktop()           # Win+D: un secondo tocco riporta le finestre
        return
    if config.WAYLAND:
        raise RuntimeError("Show desktop isn't available on Wayland")
    if not shutil.which("wmctrl"):
        raise RuntimeError("wmctrl missing: sudo apt install wmctrl")
    info = config.run(["wmctrl", "-m"]) or ""
    showing = re.search(r"showing the desktop.*:\s*ON", info, re.I) is not None
    if config.run(["wmctrl", "-k", "off" if showing else "on"]) is None:
        raise RuntimeError("Cannot show the desktop")


MEDIA_ACTIONS = {
    "desktop":    toggle_desktop,
    "dc_mute":    lambda: discord.discord_action("mute"),
    "dc_deafen":  lambda: discord.discord_action("deafen"),
    "dc_leave":   lambda: discord.discord_action("leave"),
    "prev":       media.previous_track,
    "play_pause": lambda: media.ytm_command("playpause") or media.player("play-pause"),
    "music_play": lambda: media.music_play(),
    "music_pause": lambda: media.music_pause(),
    "next":       lambda: media.player("next"),
    # volume di YouTube Music (il cursore della pagina); senza script, il flusso di Firefox in PipeWire
    "vol_down":   lambda: media.ytm_command("volume", delta=-round(app_buttons.VOLUME_STEP * 100)) or media.set_music_volume(-app_buttons.VOLUME_STEP),
    "mute":       lambda: media.ytm_command("mute") or media.toggle_music_mute(),
    "vol_up":     lambda: media.ytm_command("volume", delta=round(app_buttons.VOLUME_STEP * 100)) or media.set_music_volume(app_buttons.VOLUME_STEP),
}
