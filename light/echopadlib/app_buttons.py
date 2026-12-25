"""EchoPad: app_buttons (diviso da echopad.py l'01/12/2026)."""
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

from . import config


# ---------------------------------------------------------------------------
# Pulsanti delle app: id -> (etichetta, icona, comando, finestra da riusare)
# Il comando e' una lista: ["programma", "argomento1", ...]
#
# "finestra da riusare": se c'e' gia' una finestra aperta che corrisponde,
# EchoPad la porta in primo piano invece di aprirne una nuova.
#   class -> nome della classe della finestra (vedi: wmctrl -l -x)
#   title -> testo che deve comparire nel titolo
#   avoid -> preferisci le finestre senza questo testo nel titolo
#            (se ci sono solo quelle, usa comunque una di quelle)
# None = apri sempre una nuova finestra.
#
# Il comando puo' anche essere una lista di alternative: si usa la prima
# il cui programma e' installato.
# ---------------------------------------------------------------------------
YTM = "YouTube Music"


# Catalogo delle app che il pannello sa aprire. Sul pannello ne vanno al massimo 6, scelte in Settings -> Apps
# (config "apps"); senza scelta, le prime installate nell'ordine di APP_DEFAULT_ORDER.
APP_CATALOG = {
    "discord":  ("Discord",   "💬", [["discord"], ["flatpak", "run", "com.discordapp.Discord"]],
                 {"class": "discord"}),
    "firefox":  ("Firefox",   "🦊", ["firefox"],
                 {"class": "firefox", "avoid": YTM}),
    "ytmusic":  ("YT Music",  "🎵", ["firefox", "--new-window", "https://music.youtube.com"],
                 {"class": "firefox", "title": YTM, "media_host": "music.youtube.com"}),
    "files":    ("Files",     "📁", [["nemo"], ["nautilus"], ["dolphin"], ["thunar"], ["caja"], ["pcmanfm"]], None),
    # ZapZap senza scatti: con queste opzioni
    "zapzap":   ("WhatsApp",  "📱", ["env", "QTWEBENGINE_DISABLE_GPU_THREAD=1",
                                     "QTWEBENGINE_CHROMIUM_FLAGS=--disable-gpu --num-raster-threads=1",
                                     "flatpak", "run", "com.rtosta.zapzap"],
                 {"class": "zapzap"}),
    # obs-avvio toglie il file lasciato da OBS chiuso allo spegnimento (niente avviso "non si e' chiuso bene")
    "obs":      ("OBS",       "🎥", [[os.path.expanduser("~/.local/bin/obs-avvio")], ["obs"],
                                     ["flatpak", "run", "com.obsproject.Studio"]],
                 {"class": "obs"}),
    "steam":    ("Steam",     "🎮", [["steam"], ["flatpak", "run", "com.valvesoftware.Steam"]], {"class": "steam"}),
    "spotify":  ("Spotify",   "🎧", [["spotify"], ["flatpak", "run", "com.spotify.Client"]], {"class": "spotify"}),
    "telegram": ("Telegram",  "✈️", [["telegram-desktop"], ["flatpak", "run", "org.telegram.desktop"]],
                 {"class": "telegram"}),
    "signal":   ("Signal",    "🔵", [["signal-desktop"], ["flatpak", "run", "org.signal.Signal"]],
                 {"class": "signal"}),
    "thunderbird": ("Mail",   "✉️", [["thunderbird"], ["flatpak", "run", "org.mozilla.Thunderbird"]],
                    {"class": "thunderbird"}),
    "chrome":   ("Chrome",    "🌐", [["google-chrome"], ["google-chrome-stable"]], {"class": "google-chrome"}),
    "code":     ("VS Code",   "🧩", [["code"], ["flatpak", "run", "com.visualstudio.code"]], {"class": "code"}),
    "terminal": ("Terminal",  "⌨️", [["x-terminal-emulator"], ["gnome-terminal"], ["konsole"]], None),
}


