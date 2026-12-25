#!/usr/bin/env python3
"""Echo - assistente vocale (italiano / inglese) per il robot Narwal.

Ascolta "Hey Echo" dal microfono del PC, capisce il comando con Whisper
(in locale), comanda il robot sulla rete di casa e risponde con la voce
dall'Echo Show, tramite EchoPad. Se EchoPad non risponde, parla dal PC.

Uso:  venv/bin/python echo_voice.py                     (ascolta il microfono)
      venv/bin/python echo_voice.py --testo "pulisci casa"   (prova senza microfono)
      venv/bin/python echo_voice.py --parla "Good evening"  (prova solo la voce)
Voce: ECHO_VOCE=en_GB-northern_english_male-medium  ECHO_EFFETTO=0  ECHO_VELOCITA=1.0
"""
import asyncio
import datetime
import io
import json
import os
import queue
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.request
import wave
from difflib import SequenceMatcher

import numpy as np

# Avviato come servizio, Echo a volte non riceve le variabili della sessione grafica: senza queste,
# finestre (wmctrl/xdotool) e lettori musicali (playerctl) risultano "spariti". Valori standard di Mint.
if os.name != "nt":
    os.environ.setdefault("DISPLAY", ":0")
    if "XAUTHORITY" not in os.environ and os.path.exists(os.path.expanduser("~/.Xauthority")):
        os.environ["XAUTHORITY"] = os.path.expanduser("~/.Xauthority")
    if "DBUS_SESSION_BUS_ADDRESS" not in os.environ and os.path.exists(f"/run/user/{os.getuid()}/bus"):
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path=/run/user/{os.getuid()}/bus"

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE, "NarwalIntegration"))

from echo_config import CFG, WINDOWS  # noqa: E402  (valori di chi lo usa: ~/.config/echo-voice/config.json)
if WINDOWS:
    import echo_win  # noqa: E402  (microfono, uscita audio e dati del sistema su Windows)
import echo_config  # noqa: E402  (modalita' offline di EchoPad: echo_config.offline())

# --- Robot Narwal (facoltativo: senza "robot_host" nel config non c'e') ---
ROBOT_HOST = CFG["robot_host"]
PRODUCT_KEY = CFG["robot_product_key"]          # es. Narwal Flow 2
DEVICE_ID = CFG["robot_device_id"]
ROBOT_IDLE_DISCONNECT = 120   # secondi: poi lascia libero il robot per l'app Narwal

# --- Voce e ascolto ---
ECHOPAD = "http://127.0.0.1:8765"
TOKEN_FILE = os.path.expanduser("~/.config/echopad/token")
VOICE = os.environ.get("ECHO_VOCE", "en_GB-northern_english_male-medium")   # voce di Piper
VOICE_SPEAKER = os.environ.get("ECHO_SPEAKER")                # solo voci con piu' parlanti
VOICE_SPEED = float(os.environ.get("ECHO_VELOCITA", "0.9"))  # < 1 = piu' svelto
VOICE_EFFECT = os.environ.get("ECHO_EFFETTO", "1") == "1"     # eco "digitale"
# forza dell'effetto in cuffia con effetto "Full" (Echo = 1); "Light" = la meta'. Prima era fisso a 0.15,
# troppo poco per sentire la differenza tra i livelli scelti nelle impostazioni di EchoPad.
EFFECT_HEADPHONES = float(os.environ.get("ECHO_EFFETTO_CUFFIE", "0.4"))
MIC_HINT = os.environ.get("ECHO_MIC", CFG["mic"])   # parte del nome del microfono ("" = quello predefinito)
# "hey echo" (modello addestrato il 24/11/2026) a 0.7: 96% delle frasi a volume normale, 80% piano,
# ~0,56 falsi allarmi/ora prima della verifica di Whisper (a 0.6: 0,75/ora). "hey jarvis" restava a 0.6.
WAKE_THRESHOLD = float(os.environ.get("ECHO_SOGLIA", "0.7" if os.path.exists(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "models", "hey_echo.onnx")) else "0.6"))
# Contro le attivazioni da sole: "Hey Echo" vero tiene il punteggio alto per qualche frammento di fila,
# un falso allarme (musica, video, TV) di solito e' un picco isolato.
WAKE_FRAMES = int(os.environ.get("ECHO_FRAMMENTI", "2"))       # frammenti di fila sopra la soglia
WAKE_SURE = 0.9                                                    # oppure uno solo, ma molto sicuro
# Seconda prova: openWakeWord a volte da' 0.9-1.0 anche col solo rumore di fondo (poi Whisper "sente"
# "Thank you." e Echo risponde a vuoto). Prima del ding Whisper rilegge l'ultimo secondo e mezzo:
# se non c'e' una parola simile a "Echo", e' un falso allarme. ECHO_VERIFICA=0 la spegne.
WAKE_VERIFY = os.environ.get("ECHO_VERIFICA", "1") == "1"
WAKE_BUFFER = 20                   # frammenti da 80 ms tenuti per la verifica (1,6 s)
WAKE_TAIL = 3                      # frammenti in piu' dopo il picco (la fine di "Echo")
WHISPER_MODEL = os.environ.get("ECHO_WHISPER", "small.en")          # sul processore: leggero e veloce
WHISPER_MODEL_GPU = os.environ.get("ECHO_WHISPER_GPU") or CFG.get("whisper_gpu") or "distil-large-v3"  # sulla scheda video
WHISPER_DEVICE = os.environ.get("ECHO_DEVICE", "auto")        # auto = scheda video se possibile
END_SILENCE = float(os.environ.get("ECHO_FINE_FRASE", "0.8"))  # secondi di silenzio = hai finito
RATE = 16000
CHUNK = 1280                   # 80 ms, quello che vuole openWakeWord
STATE_FILE = os.path.expanduser("~/.cache/echo-voice/state.json")

PROMPTS = {
    "it": "Pulisci casa. Solo aspirapolvere. Solo lavaggio. Pausa. Riprendi. "
          "Torna alla base. Dove sei? Batteria. Cosa stai facendo?",
    # parole che Whisper deve aspettarsi: lo aiuta a non confondere "mute" con "mood" ecc.
    "en": "Mute. Unmute. Mute Discord. Deafen. Volume up. Report. Play music. Next song. "
          "What's the weather like tomorrow? Set a timer. Robot, clean the house. Robot, stop. "
          "Clip that. Start recording. Launch Minecraft. Brightness 30. Do not disturb. " + CFG["whisper_hint"],
}


def log(*args):
    print(time.strftime("%H:%M:%S"), *args, flush=True)


# ---------------------------------------------------------------------------
# Frasi di Echo: stanno tutte in echo_lines.py (20 varianti per risposta).
# Assistente ironico, ma non da maggiordomo (dal 24/11/2026, prima "Jarvis"); del robot parla in terza persona.
# ---------------------------------------------------------------------------
from echo_lines import say as _say  # noqa: E402


def say_line(key, lang=None, **kw):
    return _say(key, **kw)


def pc_temps():
    """Temperature vere del PC (CPU Ryzen e GPU NVIDIA), None se non leggibili."""
    cpu = gpu = None
    base = "/sys/class/hwmon"
    try:
        for h in os.listdir(base):
            if open(os.path.join(base, h, "name")).read().strip() == "k10temp":
                cpu = round(int(open(os.path.join(base, h, "temp1_input")).read()) / 1000)
    except OSError:
        pass
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu",
                              "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=3).stdout.strip()
        gpu = int(out.splitlines()[0]) if out else None
    except (OSError, ValueError, subprocess.TimeoutExpired, IndexError):
        pass
    return cpu, gpu


def chat_line(intent, text=""):
    """Echo risponde per se', non per il robot."""
    hour = time.localtime().tm_hour
    if intent == "greet":
        if " night " in normalize(text):
            return _say("greet_night")
        part = ("morning" if 5 <= hour < 12 else "afternoon" if 12 <= hour < 18
                else "evening" if 18 <= hour < 23 else None)       # 23-5: frasi da "e' tardi"
        return _say("greet_late") if part is None else _say("greet", part=part)
    cpu, gpu = pc_temps()
    hottest = max([t for t in (cpu, gpu) if t is not None], default=None)
    if hottest is not None and hottest >= 75:
        return _say("chat_hot", part="GPU" if gpu == hottest else "CPU", t=hottest)
    if 0 <= hour < 5:
        return _say("chat_night")
    return _say("chat")


def battery_line(b, lang=None):
    return _say("battery_high" if b >= 80 else "battery_mid" if b >= 30 else "battery_low", b=b)


def refusal_line(intent, code, s, lang=None):
    """Il robot ha detto di no: spesso ha ragione lui."""
    if intent in ("pause", "resume") and not (s and s.is_cleaning_session):
        return _say("robot_not_cleaning")
    if intent == "dock" and s and s.is_docked:
        return _say("robot_docked")
    if intent in ("clean", "vacuum", "mop") and code == 4:
        return _say("robot_not_ready", b=s.battery_level)
    return _say("refused") + f" Code {code}."


def status_line(s, lang=None):
    b = s.battery_level
    if s.is_returning:
        return _say("status_returning")
    if s.is_paused:
        return _say("status_paused")
    if s.is_cleaning:
        return _say("status_cleaning", area=round(s.cleaning_area_m2 or s.cleaning_area / 10000), b=b)
    if s.is_docked:
        return _say("status_docked", b=b)
    return _say("status_standby", b=b)


# ---------------------------------------------------------------------------
# Capire il comando
# ---------------------------------------------------------------------------
def normalize(text):
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return " " + re.sub(r"[^a-z0-9 ]+", " ", text).strip() + " "


# Frasi dei comandi, con i punti di ogni parola: "parola*punti" (senza *punti
# vale 1). I punti di ogni frase vengono riportati a un totale di 10.
# Vince il comando con il punteggio piu' alto, se supera MIN_SCORE.
MIN_SCORE = 5.0
FUZZY_MIN = 0.8       # parola "quasi uguale" (es. pulisce/pulisci): punti in proporzione
COMMANDS = {
    "clean": ["clean*6 house*4", "clean*6 home*4", "start*3 cleaning*7", "clean*7 up*3",
              "clean*10", "full*4 clean*6", "deep*4 clean*6", "clean*6 everything*4"],
    "vacuum": ["vacuum*7 only*3", "just*3 vacuum*7", "vacuum*10", "hoover*10"],
    "mop": ["mop*7 only*3", "mop*6 floors*4", "just*3 mop*7", "mop*10", "wash*6 floors*4"],
    "pause": ["pause*10", "stop*10", "hold*6 on*4", "wait*10", "freeze*10"],
    "resume": ["resume*10", "continue*10", "carry*6 on*4", "keep*5 going*5", "unpause*10"],
    "dock": ["dock*10", "go*3 home*7", "come*3 home*7", "return*5 to*1 dock*4",
             "return*6 to*1 base*3", "back*4 to*1 base*5", "go*2 back*3 to*1 the*1 dock*3",
             "recall*10"],
    "locate": ["where*5 are*3 you*2", "where*5 is*1 robot*4", "find*6 robot*4", "locate*10"],
    "battery": ["battery*10", "charge*10", "power*6 level*4"],
    "status": ["what*4 is*1 robot*2 doing*3", "robot*4 status*6", "how*3 is*1 cleaning*6 going*1",
               "robot*4 report*6"],
    "chat": ["what*3 s*1 up*6", "how*4 are*2 you*4", "how*3 is*1 it*1 going*5",
             "how*3 s*1 it*1 going*5", "what*3 are*2 you*1 doing*4", "you*3 ok*7",
             "how*5 you*2 doing*3", "you*3 alright*7"],
    "greet": ["hello*10", "hi*10", "good*3 morning*7", "good*3 afternoon*7",
              "good*3 evening*7", "good*3 night*7"],
    "thanks": ["thanks*10", "thank*6 you*4", "cheers*10", "good*4 job*6", "well*4 done*6"],
    # comandi su Echo stesso: rifare, cambiare interpretazione, ripetere la risposta
    "retry": ["check*5 again*5", "again*10", "one*3 more*3 time*4", "do*3 it*2 again*5", "refresh*10",
              "check*5 once*2 more*3"],
    "wrong": ["wrong*10", "try*4 again*6", "retry*10", "that*2 s*1 wrong*7", "not*4 what*3 i*1 said*2",
              "incorrect*10", "no*10", "nope*10", "not*4 that*6", "you*2 misheard*8", "that*2 s*1 not*3 right*4"],
    "private_on": ["private*7 mode*3", "private*10", "headphones*5 mode*5", "speak*3 headphones*7",
                   "use*3 headphones*7", "go*3 private*7"],
    "private_off": ["public*7 mode*3", "private*5 mode*2 off*3", "disable*4 private*4 mode*2",
                    "exit*4 private*4 mode*2", "stop*4 private*4 mode*2", "leave*4 private*4 mode*2",
                    "disable*4 private*6", "exit*4 private*6", "turn*2 off*3 private*5", "speak*6 echo*4",
                    "use*3 echo*7", "speakers*10"],
    # night mode: voce piu' bassa e luci del PC spente
    "night_on": ["night*7 mode*3", "night*5 mode*2 on*3", "enable*3 night*7", "activate*3 night*7",
                 "go*3 night*7", "turn*2 on*3 night*5"],
    "night_off": ["exit*4 night*4 mode*2", "disable*4 night*4 mode*2", "leave*4 night*4 mode*2", "stop*4 night*4 mode*2", "end*4 night*4 mode*2", "deactivate*4 night*4 mode*2", "turn*2 off*3 night*3 mode*2", "night*5 mode*2 off*3", "day*7 mode*3", "disable*4 night*6", "exit*4 night*6",
                  "stop*4 night*6", "leave*4 night*6", "turn*2 off*3 night*5", "end*4 night*6",
                  "lights*5 back*5", "lights*5 on*5"],
    # quiet mode: non parla, risponde solo sullo schermo
    "quiet_on": ["quiet*7 mode*3", "quiet*5 mode*2 on*3", "silent*7 mode*3", "silent*10", "text*5 only*5",
                 "enable*3 quiet*7", "activate*3 quiet*7", "go*3 quiet*7", "turn*2 on*3 quiet*5"],
    "quiet_off": ["exit*4 quiet*4 mode*2", "disable*4 quiet*4 mode*2", "leave*4 quiet*4 mode*2", "stop*4 quiet*4 mode*2", "end*4 quiet*4 mode*2", "deactivate*4 quiet*4 mode*2", "turn*2 off*3 quiet*3 mode*2", "quiet*5 mode*2 off*3", "silent*5 mode*2 off*3", "disable*4 quiet*6", "exit*4 quiet*6",
                  "stop*4 quiet*4 mode*2", "leave*4 quiet*6", "turn*2 off*3 quiet*5", "end*4 quiet*6",
                  "talk*5 again*5", "speak*5 again*5", "voice*5 back*5", "you*2 can*2 talk*6",
                  "voice*5 mode*5"],
    # tutto normale: niente private, night, quiet
    "normal_mode": ["normal*6 mode*4", "all*3 modes*4 off*3", "reset*5 modes*5", "standard*6 mode*4"],
    "repeat_last": ["repeat*10", "say*4 that*2 again*4", "sorry*4 what*6", "say*4 again*6", "what*3 did*3 you*1 say*3",
                    "come*4 again*6", "pardon*10", "didn*4 t*1 hear*5"],
}


