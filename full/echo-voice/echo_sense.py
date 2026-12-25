"""Echo capisce il senso della frase, non solo le parole chiave (19/12/2026).

Un piccolo modello di frasi (all-MiniLM-L6-v2, ONNX, ~23 MB, sulla CPU in pochi millisecondi) trasforma ogni
frase in un vettore; frasi che vogliono dire la stessa cosa hanno vettori vicini. Gli esempi di ogni comando
(le frasi di COMMANDS piu' quelli in echo_sense_examples.py) vengono trasformati una volta all'avvio; poi una
frase sentita va al comando con gli esempi piu' vicini. Ci sono anche esempi di frasi che NON sono comandi,
cosi' una frase qualsiasi (o un falso "Hey Echo") resta "unknown".

E' solo un aiuto alle parole chiave (vedi decide()): i comandi che agiscono subito sul PC (spegnere, sospendere,
scrivere, premere tasti...) non passano mai da qui. Se il modello non c'e', Echo funziona come prima.
Modello: models/intent/model.onnx + tokenizer.json (o ECHO_SENSE_DIR); ECHO_SENSE=0 lo spegne.
"""
import os

# tokenizers prepara gli esempi su tutti i core (rayon): uno solo, per non pesare sul PC mentre si gioca (19/12/2026)
os.environ.setdefault("RAYON_NUM_THREADS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("OMP_NUM_THREADS", "1")
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR = os.environ.get("ECHO_SENSE_DIR") or os.path.join(HERE, "models", "intent")
NONE = "_none"

_lock = threading.Lock()
_state = {"model": None, "tok": None, "names": None, "vecs": None, "texts": None, "failed": False}


# dove scaricarlo se manca (installazioni nuove e aggiornate): ogni file controllato con il suo SHA-256
FILES = {
    "model.onnx": ("https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/main/onnx/model_quint8_avx2.onnx",
                   "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21"),
    "tokenizer.json": ("https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/main/tokenizer.json",
                       "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037"),
}


def download():
    """Scarica il modello (~23 MB) da Hugging Face se manca. True se adesso c'e'. Non solleva mai errori."""
    import hashlib
    import urllib.request
    try:
        os.makedirs(MODEL_DIR, exist_ok=True)
        for name, (url, sha) in FILES.items():
            path = os.path.join(MODEL_DIR, name)
            if os.path.isfile(path):
                continue
            tmp = path + ".part"
            with urllib.request.urlopen(url, timeout=30) as r, open(tmp, "wb") as f:
                h = hashlib.sha256()
                while chunk := r.read(1 << 16):
                    h.update(chunk)
                    f.write(chunk)
            if h.hexdigest() != sha:
                os.remove(tmp)
                _state["error"] = f"{name}: wrong checksum"
                return False
            os.replace(tmp, path)
        return True
    except Exception as e:
        _state["error"] = f"download: {e}"
        return False


def available():
    return (os.environ.get("ECHO_SENSE", "1") != "0"
            and os.path.isfile(os.path.join(MODEL_DIR, "model.onnx"))
            and os.path.isfile(os.path.join(MODEL_DIR, "tokenizer.json")))


def _load():
    import numpy as np  # noqa: F401  (solo per controllare che ci sia)
    import onnxruntime as ort
    from tokenizers import Tokenizer
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1          # una frase alla volta: un solo thread basta e non pesa sul PC
    opts.inter_op_num_threads = 1
    opts.log_severity_level = 3
    model = ort.InferenceSession(os.path.join(MODEL_DIR, "model.onnx"), opts, providers=["CPUExecutionProvider"])
    tok = Tokenizer.from_file(os.path.join(MODEL_DIR, "tokenizer.json"))
    tok.enable_truncation(64)
    tok.enable_padding(pad_id=0, pad_token="[PAD]")
    return model, tok


def embed(texts):
    """Vettori normalizzati (n x 384)."""
    import numpy as np
    model, tok = _state["model"], _state["tok"]
    out = []
    for i in range(0, len(texts), 64):
        enc = tok.encode_batch(list(texts[i:i + 64]))
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if any(x.name == "token_type_ids" for x in model.get_inputs()):
            feed["token_type_ids"] = np.zeros_like(ids)
        hidden = model.run(None, feed)[0]
        m = mask[:, :, None].astype(np.float32)
        v = (hidden * m).sum(1) / np.maximum(m.sum(1), 1e-9)
        out.append(v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9))
    return np.concatenate(out) if out else np.zeros((0, 384), dtype=np.float32)


