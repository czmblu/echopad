"""echo_closed.py - seconda possibilita' quando Echo non capisce (18/12/2026).

Con un accento (es. italiano) o parlando stanchi, Whisper scrive cose come "Greatness 30" o "Open a BS".
Quando il comando capito e' incerto, si chiede a Whisper quanto l'audio somiglia a ognuno dei comandi
tipici qui sotto (testo forzato: probabilita' di ogni parola dato l'audio). Si cambia la frase solo se il
migliore e' abbastanza probabile e stacca bene il secondo; altrimenti resta quella sentita.

Misure su comandi sintetici con accento italiano forte: capiti da 41 a 54 su 100, inglese da 96 a 98,
nessuna frase qualsiasi in piu' presa per un comando. Costa ~0,6 s, solo quando serve e solo sulla GPU.
"""
import re

import numpy as np

# Comandi tipici (forme brevi). Niente comandi che spengono/riavviano il PC e niente frasi con testo libero
# (promemoria, "type ..."): un errore li' farebbe danni o perderebbe le parole.
PHRASES = """
open OBS|close OBS|open Discord|close Discord|open Firefox|close Firefox|open YouTube Music|open Steam|open files
open WhatsApp|open Telegram|open Signal|open the terminal
start recording|stop recording|pause the recording|clip that|save the last five minutes
start the replay buffer|stop the replay buffer
set an alarm for 7|set an alarm for 7 a.m.|loud alarm at 6:30|what alarms do I have|cancel the alarm
set a timer for 5 minutes|set a timer for 10 minutes|how long is left|cancel the timer
what are my reminders|what's on today|what's on tomorrow|what's next
what time is it|what's the date|what day is it
what's the weather|what's the weather tomorrow|will it rain|will it rain tomorrow|temperature outside|when is sunset
play music|play some music|pause the music|stop the music|next song|previous song|restart the song|what's playing
shuffle|repeat|play a random playlist
volume up|volume down|set the volume to 40|what's the volume|mute|unmute|mute Discord|deafen|leave the call
report|CPU temperature|GPU temperature|how hot is the CPU|how hot is the GPU|temperatures|CPU usage|GPU usage
how much RAM|disk space|battery status|headphones battery|mouse battery
take a screenshot|lock the screen|shut down in 30 minutes|shut down in one hour|cancel the shutdown
when will you shut down
brightness 30|brighter|darker|do not disturb|do not disturb off
private mode|private mode off|night mode|night mode off|quiet mode|quiet mode off|normal mode
maximize the window|minimize the window|minimize everything|close this window
launch Geometry Dash|launch Minecraft
tell me a joke|flip a coin|roll a dice|how are you|good morning|good night|hello|thank you|who are you
what can you say|never mind|repeat that
"""
BASE = list(dict.fromkeys(p.strip() for p in re.split(r"[|\n]", PHRASES) if p.strip()))

# Soglie per modello (misurate): (minimo del migliore = media del log della probabilita' per parola,
# quanto deve staccare il secondo). Con un modello non misurato la seconda possibilita' e' spenta:
# con "small" le stesse soglie prendevano per comandi 14 frasi qualsiasi su 40.
TUNED = {"distil-large-v3": (-4.5, 0.8), "large-v3-turbo": (-4.0, 1.0)}
SURE = 9.0           # sopra questo punteggio il comando capito si tiene cosi' com'e'

NUM = re.compile(r"\d+(?:[:.]\d+)?(?:\s*[ap]\.?\s*m\.?)?", re.I)


def with_numbers(phrases, heard):
    """I numeri sentiti (ore, minuti, volume) si mettono anche nei comandi che ne hanno uno."""
    nums = NUM.findall(heard)
    out = list(phrases)
    if nums:
        for p in phrases:
            if NUM.search(p):
                q = p
                for n in nums[:2]:
                    q = NUM.sub(n.replace(".", ":") if "." in n else n, q, count=1)
                out.append(q)
    return list(dict.fromkeys(out))


class Closed:
    def __init__(self, model):
        from faster_whisper.tokenizer import Tokenizer
        self.m = model
        self.tok = Tokenizer(model.hf_tokenizer, model.model.is_multilingual, task="transcribe", language="en")

    def score(self, audio, cands):
        """[(media log-probabilita' per parola, frase)], dalla piu' probabile."""
        import ctranslate2
        feats = self.m.feature_extractor(audio)
        n = feats.shape[-1]
        feats = np.pad(feats, ((0, 0), (0, max(0, 3000 - n))))[:, :3000]
        enc = np.array(self.m.encode(feats).to_device(ctranslate2.Device.cpu))
        toks = [self.tok.encode(" " + c.strip()) for c in cands]
        start = self.tok.sot_sequence + [self.tok.no_timestamps]
        res = []
        for k in range(0, len(toks), 24):
            part = toks[k:k + 24]
            batch = ctranslate2.StorageView.from_array(np.ascontiguousarray(np.repeat(enc, len(part), 0)))
            res += self.m.model.align(batch, start, part, [n // 2] * len(part))
        out = [(float(np.mean(np.log(np.clip(np.array(r.text_token_probs), 1e-9, 1)))), c)
               for c, r in zip(cands, res)]
        return sorted(out, reverse=True)


_closed = {}


def second_chance(model, name, audio, text, confidence):
    """La frase da usare e il perche' (None = resta quella sentita)."""
    if confidence >= SURE or name not in TUNED or getattr(model.model, "device", "") != "cuda":
        return text, None
    top_min, margin = TUNED[name]
    try:
        c = _closed.get(id(model)) or _closed.setdefault(id(model), Closed(model))
        ranked = c.score(audio, with_numbers(BASE, text))
    except Exception as e:                       # mai bloccare Echo per questo
        return text, f"second chance failed: {e!r}"
    (top, phrase), (sec, _) = ranked[0], ranked[1]
    why = f"closest '{phrase}' {top:.2f}, next {sec:.2f}"
    if top >= top_min and top - sec >= margin:
        return phrase, why
    return text, why + " (kept)"