def _parse_phrase(phrase):
    words = []
    for part in phrase.split():
        word, _, pts = part.partition("*")
        words.append((normalize(word).strip(), float(pts or 1)))
    total = sum(p for _, p in words)
    return [(w, p * 10 / total) for w, p in words]


import echo_italian  # noqa: E402  (comandi detti in italiano, 18/12/2026)
import echo_closed  # noqa: E402  (seconda possibilita' a elenco chiuso, 18/12/2026)
import echo_skills  # noqa: E402  (le abilita' generali: PC, app, meteo, timer, report...)
import echo_sense  # noqa: E402  (il senso della frase, 19/12/2026)

for _name, (_phrases, _fn) in echo_skills.SKILLS.items():
    COMMANDS.setdefault(_name, _phrases)
PHRASES = {name: [_parse_phrase(p) for p in plist] for name, plist in COMMANDS.items()}


def _word_credit(word, tokens):
    if word in tokens:
        return 1.0
    if len(word) < 4:
        return 0.0
    best = max((SequenceMatcher(None, word, t).ratio() for t in tokens), default=0.0)
    return best if best >= FUZZY_MIN else 0.0


def score_intents(text):
    """Per ogni comando: (punti, parole trovate) della sua frase migliore."""
    tokens = normalize(text).split()
    scores = {}
    for name, phrases in PHRASES.items():
        best = (0.0, 0)
        for phrase in phrases:
            credits = [(p, _word_credit(w, tokens)) for w, p in phrase]
            cand = (round(sum(p * c for p, c in credits), 2), sum(1 for p, c in credits if c > 0))
            best = max(best, cand)
        scores[name] = best
    return scores


# I comandi del robot valgono solo se la frase contiene "robot" (es. "robot stop", "robot go home"):
# cosi' "stop", "pause", "wait" da soli non lo toccano.
ROBOT_INTENTS = ("clean", "vacuum", "mop", "pause", "resume", "dock", "locate", "battery", "status")


MODE_INTENTS = ("private_on", "private_off", "night_on", "night_off", "quiet_on", "quiet_off", "normal_mode",
                # mai come "seconda ipotesi" dopo un "wrong": agiscono subito sul PC
                "power_sleep", "power_off", "power_restart", "power_timer", "type_text", "press_key",
                "steam_game")


# modalita' gestite da Assistant.mode_do (a voce le prime 7; dnd a voce passa dalle abilita')
MODE_SWITCHES = ("private_on", "private_off", "night_on", "night_off", "quiet_on", "quiet_off", "normal_mode")
MODE_BUTTONS = MODE_SWITCHES + ("dnd_on", "dnd_off", "voice_test")
VOICE_TEST_LINES = ("Voice check. Is this more to your liking?",
                    "Testing, testing. Still the most charming voice in the house.",
                    "Good. I sound exactly as sophisticated as I feel.",
                    "One, two, three. All systems vocal.")


def says_robot(text):
    return bool(re.search(r"\b(robots?|narwal)\b", normalize(text)))


# "Pause" / "resume" / "continue" detti da soli sono per la musica (COMMANDS.md); prima davano "di' robot", e
# "continue" finiva sulla geografia ("continent") (19/12/2026)
BARE_MUSIC = {"pause": "music_pause", "unpause": "music_play", "resume": "music_play", "continue": "music_play",
              "pause it": "music_pause", "play it": "music_play", "resume it": "music_play", "next": "music_next",
              "previous": "music_prev", "play": "music_play", "what": "repeat_last", "sorry what": "repeat_last", "huh": "repeat_last"}


def _bare_music(text):
    t = re.sub(r"^(please|hey echo|echo)\s+|\s+(please|echo|now)$", "", normalize(text).strip())
    return BARE_MUSIC.get(t)


# comandi che non passano mai dal senso della frase (echo_sense): agiscono subito o non si disfano
KEYWORD_ONLY = set(MODE_INTENTS[7:]) | set(ROBOT_INTENTS) | {"empty_trash", "robot_hint", "geo_answer", "retry",
                                                            "wrong", "open_app", "launch_unknown"}
# "play X" con X che non e' musica: Valorant, Fortnite... non deve far ripartire la musica (19/12/2026)
_MUSIC_WORDS = set("music song songs track tracks tune tunes playlist playlists album radio beat beats something "
                   "anything it this that again me some more a an the next previous last my our favourite favorite "
                   "random list one on please".split())


def parse_intent(text):
    """Il comando della frase: prima le regole sicure (detect), poi parole chiave e senso insieme (19/12/2026)."""
    return understand_text(text)[0]


# parole che Whisper sbaglia spesso con un accento italiano (dal registro di Echo, 19/12/2026)
MISHEARD = [(r"\b(a|oh|o) ?b ?s\b", "OBS"), (r"\bo b s\b", "OBS"), (r"\bwhether\b", "weather"),
            (r"\bmusik\b", "music"), (r"\bsung\b", "song"), (r"\boprah\b", "open"),
            (r"^(set an? )?allow (for|at)\b", r"\1alarm \2")]   # "Allow for 5.30 p.m." = alarm


def fix_misheard(text):
    for pat, rep in MISHEARD:
        text = re.sub(pat, rep, text, flags=re.I)
    return text


def understand_text(text):
    """(comando, fonte, sicurezza 0-10); fonte = "rule", "keywords", "sense" o "none"."""
    text = fix_misheard(text)
    sure = echo_skills.detect(text) or _bare_music(text)
    if sure:
        return sure, "rule", 10.0
    kw = _parse_keywords(text)
    if kw == "geo_answer" and not echo_skills.quiz_active():
        kw = "unknown"                      # "I don't know", "pass" fuori dal quiz: non sono comandi
    kw_score = 0.0 if kw in ("unknown", "robot_hint") else score_intents(text).get(kw, (0.0, 0))[0]
    if says_robot(text):
        return kw, "keywords", kw_score
    intent, source, conf = echo_sense.decide(text, kw, kw_score, KEYWORD_ONLY)
    if intent == "math" and not re.search(r"\d", echo_skills.words_to_digits(text.lower())):
        intent, source, conf = "unknown", "none", 0.0     # un calcolo senza numeri non e' un calcolo (19/12/2026)
    target = echo_skills.echo_pc.launch_target(text)
    if target:
        verb = echo_skills.echo_pc._LAUNCH_RE.match(echo_skills.echo_pc._clean(text)).group(1)
        if verb == "play" and intent in ("music_play", "play_something", "gaming", "unknown") \
                and not set(target.split()) <= _MUSIC_WORDS:
            return "launch_unknown", "rule", 10.0        # "play Valorant": ne' un gioco ne' un'app trovati
        if verb != "play" and intent == "unknown":
            return "launch_unknown", "rule", 10.0        # "launch X" / "open X" che non c'e'
    return intent, source, conf


def _parse_keywords(text):
    """Vince il punteggio piu' alto; a parita', la frase con piu' parole trovate."""
    scores = score_intents(text)
    if says_robot(text):                      # "robot ...": prima i comandi del robot
        if re.search(r"\b(battery|charge)\b", text.lower()):
            return "battery"
        robot_best = max(ROBOT_INTENTS, key=lambda k: scores[k])
        if scores[robot_best][0] > MIN_SCORE:
            return robot_best
    else:
        others = {k: v for k, v in scores.items() if k not in ROBOT_INTENTS}
        best = max(others, key=lambda k: others[k])
        if others[best][0] > MIN_SCORE:
            return best
        robot_best = max(ROBOT_INTENTS, key=lambda k: scores[k])
        # sembrava un comando del robot ma senza "robot": ricordaglielo
        return "robot_hint" if scores[robot_best][0] >= 8 else "unknown"
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best][0] > MIN_SCORE else "unknown"


def top_scores(text, n=3):
    scores = score_intents(text)
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:n]
    return ", ".join(f"{k} {v[0]:.1f}" for k, v in ranked)


# ---------------------------------------------------------------------------
# Robot (connessione diretta, nessun cloud)
# ---------------------------------------------------------------------------
class Robot:
    """Collega il robot solo quando serve; resta collegato durante le pulizie
    e lo lascia libero (per l'app Narwal) dopo un paio di minuti di calma."""

    def __init__(self, on_finished):
        from narwal_client import NarwalClient  # noqa: F401  (controlla che ci sia)
        self.on_finished = on_finished
        self.client = None
        self.listener = None
        self.last_use = 0.0
        self.was_cleaning = False
        self.lock = None          # creato dentro il loop: comandi e chiusura non si accavallano
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        asyncio.run_coroutine_threadsafe(self._janitor(), self.loop)

    def call(self, name, *args, **kwargs):
        fut = asyncio.run_coroutine_threadsafe(self._call(name, *args, **kwargs), self.loop)
        return fut.result(timeout=60)

    async def _ensure(self):
        if self.client and self.client.connected:
            return
        from narwal_client import NarwalClient
        await self._close()
        self.client = NarwalClient(host=ROBOT_HOST, device_id=DEVICE_ID,
                                   topic_prefix="/" + PRODUCT_KEY)
        await self.client.connect()
        self.listener = asyncio.create_task(self.client.start_listening())
        await self.client.wake(timeout=20.0)
        log("robot connected")

    async def _close(self):
        if self.client:
            try:
                await self.client.disconnect()
            except Exception:
                pass
        if self.listener:
            self.listener.cancel()
        self.client = self.listener = None

    async def _call(self, name, *args, **kwargs):
        async with self._lock():
            self.last_use = time.time()
            await self._ensure()
            if name == "start_mode":
                result = await self._start_mode(*args)
            else:
                result = await getattr(self.client, name)(*args, **kwargs)
            self.last_use = time.time()
            return result

    async def _start_mode(self, mode):
        """Come l'integrazione di Home Assistant: sul firmware nuovo la pulizia
        parte con clean/start_clean (che porta la modalita'); clean/plan/start
        risponde ok ma la ignora. Se start_clean non va, si prova il vecchio."""
        from narwal_client import CommandResult
        c = self.client
        await c.get_status()
        resp = await c.start_clean_whole(clean_mode=mode)
        log("start_clean:", resp.result_code)
        if resp.result_code == CommandResult.NOT_APPLICABLE:
            if not c.state.map_data:
                try:
                    await c.get_map()
                except Exception as e:
                    log("map not downloaded:", e)
            resp = await c.start(clean_mode=mode)
            log("plan/start:", resp.result_code)
        return resp

    def _lock(self):
        if self.lock is None:
            self.lock = asyncio.Lock()
        return self.lock

    @property
    def state(self):
        return self.client.state if self.client else None

    async def _janitor(self):
        while True:
            await asyncio.sleep(10)
            c = self.client
            if not c:
                continue
            s = c.state
            cleaning = s.is_cleaning_session
            if self.was_cleaning and not cleaning and s.is_docked:
                self.was_cleaning = False
                threading.Thread(target=self.on_finished, daemon=True).start()
            if cleaning:
                self.was_cleaning = True
                self.last_use = time.time()
            write_state(robot=robot_summary(s))
            if not cleaning and time.time() - self.last_use > ROBOT_IDLE_DISCONNECT:
                async with self._lock():
                    if time.time() - self.last_use > ROBOT_IDLE_DISCONNECT:
                        await self._close()
                        log("robot released")


def robot_action(intent):
    """Comando del robot (nome del metodo del client, argomenti) per ogni intent."""
    from narwal_client import CleanMode
    return {
        "clean": ("start_mode", (CleanMode.SWEEP_MOP,), {}),
        "vacuum": ("start_mode", (CleanMode.SWEEP,), {}),
        "mop": ("start_mode", (CleanMode.MOP,), {}),
        "pause": ("pause", (), {}),
        "resume": ("resume", (), {}),
        "dock": ("return_to_base", (), {}),
        "locate": ("locate", (), {}),
        "battery": ("get_status", (), {}),
        "status": ("get_status", (), {}),
    }[intent]


# Comandi dalla scheda Narwal dell'Echo. Il robot accetta UN solo client alla volta, quindi EchoPad
# non si collega da solo: scrive il comando in ROBOT_CMD_FILE, Echo lo esegue con lo stesso
# collegamento dei comandi a voce (senza parlare) e mette la sua frase in ROBOT_RESULT_FILE.
ROBOT_CMD_FILE = os.path.expanduser("~/.cache/echo-voice/robot_cmd.json")
ROBOT_RESULT_FILE = os.path.expanduser("~/.cache/echo-voice/robot_result.json")


# Bottoni delle modalita' nella schermata Echo dell'Echo: stesso meccanismo, file a parte.
MODE_CMD_FILE = os.path.expanduser("~/.cache/echo-voice/mode_cmd.json")
MODE_RESULT_FILE = os.path.expanduser("~/.cache/echo-voice/mode_result.json")

# Scheda "Timers" dell'Echo (20/11/2026): timer, sveglie e promemoria, con i loro dati in "args".
CLOCK_CMD_FILE = os.path.expanduser("~/.cache/echo-voice/clock_cmd.json")
CLOCK_RESULT_FILE = os.path.expanduser("~/.cache/echo-voice/clock_result.json")
CLOCK_INTENTS = ("timer_add", "timer_cancel", "timer_cancel_all", "alarm_add", "alarm_cancel", "reminder_cancel",
                 "shutdown_in", "shutdown_cancel", "event_add", "reminder_add", "event_cancel")


_cmd_result_lock = threading.Lock()