def _clean_phrase(p):
    return " ".join(w.partition("*")[0] for w in p.split())


def prepare(commands, examples, not_commands, skip=()):
    """Carica il modello e trasforma gli esempi. commands = COMMANDS di echo_voice (frasi con i pesi)."""
    with _lock:
        if _state["vecs"] is not None or _state["failed"] or not available():
            return _state["vecs"] is not None
        t0 = time.time()
        try:
            _state["model"], _state["tok"] = _load()
            names, texts = [], []
            for name, plist in commands.items():
                if name in skip:
                    continue
                for p in list(dict.fromkeys(_clean_phrase(p) for p in plist)) + list(examples.get(name, ())):
                    if len(p.split()) >= 1:
                        names.append(name)
                        texts.append(p)
            for name, plist in examples.items():
                if name not in commands and name not in skip:
                    names += [name] * len(plist)
                    texts += list(plist)
            names += [NONE] * len(not_commands)
            texts += list(not_commands)
            _state["vecs"] = embed(texts)
            _state["names"], _state["texts"] = names, texts
            _state["prep_s"] = time.time() - t0
            return True
        except Exception as e:                 # niente modello o libreria: si resta alle parole chiave
            _state["failed"] = True
            _state["error"] = repr(e)
            return False


def ranking(text, k=3):
    """[(comando, somiglianza, esempio piu' vicino)] in ordine, un comando una volta sola; [] se non pronto."""
    if _state["vecs"] is None:
        return []
    import numpy as np
    sims = _state["vecs"] @ embed([text])[0]
    best = {}
    for i in np.argsort(-sims)[:60]:
        name = _state["names"][i]
        if name not in best:
            best[name] = (float(sims[i]), _state["texts"][i])
        if len(best) >= k:
            break
    return [(n, s, t) for n, (s, t) in best.items()]


# ---------------------------------------------------------------------------------------------------------------
# Come si combina con le parole chiave (tarato sul banco del 19/12/2026)
KW_SURE = 9.0            # parole chiave da 9 in su: vincono, salvo un senso chiarissimo e diverso (OVERRIDE)
OVERRIDE = (0.85, 0.10)  # ... cioe' somiglianza >= 0.85 e almeno 0.10 sopra il comando delle parole chiave
TAKE = (0.65, 0.02)      # parole chiave incerte: vince il senso se >= 0.65 e stacca il secondo di 0.02
NONE_AT = 0.50           # l'esempio piu' vicino e' una frase "non comando": unknown
WEAK_KW = (7.0, 0.50)    # parole chiave deboli (< 7) che il senso non conferma (< 0.50): unknown
CAREFUL_AT = 0.78        # comandi che fanno qualcosa di difficile da disfare: dal senso solo se molto sicuro
CAREFUL = {"lock", "dc_leave", "dc_deafen", "obs_rec_stop", "close_app", "alarm_cancel", "timer_cancel",
           "reminder_cancel", "cal_cancel", "clear_notes", "desktop", "win_min_except", "mute", "shut_up",
           "quiet_on", "private_off", "night_on", "dnd_on"}
# coppie acceso/spento: il modello le confonde ("turn on" ~ "turn off"), decidono le parole chiave
PAIRS = [{"dnd_on", "dnd_off"}, {"night_on", "night_off"}, {"quiet_on", "quiet_off"}, {"private_on", "private_off"},
         {"mute", "unmute"}, {"vol_up", "vol_down"}, {"obs_rec_start", "obs_rec_stop"}, {"music_play", "music_pause"}]

