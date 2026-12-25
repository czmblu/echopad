"""EchoPad: viz (diviso da echopad.py l'01/12/2026)."""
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

from . import app_buttons, config, media, sensors, settings


# ---------------------------------------------------------------------------
# Visualizzatore della musica intorno al centro (24/11/2026)
# Il PC ascolta il suo audio in uscita (monitor dell'uscita predefinita) con parec, calcola 48 bande
# (FFT in Python puro su audio a 11 kHz: ~0,5 ms a fotogramma) e il battito, e li manda alle pagine aperte
# con Server-Sent Events (/api/viz). Cattura solo se qualcuno guarda e la musica suona.
# ---------------------------------------------------------------------------
VIZ_RATE, VIZ_N, VIZ_FPS, VIZ_BANDS = 11025, 512, 30, 48


VIZ_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"   # valori 0-63


# solo per le prove: un'altra sorgente audio, e niente controllo "la musica suona"
VIZ_SOURCE = os.environ.get("ECHOPAD_VIZ_SOURCE", "@DEFAULT_MONITOR@")


VIZ_ALWAYS = os.environ.get("ECHOPAD_VIZ_ALWAYS") == "1"


_viz = {"clients": 0, "frame": None, "seq": 0}


_viz_cond = threading.Condition()


def _viz_tables():
    import math
    bits = VIZ_N.bit_length() - 1
    rev = [int(format(i, f"0{bits}b")[::-1], 2) for i in range(VIZ_N)]
    tw = [(math.cos(-2 * math.pi * k / VIZ_N), math.sin(-2 * math.pi * k / VIZ_N)) for k in range(VIZ_N // 2)]
    win = [0.5 - 0.5 * math.cos(2 * math.pi * i / (VIZ_N - 1)) for i in range(VIZ_N)]
    # bande a scala logaritmica da 45 Hz a 5 kHz (come le sente l'orecchio)
    hz = VIZ_RATE / VIZ_N
    edges = [45 * (5000 / 45) ** (i / VIZ_BANDS) for i in range(VIZ_BANDS + 1)]
    bands = []
    for i in range(VIZ_BANDS):
        a = max(1, int(edges[i] / hz))
        bands.append((a, max(a + 1, int(edges[i + 1] / hz))))
    return rev, tw, win, bands


def _viz_fft(x, rev, tw, win):
    n = VIZ_N
    re = [x[rev[i]] * win[rev[i]] for i in range(n)]
    im = [0.0] * n
    size = 2
    while size <= n:
        half, step = size // 2, n // size
        for start in range(0, n, size):
            k = 0
            for j in range(start, start + half):
                wr, wi = tw[k]
                k += step
                m = j + half
                tr = re[m] * wr - im[m] * wi
                ti = re[m] * wi + im[m] * wr
                re[m] = re[j] - tr
                im[m] = im[j] - ti
                re[j] += tr
                im[j] += ti
        size *= 2
    return [re[i] * re[i] + im[i] * im[i] for i in range(n // 2)]


def _viz_music_on():
    if VIZ_ALWAYS:
        return True
    try:
        return media.media_status().get("status") == "playing"
    except Exception:
        return False


def _viz_publish(frame):
    with _viz_cond:
        _viz["frame"] = frame
        _viz["seq"] += 1
        _viz_cond.notify_all()


KICK_BANDS = 10      # le prime 10 bande (45-~120 Hz): dove sta la cassa


class BeatTracker:
    """Battito e tempo (BPM), un valore per fotogramma.
    Tempo (07/12/2026): autocorrelazione degli "attacchi" (quanto sale lo spettro da un fotogramma all'altro) negli
    ultimi 10 s, fra 75 e 185 BPM, con una preferenza per i tempi intorno a 120 e interpolazione fra due fotogrammi;
    dal 10/12/2026 conta anche la ripetizione a una battuta (4 battiti) e la griglia e' confrontata in modo giusto
    fra tempi lenti e veloci (_grid_fair).
    Battiti agganciati al tempo (07/12/2026, sera): prima l'impulso partiva su ogni colpo forte di bassi, quindi
    anche sulle note di un basso sincopato, e saltava le casse deboli. Ora, se il tempo e' chiaro, si cerca la fase
    della griglia dei battiti (dove cadono gli attacchi dei bassi negli ultimi 4 s) e si pulsa solo sui battiti
    previsti: con un ritmo netto subito, con uno meno netto solo se nella finestra del battito arriva davvero un
    attacco. I colpi fuori griglia non pulsano. Senza tempo (o griglia) si pulsa sugli attacchi forti della cassa.
    Su canzoni di prova (basso sincopato, casse che mancano, cassa debole) precisione e richiamo da ~65% a ~90%;
    la salita dei bassi e' lineare (in dB una nota di basso che parte dal silenzio "sale" quanto una cassa)."""
    MIN_BPM, MAX_BPM, SECONDS = 75, 185, 10
    LEAD = 0.13          # s: si pulsa prima del battito previsto (cattura, analisi, rete e schermo arrivano dopo);
    #                      il valore vero e' Settings -> Center -> BEAT TIMING (beatSync, in ms)
    # quanto la griglia deve spiccare: per i battiti confermati / per quelli previsti. STRONG da 2,1 a 1,5
    # (11/12/2026): con griglie poco nette il centro aspettava il colpo e pulsava in ritardo; su 16 brani veri
    # impulsi a tempo dal 63% al 65% (Bad Romance dal 12% al 43%), nessun brano peggiorato in modo serio
    LOCK, STRONG = 1.5, 1.5
    GRID_POW, GRID_NEAR = 1, 0.6   # tempi quasi probabili quanto il primo: vince la griglia piu' netta

    def __init__(self, fps=30):
        self.fps = fps
        self.bass_avg, self.last, self.bpm = 0.0, 0.0, 0.0
        self.env, self.lenv, self.n, self.cand, self.hits = [], [], 0, (0.0, 0), []
        self.lags = range(max(2, int(60 * fps / self.MAX_BPM)), int(60 * fps / self.MIN_BPM) + 2)
        self.lead = self.LEAD
        self.next, self.lock, self.miss = 0.0, 0.0, 0        # prossimo battito previsto, nettezza della griglia
        self.window, self.strength = 0.0, 4.0                # finestra di un battito da confermare, forza tipica
        self.o_avg, self.o_dev, self.o_prev, self.onset_t = 0.0, 1.0, 0.0, 0.0
        self.kick_t = 0.0
        self.loud_t = -9.0                                   # ultima volta che la musica non era quasi muta

    def tempo(self):
        e = self.env
        if len(e) < self.fps * 4:
            return 0.0
        m = sum(e) / len(e)
        e = [v - m for v in e]
        n = len(e)
        ac0 = sum(v * v for v in e) or 1e-12
        ac = {lag: (sum(e[i] * e[i + lag] for i in range(n - lag)) / ac0 if lag < n else 0.0)
              for lag in range(self.lags.start - 1, 4 * self.lags.stop + 4)}

        def at(x):                                       # autocorrelazione fra due fotogrammi
            i = int(math.floor(x))
            f = x - i
            return ac.get(i, 0.0) * (1 - f) + ac.get(i + 1, 0.0) * f
        found = []
        for lag in self.lags:
            bpm = 60 * self.fps / lag
            if not self.MIN_BPM <= bpm <= self.MAX_BPM or ac[lag] < ac[lag - 1] or ac[lag] < ac[lag + 1]:
                continue
            if ac[lag] < 0.12:
                continue
            a, b, c = ac[lag - 1], ac[lag], ac[lag + 1]
            d = a - 2 * b + c
            shift = 0.5 * (a - c) / d if d else 0.0      # picco fra due fotogrammi (parabola)
            L = lag + max(-0.5, min(0.5, shift))
            # un tempo vero si ripete anche a due battiti di distanza (cosi' vince sui ritmi sincopati, 3:4) e a
            # quattro (una battuta: 10/12/2026, contro gli scambi 3:2 come 128 letto 85)
            rep = 0.5 * max(0.0, at(2 * L)) + 0.5 * max(0.0, at(4 * L))
            w = (ac[lag] + rep) * math.exp(-0.5 * (math.log2(bpm / 120) / 0.9) ** 2)
            found.append((w, 60 * self.fps / L))
        if not found:
            return 0.0
        found.sort(reverse=True)
        # fra i due o tre tempi piu' probabili vince quello con la griglia piu' netta (dove cadono le casse),
        # confrontata in modo giusto fra tempi diversi (_grid_fair)
        top = found[0][0]
        best = max(found[:3], key=lambda c: c[0] * (self._grid_fair(c[1]) ** self.GRID_POW if c[0] > top * self.GRID_NEAR else 0))
        return best[1]

    def _grid_fair(self, bpm):
        """Nettezza della griglia confrontabile fra tempi diversi (10/12/2026). Anche con puro rumore una griglia
        lenta spicca di piu' (piu' posizioni fra cui scegliere, meno battiti da mediare: ~2,4 a 75 BPM, ~1,5 a 185),
        cosi' fra 128 e 85 BPM vinceva spesso 85. Si divide per quello che darebbe il rumore e si riporta alla scala
        di 120 BPM. Serve solo a scegliere il tempo: le soglie LOCK/STRONG usano la nettezza normale.
        Su 30 brani veri (BPM verificati) il tempo giusto (anche meta'/doppio) passa dall'84% al 90% del tempo."""
        lock = self._grid(bpm)[1]
        period = 60 * self.fps / bpm
        return lock * (0.93 + 0.061 * 15) / (0.93 + 0.061 * period)

    def _octave(self, bpm):
        """Meta' o doppio? Decidono i colpi dei bassi davvero sentiti: se ne arrivano circa il doppio (o la meta')
        del tempo trovato, il tempo e' quello dei colpi (es. un brano a 174 letto come 87, o uno a 80 con i
        charleston in levare letto come 160)."""
        if not bpm or len(self.hits) < 5:
            return bpm
        seen = (len(self.hits) - 1) * 60 / max(1e-3, self.hits[-1] - self.hits[0])
        if seen > bpm * 1.5 and bpm * 2 <= self.MAX_BPM * 1.05:
            return bpm * 2
        if seen < bpm * 0.66 and bpm / 2 >= self.MIN_BPM * 0.95:
            return bpm / 2
        return bpm

    def _grid(self, bpm):
        """Griglia dei battiti a quel tempo: fra tutte le posizioni possibili dell'ultimo battito, quella dove negli
        ultimi 4 s cadono piu' attacchi dei bassi. Restituisce (fotogrammi dall'ultimo battito, quanto spicca)."""
        period = 60 * self.fps / bpm                      # fotogrammi per battito (con la virgola)
        e, n = self.lenv, len(self.lenv)
        span = min(n, self.fps * 4)
        if span < period * 3:
            return None, 0.0
        scores = []
        for p in range(int(period) + 1):
            tot, k = 0.0, 0
            while True:
                i = n - 1 - p - int(round(k * period))
                if i < n - span:
                    break
                tot += e[i] + 0.5 * (e[i - 1] + (e[i + 1] if i + 1 < n else 0.0))
                k += 1
            scores.append(tot / max(1, k))
        best = max(range(len(scores)), key=scores.__getitem__)
        mean = sum(scores) / len(scores)
        return best, (scores[best] / mean if mean > 1e-9 else 0.0)

    def _phase(self, now):
        best, lock = self._grid(self.bpm)
        return (None, 0.0) if best is None else (now - best / self.fps, lock)

    def _force(self, z):
        return max(1, min(9, int(round(1 + (z - 1.0) / 5.0 * 8))))

    def feed(self, bass, loud, now, flux=0.0, lflux=None):
        """bass = energia dei bassi, loud = la musica non e' quasi muta, flux = quanto e' salito lo spettro da
        un fotogramma all'altro, lflux = lo stesso solo nei bassi (cassa). Restituisce (forza 0-9, bpm intero)."""
        if lflux is None:
            lflux = flux
        if loud:
            self.loud_t = now
        playing = now - self.loud_t < 0.6                    # fra due casse ci puo' essere quasi silenzio
        # colpi dei bassi come prima: servono a _octave e, senza tempo, sono loro i battiti
        gap = min(0.28, max(0.18, 0.55 * 60 / self.bpm)) if self.bpm else 0.28
        if bass > self.bass_avg * 1.6 and bass > 1e-4 and now - self.last > gap and loud:
            self.last = now
        self.bass_avg = self.bass_avg * 0.95 + bass * 0.05
        # attacco nei bassi: quanto sale rispetto al solito (z = deviazioni sopra la media dell'ultimo secondo)
        o = lflux if loud else 0.0
        z = (o - self.o_avg) / max(self.o_dev, 1e-6)
        onset = loud and o > self.o_prev and z > 1.2 and now - self.onset_t > 0.1
        if onset:
            self.onset_t = now
            if z > 2.5:                                  # solo gli attacchi forti (le casse) per meta'/doppio
                self.hits = [t for t in self.hits if now - t < self.SECONDS] + [now]
        self.o_prev = o
        self.o_avg = self.o_avg * 0.96 + o * 0.04
        self.o_dev = max(1e-3, self.o_dev * 0.96 + abs(o - self.o_avg) * 0.04)
        self.env.append(flux if loud else 0.0)
        self.lenv.append(o)
        if len(self.env) > self.fps * self.SECONDS:
            del self.env[0]
            del self.lenv[0]
        if now - self.last > 4:                          # pausa: il tempo vecchio non vale piu'
            self.bpm, self.cand, self.next, self.lock = 0.0, (0.0, 0), 0.0, 0.0
        self.n += 1
        if self.n % (self.fps // 2) == 0:                # ogni mezzo secondo
            new = self._octave(self.tempo())
            if not new:
                pass
            elif self.bpm and abs(new - self.bpm) < self.bpm * 0.08:
                self.bpm = self.bpm * 0.8 + new * 0.2
                self.cand = (0.0, 0)
            else:
                # un tempo diverso conta solo se si ripete (6 volte di fila, 3 s): un ritornello o un ritmo sincopato
                # (85 contro 112 BPM) non lo fanno saltare avanti e indietro
                cnt = self.cand[1] + 1 if self.cand[0] and abs(new - self.cand[0]) < self.cand[0] * 0.08 else 1
                self.cand = (new, cnt)
                if not self.bpm or cnt >= 6:
                    self.bpm, self.cand = new, (0.0, 0)
        # senza un tempo o una griglia chiari: gli attacchi forti della cassa (non piu' ogni colpo di bassi)
        kick = (max(1, min(9, int(round(1 + (z - 2.5) / 4.0 * 8)))) if onset and z > 2.5 and playing
                and now - self.kick_t > gap else 0)
        if kick:
            self.kick_t = now
        if not self.bpm:
            return kick, 0
        period = 60 / self.bpm
        if self.n % 3 == 0:                              # fase ogni 0,1 s
            beat, self.lock = self._phase(now)
            if beat is not None:
                pred = beat + period
                while pred < now - period * 0.25:
                    pred += period
                if not self.next:
                    self.next = pred
                else:
                    err = (pred - self.next + period / 2) % period - period / 2
                    if abs(err) < period * 0.2:
                        self.next += 0.3 * err                       # piccole correzioni, piano
                        self.miss = 0
                    else:
                        self.miss += 1                               # la griglia si e' spostata davvero
                        if self.miss >= 5:
                            self.next, self.miss = pred, 0
        force = 0
        if self.window and onset and now <= self.window:             # battito confermato da un attacco
            self.window = 0.0
            force = self._force(z)
            self.strength = self.strength * 0.7 + force * 0.3
        elif self.window and now > self.window:                     # nessun attacco: battito saltato
            self.window = 0.0
            self.strength = max(1.0, self.strength * 0.85)
        elif onset and self.next and abs(now - (self.next - period)) < period * 0.2:
            self.strength = self.strength * 0.8 + self._force(z) * 0.2   # attacco su un battito gia' pulsato
        if self.lock < self.LOCK:
            force = max(force, kick)
        if self.next and now >= self.next - self.lead:
            if self.lock >= self.STRONG and playing:                    # ritmo netto: si pulsa sul battito previsto
                force = max(force, int(round(self.strength)))
            elif self.lock >= self.LOCK and playing:                    # meno netto: solo se arriva l'attacco
                self.window = self.next + period * 0.2
            self.next += period
        return force, int(round(self.bpm))


def watch_viz():
    import array
    import math
    if not (config.WINDOWS or shutil.which("parec")):
        return
    rev, tw, win, bands = _viz_tables()
    hop = VIZ_RATE // VIZ_FPS
    zero = "A" * VIZ_BANDS + "0"
    while True:
        with _viz_cond:
            _viz_cond.wait_for(lambda: _viz["clients"] > 0, timeout=5)
            if _viz["clients"] == 0:
                continue
        if not _viz_music_on():
            _viz_publish(zero)
            time.sleep(1)
            continue
        try:
            if config.WINDOWS:           # Windows (05/12/2026): cattura WASAPI in loopback, si usa come parec
                proc = media.winvolume.Loopback(VIZ_RATE)
            else:
                proc = subprocess.Popen(["parec", "-d", VIZ_SOURCE, "--rate", str(VIZ_RATE), "--channels", "1",
                                         "--format", "s16le", "--latency-msec", "30", "--raw"],
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except (OSError, RuntimeError):
            time.sleep(10)
            continue
        buf = [0.0] * VIZ_N
        peak, checked, beats, prev_db, prev_lv = -100.0, time.monotonic(), BeatTracker(VIZ_FPS), None, None
        try:
            while True:
                data = proc.stdout.read(hop * 2)
                if not data or len(data) < hop * 2:
                    break
                buf = buf[hop:] + [v / 32768.0 for v in array.array("h", data)]
                now = time.monotonic()
                if now - checked > 2:                    # ogni 2 s: c'e' ancora qualcuno? la musica suona?
                    checked = now
                    if _viz["clients"] == 0 or not _viz_music_on():
                        break
                mags = _viz_fft(buf, rev, tw, win)
                levels = [max(mags[a:b]) for a, b in bands]
                # le note alte hanno meno energia: +12 dB progressivi verso gli acuti, se no restano vuote
                db = [10 * math.log10(v + 1e-12) + 12 * i / (VIZ_BANDS - 1) for i, v in enumerate(levels)]
                top = max(db)
                # guadagno automatico: il picco scende piano, cosi' anche la musica bassa si vede
                peak = max(top, peak - 0.15)
                # 28 dB di scala: con 45 la musica (compressa) riempiva quasi tutto e le barre sembravano uguali
                floor = peak - 28
                vals = [max(0, min(63, int((d - floor) / 28 * 63))) for d in db]
                # attacchi: quanto sale lo spettro (in dB, per il tempo) e quanto sale l'energia dei bassi (lineare,
                # per la cassa: in dB una nota di basso che parte dal silenzio "sale" quanto una cassa)
                flux = sum(max(0.0, d - p) for d, p in zip(db, prev_db)) if prev_db else 0.0
                lflux = (sum(max(0.0, v - p) for v, p in zip(levels[:KICK_BANDS], prev_lv[:KICK_BANDS]))
                         if prev_db else 0.0)
                prev_db, prev_lv = db, levels
                beats.lead = settings._ui["cfg"].get("beatSync", 130) / 1000
                force, bpm = beats.feed(sum(levels[:8]), top > peak - 20, now, flux, lflux)
                # 48 bande, la forza del battito e il tempo (BPM, vuoto se non e' chiaro)
                _viz_publish("".join(VIZ_CHARS[v] for v in vals) + str(force) + (str(bpm) if bpm else ""))
        except (OSError, ValueError):
            pass
        finally:
            proc.kill()
            proc.wait()
        _viz_publish(zero)


def watch_temps():
    """Controlla le temperature e decide gli avvisi (con isteresi)."""
    active = set()
    limits = {"cpu": app_buttons.CPU_TEMP_LIMIT, "gpu": app_buttons.GPU_TEMP_LIMIT}
    while True:
        values = {"cpu": sensors.read_cpu_temp(), "gpu": sensors.read_gpu_temp()}
        for part, value in values.items():
            if value is None:
                active.discard(part)
            elif value >= limits[part]:
                active.add(part)
            elif value <= limits[part] - app_buttons.TEMP_HYSTERESIS:
                active.discard(part)
        alerts = [f"{p.upper()} {values[p]}°C" for p in ("cpu", "gpu") if p in active]
        use = sensors.read_cpu_use()
        with sensors._temps_lock:
            sensors._temps.update(values, alerts=alerts, use=use)
            sensors._temp_hist.append((time.time(), values["cpu"], values["gpu"], use))
        time.sleep(app_buttons.TEMP_EVERY)