def _cmd_result(path, cid, ok, text):
    """Scrive l'ultimo risultato, piu' gli ultimi 10 in "recent": con due comandi di fila EchoPad trova
    anche il risultato del primo, che altrimenti verrebbe sovrascritto prima che lo legga."""
    res = {"id": cid, "ok": ok, "text": text, "t": time.time()}
    with _cmd_result_lock:
        try:
            with open(path) as f:
                recent = json.load(f).get("recent", [])
        except (OSError, ValueError, AttributeError):
            recent = []
        recent = (recent + [res])[-10:]
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(dict(res, recent=recent), f)
        os.replace(tmp, path)


def _watch_cmd_file(cmd_file, result_file, allowed, run_cmd, what, with_args=False):
    """Legge ogni 0,4 s un comando {"id", "intent", "t"} scritto da EchoPad, lo cancella, lo esegue
    in un thread con run_cmd(intent) -> (riuscito, frase) e scrive il risultato.
    Con with_args=True passa anche il campo "args" del comando: run_cmd(intent, args)."""
    while True:
        time.sleep(0.4)
        try:
            with open(cmd_file) as f:
                cmd = json.load(f)
        except OSError:
            continue
        except ValueError:
            cmd = {}
        try:
            os.remove(cmd_file)
        except OSError:
            pass
        intent, cid = cmd.get("intent"), cmd.get("id")
        if intent not in allowed or time.time() - float(cmd.get("t", 0)) > 30:
            _cmd_result(result_file, cid, False, "Unknown or expired command.")
            continue

        def run(intent=intent, cid=cid):
            try:
                ok, line = run_cmd(intent, cmd.get("args") or {}) if with_args else run_cmd(intent)
            except Exception as e:
                log(f"{what} from EchoPad: error", repr(e))
                ok, line = False, _say("error")
            log(f"{what} from EchoPad: {intent} -> {line}")
            _cmd_result(result_file, cid, ok, line)
        threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------------------
# EchoPad Control (30/11/2026): comandi scritti e misuratore di "Hey Echo"
# ---------------------------------------------------------------------------
TEXT_CMD_FILE = os.path.expanduser("~/.cache/echo-voice/text_cmd.json")
TEXT_RESULT_FILE = os.path.expanduser("~/.cache/echo-voice/text_result.json")
_RUNTIME = os.environ.get("XDG_RUNTIME_DIR") or (tempfile.gettempdir() if WINDOWS else "/tmp")
METER_FLAG = os.path.join(_RUNTIME, "echo-voice-meter.on")     # c'e' (e' recente) = qualcuno guarda il misuratore
METER_FILE = os.path.join(_RUNTIME, "echo-voice-meter.json")   # in RAM: niente scritture continue sul disco
_meter = {"checked": 0.0, "on": False, "written": 0.0, "peak": 0.0}


def watch_text_commands(assistant):
    """Un comando scritto in EchoPad Control: Echo lo esegue e risponde come se l'avesse sentito."""
    while True:
        time.sleep(0.3)
        try:
            with open(TEXT_CMD_FILE) as f:
                cmd = json.load(f)
        except OSError:
            continue
        except ValueError:
            cmd = {}
        try:
            os.remove(TEXT_CMD_FILE)
        except OSError:
            pass
        text, cid = str(cmd.get("text") or "").strip()[:300], cmd.get("id")
        if not text or time.time() - float(cmd.get("t", 0)) > 30:
            continue

        def run(text=text, cid=cid):
            log(f"Typed: {text!r}")
            # scritto in italiano: come a voce, le parole dei comandi tradotte in inglese, solo se e' quasi certo
            # (prima i comandi scritti in italiano non venivano capiti, anche su Windows) (19/12/2026)
            conf = intent_confidence(text)
            if conf < IT_SURE:
                en = echo_italian.translate(text, known_words())
                if en and intent_confidence(en) >= max(IT_SURE, conf + 0.01):
                    log(f"Typed in Italian: {en!r}")
                    text = en
            LAST_REPLY[0] = None
            try:
                assistant.handle(text, "en")
                ok = True
            except Exception as e:
                log("typed command error", repr(e))
                ok = False
            _cmd_result(TEXT_RESULT_FILE, cid, ok, LAST_REPLY[0] or "")
            publish_extras()
        threading.Thread(target=run, daemon=True).start()


def meter_tick(level, noise, score):
    """Volume del microfono e punteggio della parola d'attivazione, ~10 volte al secondo, solo se il
    misuratore di EchoPad Control e' aperto (file METER_FLAG toccato negli ultimi 6 s)."""
    now = time.time()
    if now - _meter["checked"] > 1:
        _meter["checked"] = now
        try:
            _meter["on"] = now - os.path.getmtime(METER_FLAG) < 6
        except OSError:
            _meter["on"] = False
    if not _meter["on"]:
        return
    _meter["peak"] = max(score, _meter["peak"])
    if now - _meter["written"] < 0.1:
        return
    _meter["written"] = now
    try:
        tmp = METER_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"t": now, "level": round(float(level), 1), "noise": round(float(noise), 1),
                       "score": round(float(_meter["peak"]), 3), "threshold": WAKE_THRESHOLD, "soft": WAKE_SOFT}, f)
        os.replace(tmp, METER_FILE)
    except OSError:
        pass
    _meter["peak"] = 0.0


def watch_robot_commands(assistant):
    _watch_cmd_file(ROBOT_CMD_FILE, ROBOT_RESULT_FILE, ROBOT_INTENTS,
                    lambda intent: assistant.robot_do(intent, assistant.lang), "robot")


def watch_mode_commands(assistant):
    """I bottoni non fanno parlare Echo: la frase compare solo sull'Echo."""
    _watch_cmd_file(MODE_CMD_FILE, MODE_RESULT_FILE, MODE_BUTTONS,
                    lambda intent: (True, assistant.mode_do(intent)[0]), "modalita'")


def clock_do(intent, args):
    """Timer, sveglie e promemoria dalla scheda Timers dell'Echo -> (riuscito, frase). Echo non parla:
    la frase compare sull'Echo. Il timer, quando scade, squilla e parla come quelli chiesti a voce."""
    sk = echo_skills
    if intent == "timer_add":
        sec = int(args.get("sec", 0))
        if not 1 <= sec <= 24 * 3600:
            return False, "A timer goes from 1 second to 24 hours."
        sk._add_timer(sec, "timer", _say("timer_done", d=sk.say_duration(sec)), speak)
        line = _say("timer_set", d=sk.say_duration(sec))
    elif intent == "timer_cancel":
        start = float(args.get("start", 0))
        with sk.TIMERS_LOCK:
            found = [t for t in sk.TIMERS if abs(t.get("start", 0) - start) < 0.01]
            for t in found:
                sk.TIMERS.remove(t)
        sk.save_timers()
        if not found:
            return False, _say("no_timer_to_cancel")
        line = _say("timer_cancel")
    elif intent == "timer_cancel_all":
        with sk.TIMERS_LOCK:
            n = len(sk.TIMERS)
            sk.TIMERS.clear()
        sk.save_timers()
        line = _say("timer_cancel") if n else _say("no_timer_to_cancel")
    elif intent == "alarm_add":
        when = datetime.datetime.fromisoformat(str(args.get("at", "")))
        repeat = sk.clean_repeat(args.get("repeat"))       # giorni in cui si ripete (0 = lunedi'), vuoto = una volta
        if repeat:
            when = sk.next_repeat(when, repeat, datetime.datetime.now())
        elif when < datetime.datetime.now():
            return False, "That time has already passed."
        priority = bool(args.get("priority"))
        sk.cal_add("alarm", "alarm", when, all_day=False, priority=priority, repeat=repeat)
        line = _say("alarm_set_priority" if priority else "alarm_set", t=f"{when:%H:%M}",
                    day=sk.repeat_words(repeat) if repeat else sk.day_words(when.date()))
    elif intent in ("event_add", "reminder_add"):     # scheda Agenda dell'Echo
        kind = intent.split("_")[0]
        title = " ".join(str(args.get("title", "")).split())[:80]
        all_day = bool(args.get("all_day")) and kind == "event"
        when = datetime.datetime.fromisoformat(str(args.get("at", "")))
        if not title:
            return False, "What should I call it?"
        if (when.date() if all_day else when) < (datetime.date.today() if all_day else datetime.datetime.now()):
            return False, "That time has already passed."
        sk.cal_add(kind, title, when, all_day=all_day)
        line = (f"Added {title}, {sk.day_words(when.date())}" + ("" if all_day else f" at {when:%H:%M}") + "."
                if kind == "event" else f"I'll remind you to {title} at {when:%H:%M} {sk.day_words(when.date())}.")
    elif intent == "event_cancel":
        item = next((e for e in sk.cal_items("event") if e["id"] == int(args.get("id", 0))), None)
        if not item:
            return False, "I can't find that one."
        sk.cal_remove(item["id"])
        line = f"Removed {item['title']}."
    elif intent == "shutdown_in":                    # scheda PC e routine dell'Echo
        import echo_pc
        sec = int(args.get("sec", 0))
        if not 60 <= sec <= 12 * 3600:
            return False, "Pick between 1 minute and 12 hours."
        echo_pc.schedule_shutdown(sec, speak)
        line = _say("power_timer_set", d=sk.say_duration(sec))
    elif intent == "shutdown_cancel":
        import echo_pc
        line = _say("power_timer_cancel") if echo_pc._cancel_shutdown() else _say("power_nothing_cancel")
    else:                                            # alarm_cancel, reminder_cancel
        kind = intent.split("_")[0]
        item = next((e for e in sk.cal_items(kind) if e["id"] == int(args.get("id", 0))), None)
        if not item:
            return False, _say("no_alarm") if kind == "alarm" else _say("no_reminder_to_cancel")
        sk.cal_remove(item["id"])
        line = _say("alarm_cancel") if kind == "alarm" else _say("reminder_cancel", what=item["title"])
    publish_extras()                                 # la scheda si aggiorna subito
    return True, line


def watch_clock_commands():
    _watch_cmd_file(CLOCK_CMD_FILE, CLOCK_RESULT_FILE, CLOCK_INTENTS, clock_do, "timer", with_args=True)


def robot_summary(s):
    if s is None:
        return None
    return {
        "status": s.working_status.name, "battery": s.battery_level,
        "cleaning": s.is_cleaning, "paused": s.is_paused, "returning": s.is_returning,
        "docked": s.is_docked, "area_m2": round(s.cleaning_area_m2, 1),
        "progress": round(s.cleaning_progress_pct), "error": s.error_code,
        "updated": time.time(),
    }


STATE = {}
STATE_LOCK = threading.Lock()


def write_state(**kw):
    with STATE_LOCK:
        STATE.update(kw)
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(STATE, f)
        os.replace(tmp, STATE_FILE)


HISTORY_MAX = 8


def add_history(heard=None, reply=None):
    """Storico per la schermata di EchoPad: [{t, heard, reply, private}], il piu' recente in fondo.
    Le frasi dette in modalita' privata sono segnate: EchoPad le mostra in viola."""
    private = os.path.exists(os.path.expanduser("~/.cache/echo-voice/private"))
    quiet = os.path.exists(os.path.expanduser("~/.cache/echo-voice/quiet"))
    night = os.path.exists(os.path.expanduser("~/.cache/echo-voice/night"))
    dnd = bool(STATE.get("dnd"))
    with STATE_LOCK:
        hist = STATE.setdefault("history", [])
        if reply and hist and hist[-1]["reply"] is None:
            hist[-1]["reply"] = reply              # risposta alla frase appena sentita
            hist[-1]["quiet"] = quiet              # (la modalita' in cui e' stata data)
            hist[-1]["night"] = night
            hist[-1]["dnd"] = dnd
        else:
            hist.append({"t": time.time(), "heard": heard, "reply": reply, "private": private,
                         "quiet": quiet, "night": night, "dnd": dnd})
        del hist[:-HISTORY_MAX]
    write_state()


def heartbeat():
    """Dice a EchoPad che Echo e' acceso (e aggiorna timer e promemoria per lo schermo)."""
    while True:
        publish_extras()
        write_state(alive=time.time())
        time.sleep(10)


BOOT_FILE = os.path.expanduser("~/.cache/echo-voice/last_boot")
WELCOME_FILE = os.path.expanduser("~/echo-voice/benvenuto.on")


def welcome_on_boot():
    """Benvenuto solo alla prima partenza dopo l'accensione del PC (non ai riavvii di Echo):
    Linux crea un codice nuovo a ogni avvio, Echo lo confronta con l'ultimo visto."""
    try:
        boot = echo_win.boot_id() if WINDOWS else open("/proc/sys/kernel/random/boot_id").read().strip()
        last = open(BOOT_FILE).read().strip() if os.path.exists(BOOT_FILE) else ""
    except OSError:
        return
    if boot == last:
        return
    os.makedirs(os.path.dirname(BOOT_FILE), exist_ok=True)
    with open(BOOT_FILE, "w") as f:
        f.write(boot)
    # 10/12/2026: a PC appena acceso Echo parte in modalita' privata ("start_private" in
    # ~/.config/echo-voice/config.json); con "start_private": false la privata si spegne come prima
    if CFG.get("start_private", True):
        if not is_private():
            set_private(True)
            log("PC just started: private mode turned on")
    elif is_private():
        set_private(False)
        log("PC just started: private mode turned off")
    if not os.path.exists(WELCOME_FILE): # benvenuto spento (per riaccenderlo: touch ~/echo-voice/benvenuto.on)
        return
    if not is_private():                 # aspetta che EchoPad sia partito (al massimo 2 minuti)
        for _ in range(60):
            try:
                urllib.request.urlopen(ECHOPAD + "/", timeout=2).close()
                break
            except urllib.error.HTTPError:
                break                    # risponde (anche se con "accesso negato"): e' acceso
            except Exception:
                time.sleep(2)
        time.sleep(3)                    # il tempo per l'Echo di ricollegarsi
    speak(_say("welcome"))


def publish_extras():
    try:
        write_state(**echo_skills.screen_extras())
    except Exception as e:
        log("screen:", e)