# Windows (01/12/2026): stessi id. "exe" = nomi dei processi delle finestre da riusare, "run" = modi di avviarla
# (il primo che c'e'): un percorso (con %VARIABILI%, e "cwd" se l'app vuole partire dalla sua cartella),
# un indirizzo (steam://, https://) aperto da Windows, o un comando nel PATH.
WIN_APPS = {
    "discord":  {"exe": {"discord"}, "run": [[r"%LOCALAPPDATA%\Discord\Update.exe", "--processStart", "Discord.exe"]]},
    "firefox":  {"exe": {"firefox"}, "avoid": YTM,
                 "run": [[r"%ProgramFiles%\Mozilla Firefox\firefox.exe"], [r"%ProgramFiles(x86)%\Mozilla Firefox\firefox.exe"]]},
    "ytmusic":  {"exe": {"firefox", "chrome", "msedge", "brave"}, "title": YTM, "run": ["https://music.youtube.com"]},
    "files":    {"exe": set(), "run": [["explorer.exe"]]},
    "zapzap":   {"exe": {"whatsapp", "whatsapp.root"}, "run": ["whatsapp:"]},
    "obs":      {"exe": {"obs64"}, "run": [{"cmd": [r"%ProgramFiles%\obs-studio\bin\64bit\obs64.exe"],
                                            "cwd": r"%ProgramFiles%\obs-studio\bin\64bit"}]},
    "steam":    {"exe": {"steamwebhelper", "steam"},
                 "run": [[r"%ProgramFiles(x86)%\Steam\steam.exe"], [r"%ProgramFiles%\Steam\steam.exe"]]},
    "spotify":  {"exe": {"spotify"}, "run": [[r"%APPDATA%\Spotify\Spotify.exe"], "spotify:"]},
    "telegram": {"exe": {"telegram"}, "run": [[r"%APPDATA%\Telegram Desktop\Telegram.exe"]]},
    "signal":   {"exe": {"signal"}, "run": [[r"%LOCALAPPDATA%\Programs\signal-desktop\Signal.exe"]]},
    "thunderbird": {"exe": {"thunderbird"}, "run": [[r"%ProgramFiles%\Mozilla Thunderbird\thunderbird.exe"]]},
    "chrome":   {"exe": {"chrome"}, "run": [[r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"],
                                            [r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"]]},
    "code":     {"exe": {"code"}, "run": [[r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe"],
                                          [r"%ProgramFiles%\Microsoft VS Code\Code.exe"]]},
    "terminal": {"exe": {"windowsterminal"}, "run": [["wt.exe"], ["powershell.exe"]]},
}


APP_DEFAULT_ORDER = ("discord", "firefox", "ytmusic", "files", "spotify", "steam", "obs", "telegram", "signal", "zapzap",
                     "thunderbird", "chrome", "code", "terminal")


APPS = {}             # le app sul pannello: le riempie set_apps() piu' sotto, dopo pick_command


VOLUME_STEP = 0.05   # 5% a ogni tocco


VOLUME_MAX = 1.0     # non supera mai il 100%


# Discord: (scorciatoia, serve il focus?)
#   True  = scorciatoia interna di Discord: EchoPad porta Discord in primo piano
#           per un istante, la preme e torna alla finestra di prima.
#   False = associazione globale (User Settings -> Keybinds): la preme e basta.
# Scorciatoia None = porta solo Discord in primo piano.
# "RALT" = Alt destro: EchoPad usa il nome che gli da' la tua tastiera (con la tastiera
# italiana di solito e' AltGr = ISO_Level3_Shift), cosi' Discord vede proprio quel tasto.
# Le combinazioni stanno in config.json ("discord_keys"): sono quelle impostate in Discord dall'utente.
DISCORD_KEYS = {k: (v, False) for k, v in (config.CFG.get("discord_keys") or {}).items()
                if k in ("mute", "deafen", "leave") and isinstance(v, str) and v.strip()}


# Avviso di temperatura critica (gradi C). L'avviso sparisce quando si scende
# di TEMP_HYSTERESIS gradi sotto la soglia.
CPU_TEMP_LIMIT = 85      # molte CPU AMD Ryzen 7000 rallentano verso gli 89 C


GPU_TEMP_LIMIT = 83


TEMP_HYSTERESIS = 5


TEMP_EVERY = 3           # secondi tra un controllo e l'altro


HWMON_DIR = "/sys/class/hwmon"


RESTART_AFTER = 3.0               # oltre questi secondi, ⏮ fa ripartire la canzone da capo
