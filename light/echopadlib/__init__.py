"""
EchoPad - pannello di controllo del PC da un altro dispositivo in rete
(pensato per l'Echo Show 5 con LineageOS, schermo 960x480).

Avvio:   python3 echopad.py
Poi apri sull'Echo l'indirizzo che viene stampato nel terminale.

Per aggiungere o togliere pulsanti modifica il dizionario APPS qui sotto
e riavvia il programma: la pagina si aggiorna da sola.
"""
# Il pacchetto (01/12/2026): prima era tutto in echopad.py, ora un modulo per argomento.
#   config       configurazione, codice, cartelle, versione    server      porte /api, status(), main()
#   app_buttons  pulsanti delle app                            web         pagina e testi lunghi (cartella web/)
#   media        audio, lettori, posizione, testi             ytmusic     YouTube Music (userscript)
#   icons        icone delle app                               discord     chiamate Discord
#   sensors      temperature                                   viz         musica intorno al centro
#   obs          OBS                                           tabs        accensione delle schede
#   notifications  notifiche                                   assistant   comandi a Echo (modalita', orologio)
#   weather      meteo                                         settings    impostazioni
#   speech       voce di Echo sul dispositivo                  info_tab    scheda Info, dispositivi collegati
#   android      aggiornamenti dell'app Android                recordings  registrazioni
#   procs        chi usa la CPU                                games       giochi e tempo di gioco
#   pc           scheda PC                                     routines    routine
#   night_mode   Echo di notte                                 windowing   finestre (X11 e Wayland)
#   pairing      collegare un dispositivo (QR)                 updates     aggiornamenti di EchoPad
#   demo         EchoPad virtuale                              winsys      Windows: sistema (ctypes)
#   winmedia     Windows: lettori e notifiche (winrt)          control     pagina di EchoPad Control
#   echo_service il servizio di Echo (systemd, o EchoPad su Windows)
#   mornye       Mornye nella scheda Music (coda, playlist, casuale, ripeti)
#   adbdev       ADB verso il dispositivo dell'Echo: cavo USB se c'e', altrimenti la rete