def live(state, dur=0.0):
    """Stato in diretta sul reattore dell'Echo: idle, listening, thinking, speaking (con durata).
    Parte in un thread: se EchoPad non risponde, Echo non aspetta."""
    def send():
        try:
            token = open(TOKEN_FILE).read().strip()
            body = json.dumps({"state": state, "dur": round(dur, 2)}).encode()
            req = urllib.request.Request(ECHOPAD + "/api/live", data=body, method="POST",
                                         headers={"X-Token": token, "Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=2).close()
        except Exception:
            pass
    threading.Thread(target=send, daemon=True).start()


# ---------------------------------------------------------------------------
# Voce: Piper -> Echo Show (EchoPad) oppure casse del PC
# ---------------------------------------------------------------------------
_voice = None
_voice_name = None

# Voce scelta dalle impostazioni di EchoPad: ~/echo-voice/voce.json
#   {"voice": "en_GB-alan-medium", "speaker": null, "speed": 0.9, "effect": 1.0}
# speed = length_scale di Piper (< 1 = piu' svelto), effect = forza dell'effetto digitale (0 = spento).
# Si rilegge da solo quando cambia: niente riavvio. Senza file valgono le variabili ECHO_*.
VOICE_FILE = os.path.join(BASE, "voce.json")
_voice_cfg = {"mtime": -1}


def voice_cfg():
    try:
        mtime = os.path.getmtime(VOICE_FILE)
    except OSError:
        mtime = None
    if mtime != _voice_cfg["mtime"]:
        d = {}
        if mtime is not None:
            try:
                with open(VOICE_FILE) as f:
                    d = json.load(f)
            except (OSError, ValueError):
                d = {}
        voice = str(d.get("voice") or VOICE)
        if not os.path.exists(os.path.join(BASE, "voices", voice + ".onnx")):
            voice = VOICE
        speaker = d.get("speaker") if "speaker" in d else (VOICE_SPEAKER if voice == VOICE else None)
        try:
            speaker = int(speaker) if speaker not in (None, "") else None
            speed = min(1.6, max(0.5, float(d.get("speed", VOICE_SPEED))))
            effect = min(1.0, max(0.0, float(d.get("effect", 1.0 if VOICE_EFFECT else 0.0))))
        except (TypeError, ValueError):
            speaker, speed, effect = None, VOICE_SPEED, 1.0 if VOICE_EFFECT else 0.0
        _voice_cfg.update(mtime=mtime, voice=voice, speaker=speaker, speed=speed, effect=effect)
    return _voice_cfg


def _voice_path():
    return os.path.join(BASE, "voices", voice_cfg()["voice"] + ".onnx")


def synth(text, lang=None, light=False):
    """Voce di Piper + effetto digitale: pieno per l'Echo, leggero per le cuffie (light)."""
    global _voice, _voice_name
    from piper import PiperVoice, SynthesisConfig
    cfg = dict(voice_cfg())
    if _voice is None or _voice_name != cfg["voice"]:
        log(f"voice: {_voice_path()}  speaker: {cfg['speaker']}  speed: {cfg['speed']}  effect: {cfg['effect']}")
        _voice = PiperVoice.load(_voice_path())
        _voice_name = cfg["voice"]
    speaker = cfg["speaker"]
    if speaker is not None and speaker >= max(1, _voice.config.num_speakers):
        speaker = None
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        _voice.synthesize_wav(text, w, syn_config=SynthesisConfig(length_scale=cfg["speed"], speaker_id=speaker))
    if cfg["effect"] <= 0:
        return buf.getvalue()
    return digital_effect(buf.getvalue(), strength=cfg["effect"] * (EFFECT_HEADPHONES if light else 1.0))


def _wav_read(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes), "rb") as r:
        rate, ch = r.getframerate(), r.getnchannels()
        x = np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16).astype(np.float32)
    return x, rate, ch


def _wav_write(x, rate, ch=1):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setframerate(rate)
        w.setsampwidth(2)
        w.setnchannels(ch)
        w.writeframes(np.clip(x, -32767, 32767).astype(np.int16).tobytes())
    return out.getvalue()


