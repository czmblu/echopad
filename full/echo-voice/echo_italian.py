"""echo_italian.py - comandi detti in italiano (18/12/2026).

Echo ragiona in inglese (parole chiave) e risponde in inglese. Se la frase sentita in inglese non e' un comando
sicuro, la si riascolta come italiano (Whisper con language="it") e qui si traducono le parole dei comandi.
Non e' un traduttore: basta che le parole chiave arrivino giuste al riconoscimento dei comandi.
Le frasi lunghe stanno prima delle corte; le parole vengono confrontate senza accenti.
"""
import re
import unicodedata

PAIRS = r"""
che ore sono|what time is it
che ora e|what time is it
che giorno e oggi|what day is it
che giorno e|what day is it
che data e|what's the date
che tempo fa domani|what's the weather tomorrow
che tempo fara domani|what's the weather tomorrow
che tempo fa|what's the weather
domani piove|will it rain tomorrow
piovera domani|will it rain tomorrow
piovera|will it rain
piove|will it rain
temperatura fuori|temperature outside
a che ora tramonta il sole|when is sunset
tramonto|sunset
metti una sveglia|set an alarm
imposta una sveglia|set an alarm
punta una sveglia|set an alarm
sveglia forte|loud alarm
che sveglie ho|what alarms do i have
quali sveglie ho|what alarms do i have
annulla la sveglia|cancel the alarm
cancella la sveglia|cancel the alarm
metti un timer|set a timer
imposta un timer|set a timer
timer di|timer for
quanto manca|how long is left
annulla il timer|cancel the timer
cancella il timer|cancel the timer
ferma il timer|cancel the timer
quali promemoria ho|what are my reminders
cosa ho in programma oggi|what's on today
cosa ho in programma domani|what's on tomorrow
cosa ho oggi|what's on today
cosa ho domani|what's on tomorrow
cosa c e dopo|what's next
metti un po di musica|play some music
metti della musica|play some music
metti la musica|play music
fai partire la musica|play music
riprendi la musica|start music
metti in pausa la musica|pause the music
metti in pausa|pause
ferma la musica|pause the music
canzone successiva|next song
prossima canzone|next song
salta la canzone|next song
canzone precedente|previous song
canzone di prima|previous song
ricomincia la canzone|restart the song
riavvia la canzone|restart the song
che canzone e|what's playing
cosa sta suonando|what's playing
playlist a caso|random playlist
casuale|shuffle
ripeti|repeat
alza il volume|volume up
abbassa il volume|volume down
volume al|set the volume to
metti il volume al|set the volume to
quant e il volume|what's the volume
togli il muto|unmute
muto|mute
silenzia discord|mute discord
silenzia|mute
disattiva l audio di discord|deafen
esci dalla chiamata|leave the call
inizia a registrare|start recording
avvia la registrazione|start recording
registra|start recording
ferma la registrazione|stop recording
stop registrazione|stop recording
metti in pausa la registrazione|pause the recording
salva la clip|clip that
fai una clip|clip that
clippa|clip that
salva gli ultimi cinque minuti|save the last five minutes
salva gli ultimi 5 minuti|save the last five minutes
avvia il replay buffer|start the replay buffer
ferma il replay buffer|stop the replay buffer
apri|open
chiudi|close
avvia|launch
lancia il gioco|launch
lancia|launch
gioca a|play
temperatura della cpu|cpu temperature
temperatura del processore|cpu temperature
quanto e calda la cpu|cpu temperature
quanto e caldo il processore|cpu temperature
temperatura della scheda video|gpu temperature
temperatura della gpu|gpu temperature
quanto e calda la gpu|gpu temperature
quanto e calda la scheda video|gpu temperature
temperature|temperatures
uso della cpu|cpu usage
uso della gpu|gpu usage
quanta ram|how much ram
spazio sul disco|disk space
batteria delle cuffie|headphones battery
batteria del mouse|mouse battery
batteria|battery
fai uno screenshot|take a screenshot
screenshot|take a screenshot
blocca lo schermo|lock the screen
blocca il pc|lock the screen
spegni il pc tra|shut down in
spegni il computer tra|shut down in
spegniti tra|shut down in
annulla lo spegnimento|cancel the shutdown
spegni il pc|shut down the pc
spegni il computer|shut down the pc
riavvia il pc|restart the pc
riavvia il computer|restart the pc
metti il pc in sospensione|put the pc to sleep
metti il computer in sospensione|put the pc to sleep
sospendi il pc|put the pc to sleep
quando ti spegni|when will you shut down
luminosita|brightness
piu luminoso|brighter
piu scuro|darker
non disturbare|do not disturb
modalita privata|private mode
modalita notte|night mode
modalita silenziosa|quiet mode
modalita normale|normal mode
modalita giorno|day mode
disattiva la modalita|turn off mode
ingrandisci la finestra|maximize the window
riduci a icona la finestra|minimize the window
riduci tutto a icona|minimize everything
riduci tutto|minimize everything
mostra il desktop|show the desktop
mostrami il desktop|show the desktop
chiudi la finestra|close this window
passa a|switch to
raccontami una barzelletta|tell me a joke
dimmi una barzelletta|tell me a joke
lancia una moneta|flip a coin
testa o croce|flip a coin
tira un dado|roll a dice
dammi un resoconto|report
fammi un resoconto|report
resoconto|report
gioco a caso|play a random game
un gioco a caso|play a random game
come stai|how are you
buongiorno|good morning
buonanotte|good night
ciao|hello
grazie|thank you
chi sei|who are you
cosa sai fare|what can you say
lascia stare|never mind
non importa|never mind
hai sbagliato|wrong
sbagliato|wrong
riprova|try again
ripetilo|repeat that
per cento|percent
percento|percent
quanto fa|what's
per|times
diviso|divided by
piu|plus
meno|minus
tra un ora|in one hour
tra mezz ora|in 30 minutes
un ora|one hour
minuti|minutes
minuto|minute
ore|hours
alle|at
domani|tomorrow
oggi|today
"""

