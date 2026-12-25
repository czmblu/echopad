  // ---- Navigazione: riposo -> hub -> schede ----
  // Per aggiungere una scheda: una riga qui e un <div id="..." class="screen slide"> nella pagina.
  var TABS = [
    { id: "pad",    label: "EchoPad",       ico: "pad" },
    { id: "music",  label: "Music",         ico: "music" },
    { id: "assistant", label: "Echo",        ico: "assistant" },
    { id: "notif",  label: "Notifications", ico: "notif" },
    { id: "timers", label: "Timers",        ico: "timers" },
    { id: "weather", label: "Weather",      ico: "weather" },
    { id: "info",   label: "Info",          ico: "info" },
    { id: "obs",    label: "OBS",           ico: "rec" },
    { id: "games",  label: "Games",         ico: "game" },
    { id: "pc",     label: "PC",            ico: "pc" },
    { id: "routines", label: "Routines",    ico: "routine" },
    { id: "play",   label: "Game",          ico: "gauge" },
    { id: "recs",   label: "Recordings",    ico: "film" },
    { id: "agenda", label: "Agenda",        ico: "cal" },
    { id: "desk",   label: "Desktop",       ico: "desk" },
    { id: "security", label: "Security",    ico: "shield" }      // solo dove l'app puo' farlo: 30-security.js
  ];
  // Icone delle schede (20/11/2026, al posto delle emoji): disegni a linee nel colore del tema (currentColor),
  // in un quadrato 24x24. Le parti piene (.f) usano lo stesso colore piu' tenue.
  var TAB_ICONS = {
    shield: '<path d="M12 2.8l7.6 2.8v5.600c0 4.8-3.2 8.6-7.6 10-4.4-1.4-7.6-5.2-7.6-10V5.600z"/><circle class="f" cx="12" cy="11.400" r="2.600"/>',
    desk: '<rect x="2.6" y="4" width="18.8" height="12.4" rx="2"/><path d="M8.4 20.2h7.2M12 16.4v3.8"/>' +
          '<rect class="f" x="5.6" y="7" width="6.4" height="6.4" rx="1"/><path d="M14.4 8.4h4M14.4 11.6h3"/>',
    pad: '<rect x="3.2" y="3.2" width="7.6" height="7.6" rx="2"/><rect x="13.2" y="3.2" width="7.6" height="7.6" rx="2"/>' +
         '<rect x="3.2" y="13.2" width="7.6" height="7.6" rx="2"/><rect class="f" x="13.2" y="13.2" width="7.6" height="7.6" rx="2"/>',
    music: '<path d="M9 17.5V5.2l11-2.2v12.3"/><path d="M9 9l11-2.2"/>' +
           '<ellipse class="f" cx="6.3" cy="17.6" rx="2.8" ry="2.3"/><ellipse class="f" cx="17.3" cy="15.4" rx="2.8" ry="2.3"/>',
    assistant: '<circle cx="12" cy="12" r="9.3"/><circle cx="12" cy="12" r="6.2" stroke-dasharray="3.4 1.47" stroke-width="2.2"/>' +
            '<circle class="f" cx="12" cy="12" r="2.6"/>',
    notif: '<path d="M6 16.5v-5.2a6 6 0 0 1 12 0v5.2l1.6 2.2H4.4z"/><path d="M10 21a2.1 2.1 0 0 0 4 0"/><path d="M12 3.2v2.1"/>',
    timers: '<circle cx="12" cy="13.6" r="7.6"/><path d="M12 13.6V9.4"/><path d="M9.6 2.6h4.8M12 2.6v3.4"/><path d="M18.4 6.6l1.6-1.6"/>' +
            '<circle class="f" cx="12" cy="13.6" r="1.2"/>',
    weather: '<path d="M8.5 2.4v1.6M3.4 4.6l1.1 1.1M1.8 9.4h1.6M13.6 4.6l-1.1 1.1"/><path d="M5 12.3a4.2 4.2 0 1 1 7.3-4.6"/>' +
             '<path d="M8.3 20.4h9.2a3.9 3.9 0 0 0 .5-7.8 5.4 5.4 0 0 0-10.4 1.4 3.2 3.2 0 0 0 .7 6.4z"/>',
    rec: '<circle cx="12" cy="12" r="9"/><circle class="f" cx="12" cy="12" r="4"/>',
    game: '<path d="M7.2 8h9.6a4.4 4.4 0 0 1 4.3 3.6l.8 4.5a2.4 2.4 0 0 1-4.2 2l-2-2.4H8.3l-2 2.4a2.4 2.4 0 0 1-4.2-2l.8-4.5A4.4 4.4 0 0 1 7.2 8z"/>' +
          '<path d="M7.6 10.6v3.2M6 12.2h3.2"/><circle class="f" cx="15.4" cy="11.4" r="1"/><circle class="f" cx="17.4" cy="13.4" r="1"/>',
    pc: '<rect x="2.6" y="4" width="18.8" height="12.4" rx="2"/><path d="M8.4 20.2h7.2M12 16.4v3.8"/>',
    routine: '<path d="M4 6.5h9M4 12h7M4 17.5h5"/><path class="f" d="M15 9.5v9l6-4.5z"/>',
    cal: '<rect x="3" y="4.6" width="18" height="16" rx="2.4"/><path d="M3 9.6h18M8 2.8v3.6M16 2.8v3.6"/>' +
         '<rect class="f" x="13.2" y="13" width="4" height="4" rx=".8"/>',
    film: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 5v14M17 5v14M3 9.5h4M3 14.5h4M17 9.5h4M17 14.5h4"/>' +
          '<path class="f" d="M10.4 9.6v4.8l3.8-2.4z"/>',
    gauge: '<path d="M3.5 16.5a8.5 8.5 0 1 1 17 0"/><path d="M12 16.5l4-5.5"/><circle class="f" cx="12" cy="16.5" r="1.6"/>' +
           '<path d="M6 12.4l1.2.7M12 7.9v1.4M18 12.4l-1.2.7"/>',
    moon: '<path d="M19.5 14.6A8 8 0 0 1 9.4 4.5a8 8 0 1 0 10.1 10.1z"/>',
    sun: '<circle cx="12" cy="12" r="4.2"/><path d="M12 2.6v2.2M12 19.2v2.2M2.6 12h2.2M19.2 12h2.2M5.4 5.4l1.5 1.5M17.1 17.1l1.5 1.5M5.4 18.6l1.5-1.5M17.1 6.9l1.5-1.5"/>',
    star: '<path d="M12 3.2l2.6 5.5 6 .8-4.4 4.1 1.1 5.9L12 16.7l-5.3 2.8 1.1-5.9-4.4-4.1 6-.8z"/>',
    work: '<rect x="3" y="7.5" width="18" height="12" rx="2"/><path d="M8.5 7.5V5.4a1.6 1.6 0 0 1 1.6-1.6h3.8a1.6 1.6 0 0 1 1.6 1.6v2.1M3 13h18"/>',
    // tre barre di livello in un riquadro, come un pannello di strumenti
    info: '<rect x="3" y="3" width="18" height="18" rx="3.2"/><path d="M7.6 16.8v-3.2M12 16.8V7.2M16.4 16.8v-6"/>' +
          '<circle class="f" cx="7.6" cy="10.4" r="1.3"/><circle class="f" cx="16.4" cy="7.4" r="1.3"/>'
  };
  function tabIcon(t) {
    return '<svg class="tico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" ' +
           'stroke-linecap="round" stroke-linejoin="round">' + (TAB_ICONS[t.ico] || "") + '</svg>';
  }
  var IDLE_MS = 10 * 60 * 1000;      // nell'hub, dopo 10 minuti senza tocchi torna al riposo
  var ui = { mode: "rest", last: Date.now() };
  var jPanel = document.getElementById("assistant");
  var reactor = document.getElementById("reactor"), rglow = document.getElementById("rglow");
  var jTimer = null, ringRunning = false;

  function reactorVisible() { return ui.mode === "rest" || ui.mode === "hub" || ui.mode === "assistant"; }

  function setMode(m) {
    if (m !== "hub") hubMoveEnd();
    var prev = ui.mode;
    if (m === prev) return;
    sendNav(m);
    document.body.classList.remove("m-" + prev);
    document.body.classList.add("m-" + m);
    ui.mode = m;
    TABS.concat([{ id: "settings" }, { id: "credits" }]).forEach(function (t) {
      var el = document.getElementById(t.id);
      el.classList.toggle("open", t.id === m);
      el.classList.remove("dragging");
      el.style.transform = "";
      el.style.opacity = "";
    });
    // le schede escono da dietro il reattore una dopo l'altra, a sinistra e a destra insieme
    document.querySelectorAll(".card").forEach(function (c) {
      var d = (m === "hub" ? (+c.dataset.row || 0) * 0.07 : 0) + "s";
      c.style.transitionDelay = d + ", " + d;
    });
    // durante lo spostamento il reattore non si ridisegna dentro (niente scatti sull'Echo)
    document.body.classList.add("moving");
    clearTimeout(ui.movingTimer);
    ui.movingTimer = setTimeout(function () {
      document.body.classList.remove("moving");
      updateCenter();
    }, aT(900));
    closeBell();
    if (m === "notif") markSeen();
    else if (prev === "notif") forgetFresh();
    if (m === "timers") { renderClock(); pollAssistant(); }
    else closeSheets();
    if (m === "weather") loadWeather();
    if (m === "info") loadInfo();
    if (m === "obs") loadObs();
    if (m === "games") loadGames();
    if (m === "pc") loadPc();
    if (m === "routines") loadRoutines();
    if (m === "play") loadPlay();
    if (m === "recs") loadRecs();
    if (m === "security") secEnter();
    if (m === "desk") deskEnter();
    else if (prev === "desk") deskLeave();
    if (m === "agenda") { renderAgenda(true); pollAssistant(); }
    if (m !== "play") playAuto = false;
    if (m === "music") { mus.line = -1; poll(); }
    if (m === "settings") loadSettings();
    placeReactor();
    assistantTimers();
    startRing();
  }

  // posizione del reattore: al centro a riposo, altrimenti dove sta nella schermata di Echo.
  // Il reattore e' disegnato a grandezza "riposo" e rimpicciolito per entrare nel posto di Echo.
  function slotBox() {
    var el = document.getElementById("jslot"), x = 0, y = 0, n = el;
    while (n && n !== document.body) { x += n.offsetLeft; y += n.offsetTop; n = n.offsetParent; }
    return { x: x, y: y, w: el.offsetWidth };
  }
  // nell'hub il reattore resta al centro dello spazio sopra la barra, un po' piu' piccolo
  var HUB_K = 0.84;
  function hubCenter() {
    var hub = document.getElementById("hub");
    return { x: hub.clientWidth / 2, y: hub.clientHeight / 2, r: reactor.offsetWidth * HUB_K / 2 };
  }
  function placeReactor() {
    var s = slotBox(), rw = reactor.offsetWidth, x, y, k;
    if (ui.mode === "rest") {
      k = 1;
      x = (window.innerWidth - rw) / 2;
      y = (window.innerHeight - rw) / 2;
    } else if (ui.mode === "hub" || ui.mode === "settings") {
      var c = hubCenter();
      k = HUB_K;
      x = c.x - rw / 2;
      y = c.y - rw / 2;
    } else {
      k = s.w / rw;
      x = s.x + (s.w - rw) / 2;
      y = s.y + (s.w - rw) / 2;
    }
    var t = "translate(" + x.toFixed(1) + "px," + y.toFixed(1) + "px) scale(" + k.toFixed(4) + ")";
    reactor.style.transform = t;
    rglow.style.transform = t;
  }