def digital_effect(wav_bytes, strength=1.0):
    """Un tocco da assistente digitale: due eco cortissime (suono un po' metallico)
    e meno bassi, in proporzione a strength. Dissolvenze di 10 ms contro i 'click'.
    Solo matematica sui campioni, nessun filtro esterno."""
    x, rate, ch = _wav_read(wav_bytes)
    y = x.copy()
    for delay_ms, gain in ((11, 0.35), (23, 0.18)):
        d = int(rate * delay_ms / 1000)
        y[d:] += gain * strength * x[:-d]
    y = y - np.convolve(y, np.ones(64) / 64, mode="same") * 0.6 * strength   # meno bassi
    fade = min(len(y) // 2, int(rate * 0.01))
    if fade:
        ramp = np.linspace(0, 1, fade)
        y[:fade] *= ramp
        y[-fade:] *= ramp[::-1]
    y *= 0.9 * 32767 / max(1.0, float(np.max(np.abs(y))))
    return _wav_write(y, rate, ch)


def make_chime(rate=22050):
    """Il 'ding' di Echo: due note brevi e morbide (generate qui, niente file esterni)."""
    parts = []
    for freq, dur in ((880, 0.09), (1320, 0.14)):
        t = np.arange(int(rate * dur)) / rate
        env = np.minimum(1, t / 0.008) * np.exp(-t * 18)               # attacco rapido, coda morbida
        tone = np.sin(2 * np.pi * freq * t) + 0.25 * np.sin(4 * np.pi * freq * t)
        parts.append(tone * env)
    return _wav_write(np.concatenate(parts) * 0.5 * 32767 / 1.25, rate)


def make_ring(rate=22050):
    """Squillo di 3 secondi per timer e sveglie: tre coppie di rintocchi morbidi (tipo marimba),
    un po' piu' bassi della voce di Echo. Generato qui, niente file esterni."""
    total = np.zeros(int(rate * 3.0), dtype=np.float32)
    for k, start in enumerate((0.0, 0.22, 1.0, 1.22, 2.0, 2.22)):
        freq = 1318.5 if k % 2 == 0 else 1046.5          # mi e do acuti
        t = np.arange(int(rate * 0.75)) / rate
        env = np.minimum(1, t / 0.005) * np.exp(-t * 7)
        note = (np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(4 * np.pi * freq * t)
                + 0.08 * np.sin(6 * np.pi * freq * t)) * env
        i = int(rate * start)
        seg = note[:len(total) - i]
        total[i:i + len(seg)] += seg
    fade = int(rate * 0.3)
    total[-fade:] *= np.linspace(1, 0, fade)           # sfuma alla fine dei 3 secondi
    total *= 0.6 * 32767 / max(1e-6, float(np.max(np.abs(total))))
    return _wav_write(total, rate)


def make_alarm_loud(rate=22050, seconds=30, peak=0.97):
    """Sveglia prioritaria: bip-bip-bip-bip acuti e pieni (onda quasi quadra, piu' forte all'orecchio),
    ogni secondo per 30 s. I primi 4 secondi salgono di volume, poi tutto. Generato qui, niente file."""
    unit = np.zeros(int(rate * 1.0), dtype=np.float32)
    t = np.arange(int(rate * 0.09)) / rate
    env = np.minimum(1, t / 0.004) * np.minimum(1, (t[-1] - t) / 0.006)
    for k in range(4):
        f = 2093.0 if k % 2 == 0 else 2349.3                     # do e re acuti alternati
        w = 2 * np.pi * f * t
        tone = np.sin(w) + np.sin(3 * w) / 3 + np.sin(5 * w) / 5  # armoniche dispari sotto gli 11 kHz
        i = int(rate * k * 0.13)
        unit[i:i + len(t)] += tone * env
    total = np.tile(unit, seconds)
    total *= np.minimum(1, 0.35 + 0.65 * np.arange(len(total)) / (rate * 4))
    total *= peak * 32767 / max(1e-6, float(np.max(np.abs(total))))
    return _wav_write(total, rate)


# I due suoni delle sveglie stanno anche in ~/.cache/echo-voice: EchoPad li passa alla pagina dell'Echo,
# che cosi' puo' suonare la sveglia da sola anche col PC spento (vedi "Sveglie" in echopad.py)
ALARM_SOUND_FILES = {"normal": os.path.expanduser("~/.cache/echo-voice/alarm_normal.wav"),
                     "priority": os.path.expanduser("~/.cache/echo-voice/alarm_priority.wav")}
ALARM_STOP_FILE = os.path.expanduser("~/.cache/echo-voice/alarm_stop")     # scritto da EchoPad (tocco su STOP)
ALARM_ECHO_MAX = 15                                                    # volume multimediale massimo dell'Echo


def write_alarm_sounds():
    try:
        os.makedirs(os.path.dirname(ALARM_SOUND_FILES["normal"]), exist_ok=True)
        for kind, data in (("normal", make_ring()), ("priority", make_alarm_loud())):
            with open(ALARM_SOUND_FILES[kind] + ".tmp", "wb") as f:
                f.write(data)
            os.replace(ALARM_SOUND_FILES[kind] + ".tmp", ALARM_SOUND_FILES[kind])
    except Exception as e:
        log("alarm sounds:", e)


def _echo_music_volume():
    import echo_pc
    out = echo_pc._adb("dumpsys", "audio") or ""
    m = re.search(r"- STREAM_MUSIC:.*?streamVolume:(\d+)", out, re.S)
    return int(m.group(1)) if m else None


def _echo_set_volume(v):
    import echo_pc
    return echo_pc._adb("cmd", "media_session", "volume", "--stream", "3", "--set", str(int(v))) is not None


def timer_fire(entry):
    """Un timer finito: suona come una sveglia normale (cuffie in private, se no Echo; STOP dall'Echo)."""
    _ring_and_say(entry.get("end", time.time()), False, entry.get("msg") or "Time is up.", "timer")


def alarm_fire(e, line):
    """Una sveglia che scatta. Private mode con le cuffie collegate: squillo e frase nelle cuffie.
    Altrimenti (public, o private senza cuffie: una sveglia deve sentirsi) sull'Echo.
    Prioritaria: suono forte di 30 s; sull'Echo il volume va al massimo e poi torna com'era,
    e la night mode non la abbassa. Il tocco su STOP nell'Echo la ferma (file alarm_stop)."""
    prio = bool(e.get("priority"))
    try:
        due = datetime.datetime.fromisoformat(e["when"]).timestamp()
    except (KeyError, ValueError):
        due = time.time()
    _ring_and_say(due, prio, line, f"sveglia delle {e.get('when', '')[-5:]}")


def _ring_and_say(due, prio, line, what):
    # l'avviso sull'Echo compare all'ora esatta, Echo controlla ogni 15 s: se nel frattempo hai gia'
    # toccato STOP la sveglia non suona. Uno STOP piu' vecchio invece non conta.
    try:
        stopped = os.path.getmtime(ALARM_STOP_FILE) >= due - 5
        os.remove(ALARM_STOP_FILE)
    except OSError:
        stopped = False
    if stopped:
        log(f"{what}: already stopped from EchoPad")
        publish_extras()
        return
    headphones = bool(is_private() and (not HEADPHONES or _headphones_sink()))
    log(f"{what}{' (priority)' if prio else ''}: {'headphones' if headphones else 'device'}")
    restore = None
    if headphones:
        # nelle cuffie niente volume al massimo: suono pieno ma non da far male alle orecchie
        play_local(make_alarm_loud(peak=0.7) if prio else make_ring(), "audio/wav", tag="alarm")
    else:
        if prio:
            restore = _echo_music_volume()
            if restore is not None and restore < ALARM_ECHO_MAX:
                _echo_set_volume(ALARM_ECHO_MAX)
            else:
                restore = None
        data = make_alarm_loud() if prio else ring_wav()
        send_audio(data, "audio/wav", public=True, loud=prio)
    speak(line, public=not headphones)
    publish_extras()                                 # la sveglia sparisce dall'elenco dell'Echo
    if prio:
        threading.Thread(target=_alarm_wait, args=(restore, headphones), daemon=True).start()


def _alarm_wait(restore, headphones):
    """Fino a 45 s: se arriva STOP dall'Echo ferma le cuffie; alla fine rimette il volume dell'Echo."""
    end = time.monotonic() + 45
    while time.monotonic() < end:
        if os.path.exists(ALARM_STOP_FILE):
            try:
                os.remove(ALARM_STOP_FILE)
            except OSError:
                pass
            if headphones:
                stop_local_alarm()
            break
        time.sleep(0.3)
    if restore is not None:
        _echo_set_volume(restore)


RING_WAV = None


def ring_wav():
    global RING_WAV
    if RING_WAV is None:
        RING_WAV = make_ring()
    return RING_WAV


def ring():
    send_audio(ring_wav(), "audio/wav")


CHIME_WAV = None


PRIVATE_FILE = os.path.expanduser("~/.cache/echo-voice/private")
# parte del nome delle cuffie ("bluez" = qualsiasi uscita Bluetooth; su Windows "auto" = un'uscita che si chiama
# cuffie/headphones/headset, vedi echo_win.headphones_device)
HEADPHONES = os.environ.get("ECHO_CUFFIE", "auto" if WINDOWS else "bluez")


def is_private():
    return os.path.exists(PRIVATE_FILE)


def set_private(on):
    os.makedirs(os.path.dirname(PRIVATE_FILE), exist_ok=True)
    if on:
        open(PRIVATE_FILE, "w").close()
    elif os.path.exists(PRIVATE_FILE):
        os.remove(PRIVATE_FILE)
    write_state(private=on)


# Night mode e quiet mode: file "interruttore" come per la modalita' privata (restano dopo un riavvio)
NIGHT_FILE = os.path.expanduser("~/.cache/echo-voice/night")
QUIET_FILE = os.path.expanduser("~/.cache/echo-voice/quiet")
NIGHT_VOLUME = float(os.environ.get("ECHO_VOLUME_NOTTE", "0.35"))   # 0.35 = 35% del volume normale


def is_night():
    return os.path.exists(NIGHT_FILE)


def is_quiet():
    return os.path.exists(QUIET_FILE)


def _set_flag(path, on):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if on:
        open(path, "w").close()
    elif os.path.exists(path):
        os.remove(path)
    write_state(night=is_night(), quiet=is_quiet())


# Luci del PC con OpenRGB. Cosa fare di giorno e di notte sta in ~/echo-voice/luci.conf: una riga per
# comando, con le stesse opzioni di openrgb (es. "giorno: --mode static --color 00AAFF").
# Righe in piu' = comandi in fila (es. un colore per la scheda madre "-d 0" e uno per la tastiera "-d 1").
LIGHTS_CONF = os.path.expanduser("~/echo-voice/luci.conf")
LIGHTS_DEFAULT = """# Luci del PC per la night mode di Echo (comandi di OpenRGB, uno per riga).
# Dopo una modifica non serve riavviare Echo.
#
# giorno: cosa fare quando spegni la night mode
# notte:  cosa fare quando la accendi
#
# Esempi:
#   giorno: --mode static --color 00AAFF          tutto azzurro fisso
#   giorno: --mode "rainbow wave"                  effetto (nome come nel menu Mode dell'app)
#   giorno: -d 0 --mode static --color FF0000      solo la scheda madre (dispositivo 0)
#   giorno: -d 1 --mode static --color FFFFFF      solo la tastiera (dispositivo 1)
#   notte: --mode off                              tutto spento
# Senza righe attive la night mode non tocca le luci.
"""


def _lights_commands(when):
    import shlex
    if not os.path.exists(LIGHTS_CONF):
        with open(LIGHTS_CONF, "w") as f:
            f.write(LIGHTS_DEFAULT)
    cmds = []
    for line in open(LIGHTS_CONF):
        key, sep, rest = line.strip().partition(":")
        if sep and key.strip().lower() == when and rest.strip():
            try:
                cmds.append(shlex.split(rest))
            except ValueError:
                log("luci.conf: invalid line:", line.strip())
    return cmds


def _openrgb_cmd():
    import shutil
    if shutil.which("openrgb"):
        return ["openrgb"]
    if shutil.which("flatpak") and subprocess.run(["flatpak", "info", "org.openrgb.OpenRGB"],
                                                  capture_output=True).returncode == 0:
        return ["flatpak", "run", "--command=openrgb", "org.openrgb.OpenRGB"]
    return None


def _openrgb(*args):
    cmd = _openrgb_cmd()
    if not cmd:
        log("OpenRGB not installed: lights left alone")
        return None
    try:
        r = subprocess.run(cmd + list(args), capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            log("OpenRGB:", (r.stderr or r.stdout).strip()[-200:])
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired) as e:
        log("OpenRGB not answering:", e)
        return False


_lights_lock = threading.Lock()

# LED di prima (25/11/2026): OpenRGB non sa leggere i colori accesi dai dispositivi, ma il suo server si'
# (l'app OpenRGB si collega al server e i colori scelti li' passano da lui). Se il server gira
# (127.0.0.1:6742), accendendo la night mode Echo si fa dare modalita' e colori di ogni dispositivo
# (protocollo SDK, versione 3) e li salva in LIGHTS_BEFORE; spegnendola glieli rimanda, al posto delle
# righe "giorno:" di luci.conf. Senza server, o senza uno stato salvato, valgono le righe "giorno:".
# (OpenRGB 1.1: --save-profile da riga di comando col server acceso si blocca sui modi Static, e il
# salvataggio dei profili via SDK viene ignorato: per questo leggo e scrivo lo stato a mano.)
LIGHTS_BEFORE = os.path.expanduser("~/.cache/echo-voice/luci_prima.json")
ORGB_ADDR = ("127.0.0.1", 6742)
ORGB_PROTO = 3


class _OrgbConn:
    def __init__(self):
        import socket
        import struct
        self.st = struct
        self.s = socket.create_connection(ORGB_ADDR, timeout=3)
        self.send(40, struct.pack("<I", ORGB_PROTO))     # versione del protocollo
        self.recv()
        self.send(50, b"Echo\0")                          # nome del client

    def send(self, pid, data=b"", dev=0):
        self.s.sendall(b"ORGB" + self.st.pack("<III", dev, pid, len(data)) + data)

    def recv(self):
        def n(k):
            b = b""
            while len(b) < k:
                c = self.s.recv(k - len(b))
                if not c:
                    raise OSError("OpenRGB ha chiuso la connessione")
                b += c
            return b
        _, _dev, pid, size = self.st.unpack("<4sIII", n(16))
        return pid, n(size)

    def close(self):
        time.sleep(0.2)                                   # lascia al server il tempo di leggere
        self.s.close()


def _orgb_parse(data):
    """Dai dati di un dispositivo (protocollo v3): nome, modo attivo, byte del modo attivo, colori dei LED."""
    import struct
    o = [4]                                               # salta data_size

    def u16():
        v = struct.unpack_from("<H", data, o[0])[0]
        o[0] += 2
        return v

    def text():
        k = u16()
        v = data[o[0]:o[0] + k].rstrip(b"\0").decode("utf-8", "replace")
        o[0] += k
        return v

    o[0] += 4                                             # tipo
    name = text()
    for _ in range(5):                                    # produttore, descrizione, versione, seriale, posizione
        text()
    nmodes = u16()
    active = struct.unpack_from("<i", data, o[0])[0]
    o[0] += 4
    mode_bytes, mode_name = b"", ""
    for i in range(nmodes):
        start = o[0]
        mname = text()
        o[0] += 4 * 12                                    # 11 valori + color_mode
        nc = u16()                                        # colori del modo (prima letto, poi saltato:
        o[0] += 4 * nc                                    # "o[0] += f()" perderebbe lo spostamento di f)
        if i == active:
            mode_bytes, mode_name = data[start:o[0]], mname
    for _ in range(u16()):                                # zone
        text()
        o[0] += 4 * 4
        ml = u16()                                        # matrice
        o[0] += ml
    for _ in range(u16()):                                # LED
        text()
        o[0] += 4
    nc = u16()
    return name, active, mode_name, mode_bytes, list(struct.unpack_from(f"<{nc}I", data, o[0]))


def orgb_read_state():
    """Stato di tutti i dispositivi dal server OpenRGB, o None se il server non c'e'."""
    import struct
    try:
        c = _OrgbConn()
    except OSError:
        return None
    try:
        c.send(0)
        count = struct.unpack("<I", c.recv()[1])[0]
        out = []
        for i in range(count):
            c.send(1, struct.pack("<I", ORGB_PROTO), dev=i)
            name, active, mname, mbytes, colors = _orgb_parse(c.recv()[1])
            out.append({"dev": i, "name": name, "mode": active, "mode_name": mname,
                        "mode_hex": mbytes.hex(), "colors": colors})
        return out
    except (OSError, struct.error, IndexError) as e:
        log("OpenRGB: state not read:", repr(e))
        return None
    finally:
        c.close()


def orgb_write_state(state):
    """Rimanda al server modalita' e colori salvati. Vero se e' andata."""
    import struct
    try:
        c = _OrgbConn()
    except OSError:
        return False
    try:
        c.send(0)
        names = []
        for i in range(struct.unpack("<I", c.recv()[1])[0]):
            c.send(1, struct.pack("<I", ORGB_PROTO), dev=i)
            names.append(_orgb_parse(c.recv()[1])[0])
        for d in state:
            # i dispositivi si riconoscono dal nome: se l'ordine cambia, ognuno riceve comunque i suoi colori
            dev = names.index(d["name"]) if d["name"] in names else None
            if dev is None:
                continue
            body = struct.pack("<i", d["mode"]) + bytes.fromhex(d["mode_hex"])
            c.send(1101, struct.pack("<I", 4 + len(body)) + body, dev=dev)          # UPDATEMODE
            cols = d["colors"]
            body = struct.pack("<H", len(cols)) + struct.pack(f"<{len(cols)}I", *cols)
            c.send(1050, struct.pack("<I", 4 + len(body)) + body, dev=dev)          # UPDATELEDS
        return True
    except (OSError, struct.error, ValueError) as e:
        log("OpenRGB: state not restored:", repr(e))
        return False
    finally:
        c.close()


def _orgb_state_useful(state):
    """Uno stato vale la pena di salvarlo se almeno un dispositivo e' acceso: non tutto "Off"/nero
    (cosi' una seconda "night mode" non sovrascrive i colori di giorno con quelli della notte, e il server
    appena partito, che non sa niente e dice Direct nero, non viene preso per buono)."""
    for d in state or []:
        if d["mode_name"].lower() == "off":
            continue
        if d["mode_name"].lower() != "direct" or any(d["colors"]):
            return True
    return False


def _lights(when):
    night = when == "notte"
    pc = echo_skills.echo_pc
    # monitor ed Echo in parallelo: non fanno aspettare le luci
    threading.Thread(target=pc.night_brightness, args=(night,), daemon=True).start()
    threading.Thread(target=pc.echo_night_brightness, args=(night,), daemon=True).start()

    def run():
        with _lights_lock:                       # "night mode" e "night mode off" di fila: in ordine
            state = orgb_read_state()            # None = server di OpenRGB spento
            if night and _orgb_state_useful(state):
                try:
                    with open(LIGHTS_BEFORE, "w") as f:
                        json.dump(state, f)
                    log("previous lights saved:", ", ".join(f'{d["name"]} {d["mode_name"]}' for d in state))
                except OSError as e:
                    log("previous lights not saved:", e)
            if not night and state is not None and os.path.exists(LIGHTS_BEFORE):
                try:
                    before = json.load(open(LIGHTS_BEFORE))
                except (OSError, ValueError):
                    before = None
                if before and orgb_write_state(before):
                    log("previous lights restored")
                    cmds = None
                else:
                    cmds = _lights_commands(when)
            else:
                cmds = _lights_commands(when)
            if night and not cmds:
                cmds = [["--mode", "off"]]
            cmds = cmds or []
            # OpenRGB impiega ~2 secondi a cercare i dispositivi a ogni avvio: se ogni riga indica il suo
            # dispositivo (-d), le unisco in un solo comando, cosi' la ricerca si fa una volta sola.
            # Col server acceso no: risponde subito, e il comando unito li' si blocca sui modi Static.
            if state is None and len(cmds) > 1 and all(a[:1] in (["-d"], ["--device"]) for a in cmds):
                done = _openrgb(*[x for a in cmds for x in a])
            else:
                done = False
            for args in ([] if done else cmds):
                ok = _openrgb(*args)
                if not ok and night and args[-2:] == ["--mode", "off"]:
                    # dispositivi senza "off" (alcune tastiere hanno solo Direct e Rainbow Wave)
                    dev = args[:-2]
                    _openrgb(*dev, "--mode", "direct", "--color", "000000") or \
                        _openrgb(*dev, "--mode", "static", "--color", "000000")
        # il mouse Corsair DOPO OpenRGB: mentre OpenRGB cerca i dispositivi tocca anche il ricevitore
        # del mouse, che si resetta (arcobaleno); quando ha finito, OpenLinkHub rimette le luci giuste
        time.sleep(3)
        pc.olh_night(night)
    threading.Thread(target=run, daemon=True).start()


def lights_off():
    _lights("notte")


def lights_restore():
    _lights("giorno")


def _quieter(data, gain):
    try:
        x, rate, ch = _wav_read(data)
        return _wav_write(x * gain, rate, ch)
    except (wave.Error, EOFError, ValueError):
        return data


# Cuffie col filo (23/11/2026, nel jack dietro il PC): se non ci sono cuffie Bluetooth,
# vale anche l'uscita analogica, ma solo se PipeWire dice che nella sua presa c'e' qualcosa ("available").
# Se la presa non sa dirlo ("unknown") non la uso: la private resta privata. ECHO_CUFFIE_FILO=0 la spegne.
WIRED_HEADPHONES = os.environ.get("ECHO_CUFFIE_FILO", "1") != "0"


def _wired_sink():
    if WINDOWS:
        return None
    try:
        out = subprocess.run(["pactl", "list", "sinks"], capture_output=True, text=True, timeout=3,
                             env=dict(os.environ, LC_ALL="C")).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    name, active, ports = None, None, {}
    for line in out.splitlines() + ["Sink #fine"]:
        t = line.strip()
        if line.startswith("Sink #"):
            if name and ".analog-" in name and active and ports.get(active) == "available":
                return name
            name, active, ports = None, None, {}
        elif t.startswith("Name:"):
            name = t.split(":", 1)[1].strip()
        elif t.startswith("Active Port:"):
            active = t.split(":", 1)[1].strip()
        elif t.startswith("analog-output") and ":" in t:
            ports[t.split(":", 1)[0]] = ("not available" if "not available" in t else
                                          "available" if t.endswith("available)") else "unknown")
    return None


def _headphones_sink():
    if not HEADPHONES:
        return None
    if WINDOWS:                          # indice del dispositivo d'uscita (sounddevice), None = niente cuffie
        return echo_win.headphones_device(HEADPHONES)
    try:
        out = subprocess.run(["pactl", "list", "short", "sinks"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) > 1 and HEADPHONES.lower() in parts[1].lower():
            return parts[1]
    return _wired_sink() if WIRED_HEADPHONES else None


LEAD_SILENCE = 0.35       # secondi di silenzio prima del suono: le cuffie "a riposo" si risvegliano
# 30/11/2026: le cuffie Bluetooth dopo qualche secondo di pausa ci mettono fino a ~1 s a ripartire e il
# ding (0,23 s) si perdeva. Appena il modello sente qualcosa che somiglia a "Hey Echo" l'uscita si sveglia con
# un attimo di silenzio (warm_output), e prima del ding si aspetta quanto manca per arrivare a BT_WAKE.
BT_WAKE = 0.9
_local_q = queue.Queue()
_local = {"worker": None, "last_end": 0.0, "proc": None, "tag": None, "warm_at": 0.0}


def _local_worker():
    """Suona gli audio delle cuffie uno alla volta, nell'ordine (niente sovrapposizioni)."""
    while True:
        data, ctype, tag = _local_q.get()
        if "wav" in ctype:
            try:
                x, rate, ch = _wav_read(data)
                now = time.monotonic()
                idle = now - _local["last_end"] > 3                     # cuffie a riposo?
                sink = _headphones_sink()
                sink = "" if sink is None else str(sink)
                lead = BT_WAKE if "bluez" in sink or WINDOWS else LEAD_SILENCE   # Windows: non si sa se e' Bluetooth
                if idle and _sink_running(sink):                        # sta gia' suonando (musica): e' sveglia
                    idle = False
                elif idle and now - _local["warm_at"] < 3:              # gia' svegliate da warm_output
                    lead = max(0.03, lead - (now - _local["warm_at"]))
                pad = np.zeros(int(rate * (lead if idle else 0.03)) * ch, dtype=np.float32)
                tail = np.zeros(int(rate * 0.12) * ch, dtype=np.float32)
                data = _wav_write(np.concatenate([pad, x, tail]), rate, ch)
            except (wave.Error, EOFError, ValueError):
                pass
        if WINDOWS:                                 # niente paplay: sounddevice (echo_win.Playback)
            try:
                _local["tag"] = tag
                _local["proc"] = echo_win.Playback(data, _headphones_sink())
                _local["proc"].wait(timeout=120)
            except Exception as e:
                log("audio output error:", e)
            finally:
                _local["proc"] = _local["tag"] = None
                _local["last_end"] = time.monotonic()
            continue
        suffix = ".ogg" if "ogg" in ctype else ".wav"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
            f.write(data)
        sink = _headphones_sink()
        cmd = ["paplay"] + ([f"--device={sink}"] if sink else []) + [f.name]
        try:
            _local["tag"] = tag
            _local["proc"] = subprocess.Popen(cmd)
            _local["proc"].wait(timeout=120)
        except (OSError, subprocess.TimeoutExpired):
            if _local["proc"]:
                _local["proc"].kill()
        finally:
            _local["proc"] = _local["tag"] = None
            os.remove(f.name)
            _local["last_end"] = time.monotonic()


def _sink_running(sink):
    """L'uscita sta gia' suonando qualcosa (quindi e' sveglia)? Senza nome: quella predefinita."""
    if WINDOWS:
        return False
    try:
        out = subprocess.run(["pactl", "list", "sinks", "short"], capture_output=True, text=True, timeout=2,
                             env=dict(os.environ, LC_ALL="C")).stdout
        default = sink or subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True,
                                         timeout=2).stdout.strip()
        return any(l.split()[1] == default and l.split()[-1] == "RUNNING" for l in out.splitlines() if len(l.split()) > 2)
    except (OSError, subprocess.TimeoutExpired):
        return False


def warm_output():
    """Sveglia le cuffie (private mode) prima del ding: un secondo e mezzo di silenzio sulla loro uscita.
    Non fa niente se stanno gia' suonando, se Echo parla dall'Echo Show o se l'ha appena fatto."""
    now = time.monotonic()
    if WINDOWS:                          # il silenzio iniziale lo aggiunge gia' _local_worker (BT_WAKE)
        return
    if not is_private() or is_quiet() or now - _local["warm_at"] < 3 or now - _local["last_end"] < 3 \
            or _local["proc"]:
        return
    sink = _headphones_sink()
    if (HEADPHONES and not sink) or _sink_running(sink or ""):
        return
    _local["warm_at"] = now

    def run():
        try:
            p = subprocess.Popen(["paplay", "--raw", "--rate=22050", "--channels=1", "--format=s16le"]
                                 + ([f"--device={sink}"] if sink else []),
                                 stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
            p.communicate(b"\0" * (22050 * 2 * 3 // 2), timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            pass
    threading.Thread(target=run, daemon=True).start()


def play_local(data, ctype, tag=None):
    """Riproduce sulle casse/cuffie del PC (in coda)."""
    if _local["worker"] is None:
        _local["worker"] = threading.Thread(target=_local_worker, daemon=True)
        _local["worker"].start()
    _local_q.put((data, ctype, tag))


def stop_local_alarm():
    p = _local["proc"]
    if p and _local["tag"] == "alarm":
        p.terminate()


def send_audio(data, ctype, public=False, loud=False):
    if is_night() and "wav" in ctype and not loud:
        data = _quieter(data, NIGHT_VOLUME)
    if is_private() and not public:
        if HEADPHONES and not _headphones_sink():
            log("private mode without headphones: answer on screen only")
            return                       # mai dalle casse del monitor: la private resta privata
        play_local(data, ctype)          # modalita' privata: solo nelle cuffie
        return
    try:
        token = open(TOKEN_FILE).read().strip()
        req = urllib.request.Request(ECHOPAD + "/api/speak", data=data, method="POST",
                                     headers={"X-Token": token, "Content-Type": ctype})
        with urllib.request.urlopen(req, timeout=3) as r:
            if json.load(r).get("ok"):
                return
    except Exception as e:
        log("EchoPad not answering, speaking from the PC:", e)
    play_local(data, ctype)


LAST_REPLY = [None]
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def split_for_speech(text):
    """Le risposte lunghe (report, meteo...) in due pezzi: la prima frase, da dire subito,
    e il resto, che viene preparato mentre Echo parla. Le risposte corte restano intere."""
    parts = [p for p in SENTENCE_END.split(text.strip()) if p]
    if len(parts) < 2 or len(text) < 90:
        return [text]
    first, i = parts[0], 1
    while len(first) < 25 and i < len(parts) - 1:       # "Here's your briefing." e' gia' abbastanza
        first, i = first + " " + parts[i], i + 1
    return [first, " ".join(parts[i:])]


def speak(text, lang=None, public=False):
    LAST_REPLY[0] = text
    log(f"Echo{' (quiet)' if is_quiet() else ''}: {text}")
    add_history(reply=text)
    if is_quiet():                                  # quiet mode: la risposta resta solo sullo schermo
        return
    light = is_private() and not public
    for chunk in split_for_speech(text):           # il primo pezzo parte mentre preparo il resto
        audio = synth(chunk, light=light)
        if light:
            try:
                with wave.open(io.BytesIO(audio)) as w:
                    live("speaking", w.getnframes() / w.getframerate())
            except wave.Error:
                pass
        send_audio(audio, "audio/wav", public=public)


def chime():
    global CHIME_WAV
    if CHIME_WAV is None:
        CHIME_WAV = make_chime()
    send_audio(CHIME_WAV, "audio/wav")


# ---------------------------------------------------------------------------
# Eseguire un comando
# ---------------------------------------------------------------------------
class Assistant:
    def __init__(self):
        self.lang = "it"
        self.last = None
        self.whisper = None
        self.robot = None
        if ROBOT_HOST:
            try:
                self.robot = Robot(on_finished=lambda: speak(say_line("finished", self.lang), self.lang))
            except ImportError:
                log("robot: narwal_client missing (NarwalIntegration folder)")

    META = ("retry", "wrong", "repeat_last")

    def handle(self, text, lang, audio=None):
        self.lang = lang
        text = fix_misheard(text)           # anche le abilita' ricevono la frase corretta ("whether" -> "weather")
        intent, source, _ = understand_text(text)
        log(f"Heard ({lang}): {text!r} -> {intent}" + ("" if source in ("keywords", "rule") else f" (by {source})")
            + f"   [{top_scores(text)}]")
        add_history(heard=text)
        reply = echo_skills.echo_pc.answer_pending(text)      # "yes" / "no" dopo "shut down"
        if reply:
            log(f"confirmation: {text!r}")
            speak(reply)
            return
        if intent in MODE_SWITCHES:
            line, public = self.mode_do(intent)
            speak(line, public=public)
            return
        if intent == "repeat_last":
            speak(LAST_REPLY[0] or _say("nothing_said"))
            return
        if intent == "retry":
            if not self.last:
                speak(_say("retry_none"))
                return
            log("retrying:", self.last["intent"])
            self.dispatch(self.last["text"], self.last["intent"], lang)
            return
        if intent == "wrong":
            self.try_other(lang)
            return
        if intent == "unknown" and echo_skills.quiz_active():
            intent = "geo_answer"       # durante il quiz, una parola sconosciuta e' una risposta sbagliata
        self.last = {"text": text, "intent": intent, "tried": {intent}, "audio": audio, "alt_done": False}
        self.dispatch(text, intent, lang)

    def try_other(self, lang):
        """'Wrong, try again': prima riascolta meglio l'ultima frase, poi prova la seconda ipotesi."""
        last = self.last
        if not last:
            speak(_say("retry_none"))
            return
        if last["audio"] is not None and self.whisper is not None and not last["alt_done"]:
            last["alt_done"] = True
            alt = transcribe_careful(self.whisper, last["audio"])
            if alt and normalize(alt) != normalize(last["text"]):
                intent = parse_intent(alt)
                if intent not in last["tried"] and intent not in self.META and intent not in MODE_INTENTS:
                    log(f"listened again: {alt!r} -> {intent}")
                    last["tried"].add(intent)
                    self.dispatch(alt, intent, lang)
                    return
        scores = score_intents(last["text"])
        for name, (score, _) in sorted(scores.items(), key=lambda kv: kv[1], reverse=True):
            if name in last["tried"] or name in self.META or score < 3:
                continue
            if name in ROBOT_INTENTS and not says_robot(last["text"]):
                continue
            if name in MODE_INTENTS:
                continue
            log(f"second guess: {name} ({score:.1f})")
            last["tried"].add(name)
            self.dispatch(last["text"], name, lang)
            return
        speak(_say("out_of_guesses"))

    def dispatch(self, text, intent, lang):
        if intent == "robot_hint":
            speak(_say("robot_hint"))
            return
        if intent in ("unknown", "thanks"):
            speak(say_line(intent, lang), lang)
            return
        if intent in ("chat", "greet"):
            speak(chat_line(intent, text))
            return
        if intent in echo_skills.SKILLS:
            ctx = echo_skills.Ctx(text, speak, lambda: dict(STATE))
            try:
                if intent in echo_skills.ONLINE_INTENTS and echo_config.offline():
                    reply = _say("offline_mode")
                elif intent in echo_skills.X11_INTENTS and echo_skills.WAYLAND:
                    reply = _say("wayland_unsupported")
                elif intent in echo_skills.WIN_UNSUPPORTED and WINDOWS:
                    reply = _say("windows_unsupported")
                else:
                    reply = echo_skills.SKILLS[intent][1](ctx)
            except Exception as e:
                log("skill error", intent, repr(e))
                reply = _say("weather_no_city") if str(e).startswith("no city") else _say("error")
            if intent in ("dnd_on", "dnd_off", "power_timer", "power_cancel", "lucky"):
                publish_extras()                # colori e conto alla rovescia sull'Echo subito
            if reply:
                speak(reply)
            return
        ok, line = self.robot_do(intent, lang)
        if ok and intent == "locate":
            time.sleep(3)       # lascia finire la voce del robot, poi risponde Echo
        speak(line, lang)

    def mode_do(self, intent):
        """Accende o spegne una modalita': a voce (handle) o dai bottoni della schermata Echo
        dell'Echo (watch_mode_commands). Restituisce (frase, public): public = la frase va detta
        dall'Echo anche in private (cuffie non collegate)."""
        if intent in ("private_on", "private_off"):
            was = is_private()
            if intent == "private_on":
                set_private(True)               # da qui in poi parla gia' nelle cuffie
                if HEADPHONES and not _headphones_sink():   # cuffie spente: lo dico dall'Echo
                    return _say("private_no_headphones"), True
                return _say("private_already_on" if was else "private_on"), False
            set_private(False)
            return _say("private_off" if was else "private_already_off"), False
        if intent in ("night_on", "night_off"):
            was = is_night()
            if intent == "night_on":
                _set_flag(NIGHT_FILE, True)         # la risposta e' gia' a volume basso
                if not was:
                    lights_off()
                return _say("night_already_on" if was else "night_on"), False
            _set_flag(NIGHT_FILE, False)
            if was:
                lights_restore()
            return _say("night_off" if was else "night_already_off"), False
        if intent in ("quiet_on", "quiet_off"):
            was = is_quiet()
            _set_flag(QUIET_FILE, intent == "quiet_on")     # da qui in poi solo testo
            if intent == "quiet_on":
                return _say("quiet_already_on" if was else "quiet_on"), False
            return _say("quiet_off" if was else "quiet_already_off"), False
        if intent == "voice_test":                  # bottone "Test" nelle impostazioni di EchoPad
            line = random.choice(VOICE_TEST_LINES)
            speak(line)
            return line, False
        if intent in ("dnd_on", "dnd_off"):
            ctx = echo_skills.Ctx("", lambda *a, **k: None, lambda: dict(STATE))
            line = echo_skills.SKILLS[intent][1](ctx)
            publish_extras()                    # colore rosa sull'Echo subito
            return line, False
        # normal_mode
        if is_night():
            lights_restore()
        for f in (NIGHT_FILE, QUIET_FILE):
            _set_flag(f, False)
        set_private(False)
        return _say("normal_mode"), False

    def robot_do(self, intent, lang=None):
        """Esegue un comando del robot: a voce (dispatch) o dalla scheda Narwal dell'Echo
        (watch_robot_commands). Restituisce (riuscito, frase che Echo direbbe)."""
        name, args, kwargs = robot_action(intent)
        if not self.robot:
            return False, _say("no_robot")
        try:
            resp = self.robot.call(name, *args, **kwargs)
        except Exception as e:
            log("robot error:", repr(e))
            return False, say_line("offline", lang)
        s = self.robot.state
        write_state(robot=robot_summary(s))
        if intent == "battery":
            return True, battery_line(s.battery_level, lang)
        if intent == "status":
            return True, status_line(s, lang)
        if resp is not None and not resp.success:
            log("robot answer:", resp.result_code)
            return False, refusal_line(intent, resp.result_code, s, lang)
        return True, say_line(intent, lang)


# ---------------------------------------------------------------------------
# Ascolto: microfono -> "Hey Echo" -> registrazione del comando -> Whisper
# ---------------------------------------------------------------------------
def find_mic():
    try:
        out = subprocess.run(["pactl", "list", "short", "sources"],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) > 1 and MIC_HINT.lower() in parts[1].lower() and not parts[1].endswith(".monitor"):
            return parts[1]
    return None


class Mic:
    """Legge il microfono con parec. Se il microfono si stacca e si riattacca (cavo, porta USB),
    se ne accorge da solo e si ricollega a quello giusto: niente piu' riavvii a mano di Echo."""

    def __init__(self):
        self.q = queue.Queue(maxsize=400)
        self.lock = threading.Lock()
        self.proc = None
        self.device = None
        self._start()
        threading.Thread(target=self._watch, daemon=True).start()

    def _start(self):
        with self.lock:
            old = self.proc
            mic = find_mic()
            cmd = ["parec", "--rate", str(RATE), "--channels", "1", "--format", "s16le", "--latency-msec", "40"]
            if mic:
                cmd += ["--device", mic]
            self.device = mic
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
            proc = self.proc
            self.flush()
        if old:
            try:
                old.kill()
            except OSError:
                pass
        log("microphone:", mic or "the default one (" + MIC_HINT + " not found)")
        threading.Thread(target=self._reader, args=(proc,), daemon=True).start()

    def _reader(self, proc):
        size = CHUNK * 2
        while True:
            data = proc.stdout.read(size)
            if not data or len(data) < size:
                if proc is self.proc:              # chiuso da solo, non sostituito da _start
                    log("the microphone closed: reconnecting")
                    time.sleep(1)
                    self._start()
                return
            try:
                self.q.put_nowait(np.frombuffer(data, dtype=np.int16))
            except queue.Full:
                pass

    def _watch(self):
        """Ascolta gli eventi audio: quando compare o sparisce un microfono, controlla se quello giusto
        e' cambiato (staccato -> predefinito, riattaccato -> di nuovo lui) e si ricollega."""
        while True:
            try:
                ev = subprocess.Popen(["pactl", "subscribe"], stdout=subprocess.PIPE, text=True)
            except OSError:
                return
            for line in ev.stdout:
                if "on source" in line and ("'new'" in line or "'remove'" in line):
                    time.sleep(1.5)              # il microfono riattaccato ha bisogno di un attimo
                    if find_mic() != self.device:
                        log("the microphone changed: reconnecting")
                        self._start()
            time.sleep(2)                        # pactl si e' chiuso (audio riavviato): riprovo

    def frame(self):
        return self.q.get()

    def flush(self):
        while not self.q.empty():
            try:
                self.q.get_nowait()
            except queue.Empty:
                break


MIC_FILE = os.environ.get("ECHO_MIC_FILE")      # prove: un WAV al posto del microfono (vedi FileMic)


class FileMic:
    """Microfono finto per le prove (ECHO_MIC_FILE=percorso, WAV 16 kHz mono): silenzio, e ogni volta che il file
    viene scritto di nuovo lo "sente" una volta, al ritmo vero. Cosi' si prova Echo senza parlare."""

    def __init__(self, path):
        self.path, self.device, self.q = path, "file " + path, queue.Queue()
        self.seen = self._sig()
        self.next = time.monotonic()
        log("microphone: test file", path)

    def frame(self):
        self.next += CHUNK / RATE
        time.sleep(max(0.0, self.next - time.monotonic()))
        if self.q.empty() and self._sig() not in (None, self.seen):
            self.seen = self._sig()
            try:
                with wave.open(self.path) as w:
                    x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
                for i in range(0, len(x) - CHUNK + 1, CHUNK):
                    self.q.put(x[i:i + CHUNK])
                log("test file heard:", self.path)
            except (OSError, wave.Error, EOFError) as e:
                log("test file error:", e)
        return np.zeros(CHUNK, dtype=np.int16) if self.q.empty() else self.q.get()

    def _sig(self):
        try:
            st = os.stat(self.path)
            return st.st_mtime_ns, st.st_size
        except OSError:
            return None

    def flush(self):
        pass


def rms(frame):
    return float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))


def record_command(mic, noise, wake_peak=None):
    """Registra fino a quando smetti di parlare. Restituisce None se non dici niente.
    La soglia "stai parlando" segue anche il volume della parola d'attivazione: se l'hai detta piano,
    anche il comando sara' piano (24/11/2026; prima era fissa ad almeno 120 e i comandi bisbigliati si perdevano)."""
    threshold = max(noise * 2.5, 120.0)
    if wake_peak:
        threshold = max(noise * CMD_SNR, CMD_MIN, min(threshold, wake_peak * 0.4))
    frames, started, quiet = [], False, 0
    max_frames, wait_frames, end_quiet = int(8 * RATE / CHUNK), int(4 * RATE / CHUNK), int(END_SILENCE * RATE / CHUNK)
    for i in range(max_frames):
        f = mic.frame()
        frames.append(f)
        if rms(f) > threshold:
            started, quiet = True, 0
        elif started:
            quiet += 1
            if quiet >= end_quiet:
                break
        elif i >= wait_frames:
            return None
    return np.concatenate(frames).astype(np.float32) / 32768.0 if started else None


MIC_OFF_FILE = os.path.expanduser("~/.cache/echo-voice/mic_off")


# Parola d'attivazione: "Hey Echo" col modello addestrato apposta (models/hey_echo.onnx, 24/11/2026).
# Finche' il file non c'e', resta il modello di openWakeWord "hey_jarvis". ECHO_WAKE_MODEL = altro file .onnx.
WAKE_MODEL_FILE = os.environ.get("ECHO_WAKE_MODEL", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                  "models", "hey_echo.onnx"))
WAKE_ECHO = os.path.exists(WAKE_MODEL_FILE)
WAKE_WORD = "echo" if WAKE_ECHO else "jarvis"           # la parola che Whisper deve sentire nella verifica
WAKE_PHRASE = "Hey Echo" if WAKE_ECHO else "Hey Jarvis"
# come Whisper puo' scrivere "echo" (o "jarvis") sentito al volo
WAKE_SPELLINGS = {"echo": ("echo", "eko", "eco", "ecco", "ekko", "echoes", "ego", "aiko",
                           "ecko", "ekho", "eccho", "eho", "heko", "hecho"),   # pronuncia all'italiana (25/11)
                  "jarvis": ("jarvis", "jervis", "travis", "jarvi")}[WAKE_WORD]
WAKE_SIMILAR = 0.75 if WAKE_WORD == "echo" else 0.6   # "echo" e' corta: "go" o "hello" non devono bastare
# Volume minimo (24/11/2026): prima la voce doveva avere un picco di almeno 150 (e 3 volte il rumore),
# e "Hey Jarvis" detto piano veniva scartato come "troppo piano" anche col modello sicuro al 99%.
# Il modello lo riconosce bene anche a 60-90 se la stanza e' silenziosa: conta il rapporto col rumore.
WAKE_SNR = float(os.environ.get("ECHO_WAKE_SNR", "2.0"))          # picco della voce / rumore di fondo
WAKE_MIN_PEAK = float(os.environ.get("ECHO_WAKE_MIN", "45"))      # sotto questo e' davvero solo rumore
CMD_SNR, CMD_MIN = 1.8, 40.0                                      # stesso discorso per l'inizio del comando
WAKE_STRIP = re.compile(r"^\W*(hey|hei|ehi|hi|a)\W*(" + "|".join(WAKE_SPELLINGS) + r")\b\W*", re.I)


def sounds_like_wake(text):
    """C'e' una parola (o due parole attaccate, "ec ho") abbastanza simile alla parola d'attivazione?"""
    from difflib import SequenceMatcher
    words = re.findall(r"[a-z]+", text.lower())
    cands = words + [a + b for a, b in zip(words, words[1:])]
    return any(w in WAKE_SPELLINGS or SequenceMatcher(None, w, WAKE_WORD).ratio() >= WAKE_SIMILAR for w in cands)


# "echo" e' corta: Whisper a volte la scrive "I go", "a cool", "Ackle". Se il modello e' molto sicuro
# (WAKE_TRUST) basta che Whisper senta un saluto all'inizio ("hey ..."): i falsi allarmi veri visti nei log
# ("Thank you.", risate, frasi a caso) non cominciano cosi'. Prova del 24/11: 83% delle "hey echo"
# a volume normale invece di 49%, frasi simili passate 1 su 150.
# 25/11/2026: con una pronuncia italiana ("hey eko") Whisper scriveva "Hey, I come", "Here you come",
# "Yeah, come", "And I go", "I hear go" col modello a 0,93-0,96: scartate. Soglia di fiducia a 0,9 e saluti
# piu' larghi ("hey" sentito come "and", "yeah", "here", "I"). I falsi allarmi dei log restano fuori.
WAKE_TRUST = 0.9
WAKE_GREETING = re.compile(r"^\W*(hey|hi|hei|hay|he|heh|a|and|yeah|yeh|here|i(?!')|eh|ehi)\b", re.I)
# Seconda strada (25/11/2026): "hey eko" detto all'italiana a volte non porta il modello alla soglia
# (WAKE_THRESHOLD) o gli fa fare un picco solo. Se il punteggio passa WAKE_SOFT, alla fine del picco Whisper
# ascolta lo stesso, ma vale solo se sente davvero "echo" (o "eko", "eco"...): niente regola del saluto.
# Al massimo una prova ogni WAKE_SOFT_GAP secondi. ECHO_SOGLIA_BASSA=1 la spegne.
WAKE_SOFT = float(os.environ.get("ECHO_SOGLIA_BASSA", "0.3"))
WAKE_SOFT_GAP = 1.5


# 25/12/2026: "ecco" in un discorso in italiano svegliava Echo (fino a 0,94): Whisper lo
# scrive "Ecco", "Echo" o "Eco", e bastava la parola da sola. Ora vale solo con un saluto SUBITO prima. Con "ecco", o
# col modello poco sicuro (strict), serve un vero "hey": "ah ecco", "eh ecco", "ed ecco" sono italiano normale.
WAKE_HEY = ("hey", "hei", "hay", "ehi", "hi", "hy", "ehy", "ey", "ay")
WAKE_RHYMES = ("pay", "they", "say")              # "hey" sentito male: valgono solo davanti a "echo", non a "ecco"
WAKE_WHOLE = ("heko", "hecho", "aiko")            # qui "hey" e' gia' attaccato alla parola
WAKE_ITALIAN = ("ecco", "eccho", "ekko")


def wake_heard(text, peak_score=0.0, strict=False):
    """"" se in quello che ha scritto Whisper non c'e' "Hey Echo"; altrimenti "word" o "greeting" (il perche')."""
    from difflib import SequenceMatcher
    if not WAKE_ECHO:
        return "word" if sounds_like_wake(text) else ""
    words = re.findall(r"[^\W\d_]+", text.lower())
    italian = False
    for i, w in enumerate(words):
        if w in WAKE_WHOLE:
            return "word"
        for cand in (w, w + words[i + 1] if i + 1 < len(words) else ""):       # anche spezzata: "ec ho"
            if not cand or not (cand in WAKE_SPELLINGS or SequenceMatcher(None, cand, WAKE_WORD).ratio() >= WAKE_SIMILAR):
                continue
            before = words[i - 1] if i else ""
            if before in WAKE_HEY:
                return "word"
            if cand in WAKE_ITALIAN:
                italian = True
            elif before in WAKE_RHYMES:
                return "word"
            elif not strict and before and WAKE_GREETING.match(before):
                return "word"
    if italian or strict:
        return ""                       # "And ecco ..." non deve rientrare dalla regola del saluto
    return "greeting" if peak_score >= WAKE_TRUST and WAKE_GREETING.match(text) else ""


def vowel_before_k(audio):
    """25/12/2026: "echo" si dice con la e chiusa, "ecco" con la e aperta e la c doppia; Whisper le scrive uguali.
    Misura la vocale prima dell'ultima chiusura della k: "e 350/2190 k 90" = F1/F2 in Hz (F1 basso = e chiusa) e
    durata della chiusura in ms; "" se non si trova. Per ora solo nel registro, non decide niente: su voci
    sintetiche hey eko ha F1 ~440 e k ~90 ms, ecco F1 ~500 e k ~135-170 ms, ma F1 si sovrappone: per una soglia
    servono i valori della voce vera."""
    from scipy.signal import resample_poly
    h = RATE // 100
    level = np.array([np.sqrt(np.mean(audio[i:i + h] ** 2)) for i in range(0, len(audio) - h, h)])
    loud = level > level.max() * 0.12
    k = gap = None
    i = 0
    while i < len(loud):
        j = i
        while j < len(loud) and loud[j] == loud[i]:
            j += 1
        # una chiusura: 30-260 ms di silenzio con almeno 60 ms di voce prima e 40 dopo
        if not loud[i] and 3 <= j - i <= 26 and i >= 6 and loud[i - 6:i].all() and loud[j:j + 4].sum() == 4:
            k, gap = i, j - i
        i = j
    if k is None:
        return ""
    found, n = [], 10
    for m in range(k - 5, k):
        x = resample_poly(audio[max(0, (m - 3) * h):m * h].astype(float), 1, 2)
        x = np.append(x[:1], x[1:] - 0.95 * x[:-1]) * np.hamming(len(x))
        r = np.correlate(x, x, "full")[len(x) - 1:len(x) + n]
        mat = np.array([[r[abs(a - b)] for b in range(n)] for a in range(n)]) + np.eye(n) * r[0] * 1e-4
        z = np.roots(np.append(1, -np.linalg.solve(mat, r[1:n + 1])))
        z = z[z.imag > 0]
        f = np.angle(z) * 4000 / np.pi
        f = sorted(f[(f > 200) & (f < 3500) & (-np.log(np.abs(z)) * 8000 / np.pi < 500)])
        if len(f) > 1:
            found.append(f[:2])
    if not found:
        return ""
    f1, f2 = np.median(np.array(found), axis=0)
    return f"e {f1:.0f}/{f2:.0f} k {gap * 10}"


def verify_wake(whisper, frames, noise, peak_score=0.0, strict=False):
    """(vero, motivo): il pezzo di audio con "Hey Echo" contiene davvero una voce che dice Echo?
    strict: deve esserci proprio la parola (seconda strada, modello poco sicuro)."""
    peak = max(rms(f) for f in frames)
    if peak < max(noise * WAKE_SNR, WAKE_MIN_PEAK):
        return False, f"too quiet (peak {peak:.0f}, noise {noise:.0f})"
    audio = np.concatenate(frames).astype(np.float32) / 32768.0
    segments, _ = whisper.transcribe(audio, language="en", beam_size=1, without_timestamps=True,
                                     condition_on_previous_text=False, vad_filter=False)
    text = " ".join(x.text.strip() for x in segments).strip()
    heard = wake_heard(text, peak_score, strict)
    try:
        vowel = vowel_before_k(audio)
    except Exception:
        vowel = ""                      # e' solo una misura: mai bloccare "Hey Echo"
    why = f"Whisper: {text!r}" + (f" (model sure {peak_score:.2f})" if heard == "greeting" else "")
    return bool(heard), why + (f" [{vowel}]" if vowel else "")


def listen_forever(assistant):
    import openwakeword
    from faster_whisper import WhisperModel
    from openwakeword.model import Model

    log("loading models...")
    wake = Model(wakeword_models=[WAKE_MODEL_FILE if WAKE_ECHO else "hey_jarvis"], inference_framework="onnx")
    log(f"wake word: {WAKE_PHRASE}" + ("" if WAKE_ECHO else f" ({WAKE_MODEL_FILE} missing)"))
    whisper = load_whisper(WhisperModel)
    assistant.whisper = whisper
    _ = openwakeword  # solo per chiarezza: i modelli vengono da qui
    mic = FileMic(MIC_FILE) if MIC_FILE else echo_win.Mic(RATE, CHUNK, MIC_HINT, log) if WINDOWS else Mic()
    noise = 200.0
    debug = os.environ.get("ECHO_DEBUG") == "1"
    peak_level = peak_score = 0.0
    frames_seen = 0
    log(f'ready: say "{WAKE_PHRASE}"')
    mic_off = None
    hits = 0
    soft_peak, soft_wait, soft_last = 0.0, 0, 0.0      # seconda strada (punteggio sotto la soglia)
    from collections import deque
    recent = deque(maxlen=WAKE_BUFFER)
    recent_scores = deque(maxlen=WAKE_BUFFER)
    while True:
        f = mic.frame()
        recent.append(f)
        # ascolto spento dal reattore sull'Echo: il microfono continua a scorrere (niente audio vecchio
        # quando si riaccende) ma "Hey Echo" non viene cercato, e il processore riposa
        off = os.path.exists(MIC_OFF_FILE)
        if off != mic_off:
            mic_off = off
            log("listening off (from EchoPad)" if off else "listening on")
            write_state(mic_off=off)
            if not off:
                try:
                    wake.reset()
                except Exception:
                    pass
        if off:
            continue
        level = rms(f)
        if level < noise * 2:          # rumore di fondo: solo quando non parli
            noise = max(10.0, 0.95 * noise + 0.05 * level)
        score = max(wake.predict(f).values())
        recent_scores.append(score)
        meter_tick(level, noise, score)
        if debug:
            peak_level, peak_score = max(peak_level, level), max(peak_score, score)
            frames_seen += 1
            if frames_seen >= RATE // CHUNK:   # circa ogni secondo
                bar = "#" * min(40, int(peak_level / 250))
                log(f"volume {peak_level:6.0f} {bar:<40} wake {peak_score:.2f}")
                peak_level = peak_score = 0.0
                frames_seen = 0
        strict = False
        if score >= WAKE_SOFT:
            warm_output()               # sembra "Hey Echo": intanto sveglio le cuffie per il ding
        if score < WAKE_THRESHOLD:
            if hits:                    # un picco solo sopra la soglia: prova la seconda strada
                soft_peak = max(soft_peak, max(recent_scores, default=score))
                soft_wait = 0
            hits = 0
            if score >= WAKE_SOFT:      # seconda strada: aspetta la fine del picco
                soft_peak = max(soft_peak, score)
                soft_wait = 0
                continue
            if not soft_peak:
                continue
            soft_wait += 1
            if soft_wait < WAKE_TAIL:   # ancora un attimo: la fine di "eko"
                continue
            cand, soft_peak = soft_peak, 0.0
            if not WAKE_VERIFY or not WAKE_ECHO or time.time() - soft_last < WAKE_SOFT_GAP:
                continue
            soft_last = time.time()
            t0 = time.time()
            try:
                ok, why = verify_wake(whisper, list(recent), noise, cand, strict=True)
            except Exception as e:
                ok, why = False, f"verifica non riuscita: {e!r}"
            if not ok:
                if not why.startswith("too quiet"):
                    log(f"almost ({cand:.2f}): {why}  [{time.time() - t0:.2f}s]")
                continue
            log(f"{WAKE_PHRASE} confirmed (second path, {cand:.2f}): {why}  [{time.time() - t0:.2f}s]")
            score = cand
            strict = True
        else:
            hits += 1
            if hits < WAKE_FRAMES and score < WAKE_SURE:
                continue
            hits = 0
            soft_peak = 0.0
        if WAKE_VERIFY and not strict:
            t0 = time.time()
            frames = list(recent) + [mic.frame() for _ in range(WAKE_TAIL)]
            try:
                ok, why = verify_wake(whisper, frames, noise, max(recent_scores, default=score))
            except Exception as e:
                ok, why = True, f"verifica non riuscita: {e!r}"
            if not ok:
                log(f"false alarm ({score:.2f}): {why}  [{time.time() - t0:.2f}s]")
                wake.reset()
                recent.clear()
                recent_scores.clear()
                continue
            log(f"{WAKE_PHRASE} confirmed: {why}  [{time.time() - t0:.2f}s]")
        if strict:
            wake.reset()
            recent_scores.clear()
        log(f"{WAKE_PHRASE}! ({score:.2f})  background noise {noise:.0f}")
        live("listening")
        chime()
        t0 = time.time()
        audio = record_command(mic, noise, max((rms(x) for x in recent), default=None))
        live("thinking")
        if audio is None:
            # nessuna frase dopo il ding: quasi sempre un falso allarme, quindi niente risposta a voce
            log("no command heard: listening again")
        else:
            t1 = time.time()
            lang, text = transcribe(whisper, audio)
            if text:                     # 18/12/2026: comando incerto -> in italiano, poi a elenco chiuso
                better, why = understand(whisper, audio, text)
                if why:
                    log(f"heard {text!r}: {why}")
                text = better
            log(f"recorded {t1 - t0:.1f}s, understood in {time.time() - t1:.1f}s")
            if text:
                assistant.handle(text, lang, audio)
                log(f"answer started {time.time() - t1 + END_SILENCE:.1f}s after the end of the sentence")
            else:
                speak(say_line("silence", assistant.lang), assistant.lang)
        live("idle")
        publish_extras()                 # un timer o un promemoria appena creato compare subito
        wake.reset()
        mic.flush()


def _preload_cuda_libs():
    """Se le librerie CUDA sono state installate con pip (nvidia-cublas-cu12, nvidia-cudnn-cu12),
    le carico a mano: cosi' non serve impostare LD_LIBRARY_PATH."""
    import ctypes
    import glob
    import site
    if WINDOWS:
        echo_win.cuda_dll_dirs()
        return
    for base in site.getsitepackages():
        for pattern in ("nvidia/cublas/lib/libcublas*.so*", "nvidia/cudnn/lib/libcudnn*.so*"):
            for lib in sorted(glob.glob(os.path.join(base, pattern))):
                try:
                    ctypes.CDLL(lib, mode=ctypes.RTLD_GLOBAL)
                except OSError:
                    pass


def load_whisper(WhisperModel):
    """Prova la scheda video (molto piu' veloce); se non va, usa il processore."""
    use_gpu = WHISPER_DEVICE == "cuda"
    if WHISPER_DEVICE == "auto":
        # 28/11/2026: senza una scheda NVIDIA usabile non si prova nemmeno (si scaricava per niente il
        # modello grande, ~1,5 GB, per poi ripiegare sul processore)
        try:
            import ctranslate2
            use_gpu = ctranslate2.get_cuda_device_count() > 0
        except Exception:
            use_gpu = False
    if use_gpu:
        try:
            _preload_cuda_libs()
            model = _whisper_model(WhisperModel, WHISPER_MODEL_GPU, device="cuda", compute_type="float16")
            segs, _ = model.transcribe(np.zeros(RATE, dtype=np.float32), language="en", beam_size=1)
            list(segs)                       # prova vera: la trascrizione parte solo leggendo i risultati
            log(f"Whisper {WHISPER_MODEL_GPU} on the GPU")
            return model
        except Exception as e:
            log("GPU not used:", e)
    log(f"Whisper {WHISPER_MODEL} on the CPU")
    return _whisper_model(WhisperModel, WHISPER_MODEL, device="cpu", compute_type="int8")


def _whisper_model(WhisperModel, name, **kw):
    """Prima il modello gia' scaricato, senza chiedere niente a Hugging Face (28/11/2026: prima a ogni avvio
    controllava se c'erano versioni nuove); lo scarica solo se manca, e mai in modalita' offline."""
    try:
        return WhisperModel(name, local_files_only=True, **kw)
    except Exception:
        if echo_config.offline():
            raise
        return WhisperModel(name, **kw)


def _transcribe_as(whisper, audio, lang):
    """Passata veloce: una sola ipotesi, niente timestamp, frasi indipendenti tra loro."""
    segments, _ = whisper.transcribe(audio, language="en", beam_size=1, without_timestamps=True,
                                     condition_on_previous_text=False,
                                     initial_prompt=PROMPTS["en"], vad_filter=False)
    return strip_wake(" ".join(s.text.strip() for s in segments))


def transcribe_careful(whisper, audio):
    """Seconda passata, piu' lenta e senza suggerimenti: per 'wrong, try again'."""
    segments, _ = whisper.transcribe(audio, language="en", beam_size=10, temperature=0.2,
                                     vad_filter=False)
    return strip_wake(" ".join(s.text.strip() for s in segments))


def strip_wake(text):
    """Toglie "Hey Echo" dall'inizio, anche se detto due volte (18/12/2026: "Hey echo" diventava private_off)."""
    text = text.strip()
    while True:
        cut = WAKE_STRIP.sub("", text).strip()
        if cut == text:
            return text
        text = cut


def intent_confidence(text):
    """Quanto e' sicuro il comando capito: 10 = certo, 0 = non capito. "launch_unknown" ("open X" con un X che non
    c'e') conta come non capito (19/12/2026): cosi' "open o bessa" non batte "open OBS" della seconda possibilita'."""
    intent, _, conf = understand_text(text)
    return 0.0 if intent in ("unknown", "robot_hint", "launch_unknown") else conf


_known = {"at": 0.0, "words": set()}


def known_words():
    """Le parole che Echo conosce: quelle dei comandi, delle frasi della seconda possibilita', e i nomi delle app e
    dei giochi installati (aggiornate ogni 5 minuti). Servono a scartare le frasi italiane tradotte a meta'."""
    if time.time() - _known["at"] < 300 and _known["words"]:
        return _known["words"]
    words = {w for phrases in PHRASES.values() for phrase in phrases for w, _ in phrase}
    names = [p for p in echo_closed.BASE]
    try:
        names += [n for n, *_ in echo_skills.echo_pc.installed_apps()]
        names += [n for n, _ in echo_skills.echo_pc.steam_games()]
    except Exception:
        pass
    for n in names:
        words.update(normalize(n).split())
    _known.update(at=time.time(), words=words)
    return words


IT_PROMPT = ("Apri Discord. Metti la musica. Canzone successiva. Alza il volume. Modalita' notte. Che ore sono? "
             "Metti una sveglia alle 7. Metti un timer di 5 minuti. Inizia a registrare. Salva la clip.")
IT_SURE = 8.0      # in italiano si accetta solo un comando quasi certo (una frase qualsiasi arriva a 6)


def understand(whisper, audio, text):
    better, why = _understand(whisper, audio, text)
    # la sospensione parte senza chiedere: solo se il comando e' certo
    if better and parse_intent(better) == "power_sleep" and intent_confidence(better) < 10:
        return "", f"{why or better!r}; sleep command not certain, ignored"
    return better, why


def _understand(whisper, audio, text):
    """Se il comando sentito in inglese e' incerto: prima lo si riascolta in italiano (con un modello
    multilingue, es. large-v3-turbo; Echo risponde comunque in inglese), poi la seconda possibilita'
    a elenco chiuso. Restituisce (frase da usare, perche' o None)."""
    conf = intent_confidence(text)
    if conf >= echo_closed.SURE:
        return text, None
    if getattr(whisper.model, "is_multilingual", False):
        try:
            segments, _ = whisper.transcribe(audio, language="it", beam_size=1, without_timestamps=True,
                                             condition_on_previous_text=False, initial_prompt=IT_PROMPT,
                                             vad_filter=False)
            it = strip_wake(" ".join(s.text.strip() for s in segments))
            en = echo_italian.translate(it, known_words())
            if en and intent_confidence(en) >= max(IT_SURE, conf + 0.01):
                return en, f"in Italian {it!r} -> {en!r}"
            if not en:
                log(f"Italian {it!r}: not a command")
        except Exception as e:
            log("Italian pass failed:", e)
    return echo_closed.second_chance(whisper, WHISPER_MODEL_GPU, audio, text, conf)


def transcribe(whisper, audio):
    """Solo inglese: niente riconoscimento della lingua."""
    return "en", _transcribe_as(whisper, audio, "en")


def prepare_sense():
    """Carica il modello del senso delle frasi (echo_sense) senza far aspettare l'ascolto."""
    import echo_sense_examples as ex
    if (not echo_sense.available() and os.environ.get("ECHO_SENSE", "1") != "0" and not echo_config.offline()
            ):
        log("downloading the sense of phrases model (about 23 MB, once)...")
        if not echo_sense.download():
            log("sense of phrases: download failed:", echo_sense._state.get("error"))
    if echo_sense.prepare(COMMANDS, ex.EXAMPLES, ex.NOT_COMMANDS, skip=KEYWORD_ONLY):
        log(f"sense of phrases ready ({len(echo_sense._state['texts'])} examples, "
            f"{echo_sense._state.get('prep_s', 0):.1f}s)")
    elif echo_sense.available():
        log("sense of phrases unavailable:", echo_sense._state.get("error"))


def main():
    args = sys.argv[1:]
    if args[:1] == ["--parla"] and len(args) >= 2:
        speak(" ".join(args[1:]))
        return
    assistant = Assistant()
    if args[:1] == ["--testo"] and len(args) >= 2:
        prepare_sense()
        text = " ".join(args[1:])
        lang = "en" if re.search(r"\b(the|clean|vacuum|mop|where|what|battery|go)\b", text.lower()) else "it"
        assistant.handle(text, lang)
        time.sleep(1)
        return
    threading.Thread(target=heartbeat, daemon=True).start()
    write_state(private=is_private(), night=is_night(), quiet=is_quiet())
    if is_private():
        log("private mode: Echo speaks in the headphones")
    write_alarm_sounds()
    echo_skills.setup(speak, ring=ring, log=log, alarm=alarm_fire, timer=timer_fire)
    if args[:1] == ["--benvenuto"]:
        speak(_say("welcome"))
        time.sleep(1)
        return
    threading.Thread(target=welcome_on_boot, daemon=True).start()
    threading.Thread(target=prepare_sense, daemon=True).start()
    threading.Thread(target=watch_robot_commands, args=(assistant,), daemon=True).start()
    threading.Thread(target=watch_mode_commands, args=(assistant,), daemon=True).start()
    threading.Thread(target=watch_clock_commands, daemon=True).start()
    threading.Thread(target=watch_text_commands, args=(assistant,), daemon=True).start()
    try:
        listen_forever(assistant)
    except KeyboardInterrupt:
        log("Echo stopped.")


if __name__ == "__main__":
    main()