NUMBERS = {"uno": "1", "una": "1", "due": "2", "tre": "3", "quattro": "4", "cinque": "5", "sei": "6", "sette": "7",
           "otto": "8", "nove": "9", "dieci": "10", "undici": "11", "dodici": "12", "quindici": "15", "venti": "20",
           "ventiquattro": "24", "trenta": "30", "quaranta": "40", "cinquanta": "50", "sessanta": "60",
           "settanta": "70", "ottanta": "80", "novanta": "90", "cento": "100", "mezza": "30", "mezzo": "30"}


def _plain(text):
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return " " + re.sub(r"[^a-z0-9:]+", " ", text).strip() + " "


_RULES = sorted(((_plain(a).strip(), b) for a, b in (l.split("|") for l in PAIRS.strip().splitlines())),
                key=lambda r: -len(r[0]))


# parole italiane che non cambiano il comando (articoli, "per favore", saluti...)
FILLER = set("""il lo la i gli le l un uno una un di del dello della dei degli delle d a al allo alla ai agli alle
da dal dalla e ed o per piacere favore echo eco ehi hey ok okay allora poi mi ti ci si me te ce che ma su sul sulla
con col in nel nella adesso ora subito grazie dai senti puoi potresti vorrei voglio fammi""".split())


def translate(text, known=None):
    """Le parole dei comandi in inglese; "" se non c'e' niente di riconoscibile.
    known (19/12/2026): parole che Echo conosce (nomi di app e giochi, parole dei comandi). Le parole rimaste in
    italiano che non sono ne' riempitivi ne' numeri ne' conosciute devono essere poche: "Apri o Bessa" diventava
    "open o bessa" ("non c'e' niente che si chiama o bessa") e una frase qualsiasi un calcolo."""
    s = _plain(text)
    s = re.sub(r"\b(\d+) e (\d+|mezza|mezzo)\b",
               lambda m: f"{m.group(1)}:{NUMBERS.get(m.group(2), m.group(2)).zfill(2)}", s)
    s = re.sub(r"\b(" + "|".join(NUMBERS) + r") e (mezza|mezzo)\b", lambda m: f"{NUMBERS[m.group(1)]}:30", s)
    hit = False
    for it, en in _RULES:
        new = re.sub(r"(?<= )" + re.escape(it) + r"(?= )", "\x00" + en.replace(" ", "\x01") + "\x00", s)
        if new != s:
            hit, s = True, new
    if not hit:
        return ""
    if known is not None:
        parts = s.split("\x00")
        covered = sum(len(p.split()) for p in parts[1::2])
        left = [w for p in parts[0::2] for w in p.split()
                if w not in FILLER and w not in NUMBERS and not w.isdigit() and not re.fullmatch(r"\d+[:.]\d+", w)
                and w not in known]
        if len(left) > covered // 3:
            return ""
    s = " ".join(NUMBERS.get(w, w) for w in s.replace("\x00", " ").split())
    return s.replace("\x01", " ").strip()