# comandi con numeri, nomi o testo libero: il senso dice poco ("what's 125 divided by 5", "remind me to call Marco"),
# quindi le parole chiave non vengono scartate perche' il senso non le conferma
PARAM = {"math", "convert", "geo_capital", "geo_reverse", "geo_continent", "geo_currency", "geo_fact", "reminder",
         "cal_add", "alarm", "timer", "world_time", "time_until", "steam_game", "win_switch", "close_app", "vol_set",
         "brightness", "random_number", "open_app", "type_text", "press_key"}
GARBAGE = (0.50, 0.60)   # parole chiave non sicure: scartate se il senso del loro comando < 0.50 e nessun comando >= 0.60
GARBAGE_SURE = (0.30, 0.60)  # parole chiave sicure (>= 9): scartate solo se il loro senso < 0.30 e nessun comando >= 0.60

_last = {"text": None, "res": None}


def _pair(a, b):
    return any(a in p and b in p for p in PAIRS)


def decide(text, kw, kw_score, keyword_only=()):
    """(comando, fonte, sicurezza 0-10). fonte: "keywords", "sense" o "none" (frase non comando)."""
    if _last["text"] == (text, kw, kw_score):
        return _last["res"]
    res = _decide(text, kw, kw_score, keyword_only)
    _last["text"], _last["res"] = (text, kw, kw_score), res
    return res


def _decide(text, kw, kw_score, keyword_only):
    if _state["vecs"] is None or not text.strip():
        return kw, "keywords", kw_score
    try:
        r = ranking(text, 6)
    except Exception:
        return kw, "keywords", kw_score
    if not r:
        return kw, "keywords", kw_score
    s1n, s1, _ = r[0]
    s2 = r[1][1] if len(r) > 1 else 0.0
    kw_sim = next((s for n, s, _ in r if n == kw), 0.0)

    s_cmd = next((s for n, s, _ in r if n != NONE), 0.0)        # il comando piu' vicino
    if kw in keyword_only:
        # mai dal senso; ma con parole chiave deboli (< 7) non si agisce: spesso e' un pezzo di discorso
        # ("That's crazy" -> wrong, "That was so close" -> wrong)
        if kw not in ("unknown", "robot_hint") and kw_score < WEAK_KW[0]:
            return "unknown", "none", 0.0
        return kw, "keywords", kw_score
    if kw not in ("unknown", "robot_hint") and kw not in PARAM and s1n != kw:
        lim = GARBAGE_SURE if kw_score >= KW_SURE else GARBAGE
        if kw_sim < lim[0] and s_cmd < lim[1]:
            # parole chiave per caso in un discorso
            return "unknown", "none", 0.0

    def ok(name, sim):
        return name not in keyword_only and (name not in CAREFUL or sim >= CAREFUL_AT)

    if kw_score >= KW_SURE:
        if s1n == NONE and s1 >= 0.90 and kw_sim < 0.60:
            return "unknown", "none", 0.0      # quasi uguale a una frase qualsiasi gia' vista ("I'll call you back later")
        if (s1n not in (kw, NONE) and s1 >= OVERRIDE[0] and s1 - kw_sim >= OVERRIDE[1]
                and not _pair(s1n, kw) and ok(s1n, s1)):
            return s1n, "sense", 9.0
        return kw, "keywords", kw_score
    if s1n == NONE:
        if s1 >= NONE_AT or kw == "unknown":
            return "unknown", "none", 0.0
        return kw, "keywords", kw_score
    if s1 >= TAKE[0] and s1 - s2 >= TAKE[1] and ok(s1n, s1) and not (_pair(s1n, kw) and kw_score >= 7):
        return s1n, "sense", (9.0 if s1 >= 0.75 else 8.0)
    if kw not in ("unknown", "robot_hint") and kw_score < WEAK_KW[0] and kw_sim < WEAK_KW[1]:
        return "unknown", "none", 0.0
    return kw, "keywords", kw_score
