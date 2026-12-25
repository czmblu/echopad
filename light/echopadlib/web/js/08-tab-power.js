  // ---- Accensione delle schede ----
  // Echo: avvia / ferma il servizio assistant sul PC. EchoPad: blocca il pannello (app, musica, volume),
  // perche' spegnere del tutto EchoPad spegnerebbe anche questo schermo. Le altre schede: per ora
  // solo l'interruttore, servira' quando ci saranno.
  var mods = {};
  function togglePower(t) {
    if (t.id === "security") { secPower(t); return; }          // gira nell'app, non sul PC
    var c = document.querySelector('.card[data-tab="' + t.id + '"]');
    c.classList.add("busy");
    api("/api/module/" + t.id, "POST").then(function (j) {
      if (!j.ok) { toast(j.error || "Error"); return; }
      if (t.id === "assistant" && j.modules.assistant === "activating") jStartedAt = Date.now() / 1000 + jOffset;
      renderModules(j.modules);
      var on = t.id === "assistant" ? j.modules.assistant === "activating" : j.modules[t.id];
      toast(t.label + (on ? (t.id === "assistant" ? " is starting…" : " on") : " off"));
    }).catch(function () { toast("PC unreachable"); renderModules(mods); });
  }
  function assistantOn() { return mods.assistant !== "inactive" && mods.assistant !== "failed" && mods.assistant !== "deactivating"; }
  function renderModules(m) {
    if (!m) return;
    mods = m;
    arrangePages();                               // una scheda nascosta sparisce dall'hub, una rimostrata torna
    TABS.forEach(function (t) {
      var c = document.querySelector('.card[data-tab="' + t.id + '"]');
      if (!c) return;
      var on = t.id === "assistant" ? assistantOn() : t.id === "security" ? !secOff() : m[t.id] !== false;
      c.classList.toggle("off", !on);
      c.classList.toggle("busy", t.id === "assistant" && (m.assistant === "activating" || m.assistant === "deactivating" ||
                                 (m.assistant === "active" && !assistantAlive())));
    });
    if (!assistantOn()) cardSub("assistant", m.assistant === "deactivating" ? "stopping…" : "off");
    else if (!assistantAlive()) cardSub("assistant", "starting…");
    ["pad", "notif", "music", "timers", "weather", "info", "obs", "games", "pc", "routines", "play", "recs", "agenda", "desk"].forEach(function (id) {
      var sub = document.querySelector('.card[data-tab="' + id + '"] .csub');
      if (m[id] === false) cardSub(id, "off");
      else if (sub && sub.textContent === "off") cardSub(id, "");
    });
  }
  // vivo = ha dato segni di vita negli ultimi 30 s, e dopo l'ultima accensione dall'hub
  var jStartedAt = 0;
  function assistantAlive() {
    var j = jData || {};
    return !!j.alive && (j.now || Date.now() / 1000) - j.alive < 30 && j.alive > jStartedAt;
  }

  // Reattore: doppio tocco = riposo <-> hub (in Echo torna all'hub), tocco lungo = blocca EchoPad con la password
  // (12/12/2026; prima spegneva il microfono, che ora ha il suo pulsante nella scheda Echo)
  var rg = null, lastTap = 0, HOLD_MS = 650, taps = 0, tapTimer = 0, TRIPLE_MS = 260;
  function rgEnd() {
    if (!rg) return;
    clearTimeout(rg.timer);
    reactor.classList.remove("holding");
    rg = null;
  }
  reactor.addEventListener("pointerdown", function (e) {
    rgEnd();
    rg = { x: e.clientX, y: e.clientY, t: Date.now(), held: false, moved: false };
    try { e.target.setPointerCapture(e.pointerId); } catch (err) {}
    reactor.classList.add("holding");
    rg.timer = setTimeout(function () {
      if (!rg || rg.moved) return;
      rg.held = true;
      reactor.classList.remove("holding");
      lastTap = 0; taps = 0; clearTimeout(tapTimer);
      lockNow();
    }, HOLD_MS);
  });
  reactor.addEventListener("pointermove", function (e) {
    if (!rg || rg.moved) return;
    if (Math.abs(e.clientX - rg.x) + Math.abs(e.clientY - rg.y) > 14) {
      rg.moved = true;
      clearTimeout(rg.timer);
      reactor.classList.remove("holding");
    }
  });
  reactor.addEventListener("pointerup", function () {
    if (!rg) return;
    var tap = !rg.held && !rg.moved && Date.now() - rg.t < 400;
    rgEnd();
    if (!tap) return;
    rAnim(document.getElementById("rtap"), [{ transform: "scale(1)" }, { transform: "scale(.92)", offset: .35 },
      { transform: "scale(1)" }], 280, { easing: "ease-out" });
    // doppio tocco = riposo/hub; triplo tocco (30/11/2026) = crediti. Dopo il secondo tocco si aspetta
    // un attimo (TRIPLE_MS) per vedere se ne arriva un terzo.
    if (Date.now() - lastTap >= 400) taps = 0;
    taps++;
    lastTap = Date.now();
    clearTimeout(tapTimer);
    if (taps === 2) secondTap();
    else if (taps >= 3) { taps = 0; lastTap = 0; tapsDone = Date.now(); openCredits(); }
  });
  var tapsDone = 0;
  function secondTap() {                        // soglia del tocco: non cambia con la velocita' delle animazioni
    clearTimeout(tapTimer);
    tapTimer = setTimeout(function () { taps = 0; lastTap = 0; tapsDone = Date.now(); doubleTap(); }, TRIPLE_MS);
  }
  // iPhone (12/12/2026): di un doppio tocco veloce a volte arriva solo il primo, e poi un "dblclick"
  reactor.addEventListener("dblclick", function () {
    if (taps !== 1 || Date.now() - tapsDone < 600) return;       // i due tocchi erano gia' stati contati
    taps = 2; lastTap = Date.now();
    secondTap();
  });
  function openCredits() {
    if (ui.igniting) return;
    var s = lastS || {};
    document.getElementById("crver").textContent = "Version " + (s.version || "") + (s.build ? " · build " + s.build : "");
    setMode("credits");
  }
  reactor.addEventListener("pointercancel", rgEnd);

  // 12 segmenti dell'anello (r 40, trattino 15, spazio 5,94), ognuno su un suo elemento
  var rSegs = [];
  for (var si = 0; si < 12; si++) {
    var sd = document.createElement("div");
    sd.className = "segp";
    sd.innerHTML = '<svg viewBox="0 0 100 100"><circle cx="50" cy="50" r="40" class="segs" style="transform:rotate(' +
      (si * 30 - 90) + 'deg)"/></svg>';
    document.getElementById("rsegs").appendChild(sd);
    rSegs.push(sd);
  }

  // Accensione: prima gli anelli e il nucleo sbiadiscono (0-0,3 s), poi neon (0,3-0,85 s), segmenti in
  // senso orario (0,82-1,3 s), battito con onda d'urto (1,35 s) e subito dopo le schede escono ai lati.
  // Tutto con element.animate: niente classi sul #jring, che le riscrive ringFrame().
  // Contro il microlag dell'impatto: onda e battito partono prima del cambio di schermata (che ricalcola
  // gli stili di tutta la pagina) e una volta partiti li muove la GPU anche se la pagina e' occupata.
  function rAnim(el, fr, ms, opt) {
    opt = opt || {};
    return el.animate(fr, { duration: ms, delay: opt.delay || 0, easing: opt.easing || "ease-out", fill: opt.fill || "none" });
  }
  // pagina "del momento" (19/12/2026, Settings -> Tabs, spenta di default): la mattina quella con Weather o
  // Agenda, la sera quella con Music
  function momentPage() {
    if (!cfg.momentPage) return;
    var h = new Date().getHours(), want = h >= 5 && h < 12 ? ["weather", "agenda", "timers"] : h >= 18 ? ["music"] : [];
    var vis = TABS.filter(hubVisible);
    for (var i = 0; i < want.length; i++) {
      var k = vis.findIndex(function (t) { return t.id === want[i]; });
      if (k >= 0) {
        var p = Math.floor(k / HUB_PER_PAGE);
        if (p !== hubPage) { hubPage = p; placePages(0, false); }
        return;
      }
    }
  }
  function ignite() {
    if (ui.igniting) return;
    momentPage();
    ui.igniting = true;
    var $ = function (id) { return document.getElementById(id); };
    var corew = $("jcorew"), inner = $("rinner"), base = $("rbase"), segw = $("rsegs"), halo = $("rhalo");
    var F = 300;                                     // durata della dissolvenza iniziale
    function at(ms, fn) { setTimeout(fn, aT(ms)); }
    // dissolvenza: il nucleo parte dall'opacita' che ha in quel momento (sta "respirando")
    var c0 = getComputedStyle(corew).opacity;
    corew.style.animation = "none";
    var fades = [inner, base, segw, halo].map(function (el) {
      return rAnim(el, [{ opacity: getComputedStyle(el).opacity }, { opacity: 0 }], F, { easing: "ease-in", fill: "forwards" });
    });
    fades.push(rAnim(corew, [{ opacity: c0 }, { opacity: 0 }], F, { easing: "ease-in", fill: "forwards" }));
    var flick;
    at(F, function () {
      document.body.classList.add("waking");         // da qui niente valori "a riposo"
      inner.style.opacity = 0; base.style.opacity = 0; halo.style.opacity = 0;
      rSegs.forEach(function (s) { s.style.opacity = 0; });
      // finisce a .35, dove comincia il "respiro" normale: quando riparte non salta
      flick = rAnim(corew, [{ opacity: 0 }, { opacity: .8, offset: .12 }, { opacity: .05, offset: .22 }, { opacity: .6, offset: .4 },
        { opacity: .1, offset: .5 }, { opacity: .55, offset: .8 }, { opacity: .35 }], 700, { easing: "linear", fill: "forwards" });
      fades.forEach(function (a) { a.cancel(); });
    });
    at(F + 450, function () {
      // Halo: l'anello appare facendo due giri veloci e rallenta (gira il contenitore, la scia continua da sola)
      halo.style.opacity = "";
      rAnim(halo, [{ opacity: 0, transform: "rotate(-720deg) scale(.9)" }, { opacity: 1, offset: .25 },
        { opacity: 1, transform: "rotate(0deg) scale(1)" }], 1300, { easing: "cubic-bezier(.2,.7,.2,1)" });
    });
    at(F + 450, function () {
      reactor.classList.add("ignite");
      inner.style.opacity = "";
      rAnim(inner, [{ opacity: 0, transform: "scale(.85)" }, { opacity: 1, transform: "scale(1)" }], 300);
    });
    rSegs.forEach(function (s, i) {
      at(F + 520 + i * 40, function () {
        s.style.opacity = "";
        rAnim(s, [{ opacity: 0 }, { opacity: 1, offset: .25 }, { opacity: 1 }], 450);
      });
    });
    at(F + 1000, function () {
      base.style.opacity = "";
      rAnim(base, [{ opacity: 0 }, { opacity: 1 }], 250);
    });
    at(F + 1050, function () {
      rAnim($("rpress"), [{ transform: "scale(1)" }, { transform: "scale(1.06)", offset: .3 }, { transform: "scale(1)" }], 450);
      rAnim($("rwave"), [{ opacity: .9, transform: "scale(1)" }, { opacity: 0, transform: "scale(2.4)" }], 700,
        { easing: "cubic-bezier(.1,.6,.3,1)" });
      rAnim($("rpulse"), [{ opacity: 1, transform: "scale(.7)" }, { opacity: 0, transform: "scale(1.4)" }], 500);
    });
    at(F + 1120, function () { setMode("hub"); });
    at(F + 2000, function () {
      if (flick) flick.cancel();
      corew.style.animation = "";
      reactor.classList.remove("ignite");
      document.body.classList.remove("waking");
      ui.igniting = false;
    });
  }

  // Spegnimento (doppio tocco nell'hub, o 10 minuti senza tocchi): le schede rientrano dietro il reattore,
  // i segmenti si abbassano uno alla volta in senso antiorario, poi l'anello interno e quello esterno, e il
  // nucleo cala fino al respiro lento del riposo. Arriva esattamente ai valori del riposo (CSS m-rest),
  // quindi alla fine non c'e' nessuno scatto e niente "spegni e riaccendi".
  function powerDown() {
    if (ui.igniting) return;
    ui.igniting = true;
    var $ = function (id) { return document.getElementById(id); };
    var corew = $("jcorew"), inner = $("rinner"), base = $("rbase");
    var c0 = getComputedStyle(corew).opacity;
    setMode("rest");                                 // da qui il CSS vuole gia' i valori del riposo
    corew.style.animation = "none";
    rSegs.forEach(function (s, i) {
      rAnim(s, [{ opacity: 1 }, { opacity: .4 }], 260, { delay: 120 + (11 - i) * 35, easing: "ease-in", fill: "backwards" });
    });
    rAnim(inner, [{ opacity: 1 }, { opacity: .5 }], 400, { delay: 420, easing: "ease-in-out", fill: "backwards" });
    rAnim(base, [{ opacity: 1 }, { opacity: .55 }], 400, { delay: 500, easing: "ease-in-out", fill: "backwards" });
    rAnim($("rhalo"), [{ opacity: 1 }, { opacity: .45 }], 500, { delay: 300, easing: "ease-in-out", fill: "backwards" });
    var core = rAnim(corew, [{ opacity: c0 }, { opacity: .6, offset: .2 }, { opacity: .18 }], 950,
                     { easing: "ease-in-out", fill: "forwards" });
    setTimeout(function () {
      core.cancel();
      corew.style.animation = "";                    // riparte il respiro lento, che comincia da .18
      ui.igniting = false;
    }, aT(1000));
  }

  function doubleTap() {
    if (ui.igniting) return;
    if (ui.mode === "rest") {
      ignite();
    } else if (ui.mode === "hub") {
      powerDown();
    } else if (ui.mode === "assistant") {
      setMode("hub");
    }
  }

  // Tornare all'hub: si trascina verso destra da qualunque punto della scheda (12/12/2026; prima solo dalla linguetta a
  // sinistra, che c'e' ancora e vale anche toccandola). In Echo la linguetta e' invisibile.
  // Restano fuori le cose che si trascinano gia' di lato e l'immagine del Desktop (#dkview): li' il dito e' il mouse.
  var bk = null, bkClick = false;
  var BACK_NOT = "#barwrap, .mslide, #desk:not(.home) #dkview, #dkpull, .tmsheet, #seqr, #npop, #cpop, #alarmov, #alert, #nightclock, input, textarea, select";
  var BACK_ROWS = "#nchips, #glist, #whours";       // file che scorrono di lato: si torna all'hub solo se sono all'inizio
  function backDraw(dx) {
    var el = document.getElementById(bk.mode);
    if (bk.mode === "assistant") el.style.opacity = Math.max(0.2, 1 - dx / window.innerWidth * 1.6).toFixed(2);
    else el.style.transform = "translateX(" + dx + "px)";
  }
  function backEnd(go) {
    var b = bk;
    bk = null;
    if (!b || !b.on) return;
    var el = document.getElementById(b.mode);
    el.classList.remove("dragging");
    el.style.transform = "";
    el.style.opacity = "";
    if (go && ui.mode === b.mode) setMode("hub");
  }
  function backStart(x) {
    bk.on = true;
    bk.x = x;
    if (bk.mode !== "assistant") document.getElementById(bk.mode).classList.add("dragging");
  }
  document.addEventListener("pointerdown", function (e) {
    bkClick = false;
    if (bk) { backEnd(false); return; }                        // un secondo dito annulla
    if (e.button > 0 || ui.mode === "rest" || ui.mode === "hub" || ui.igniting) return;
    var tab = !!e.target.closest("#edge"), row = e.target.closest(BACK_ROWS);
    if (!tab && (e.target.closest(BACK_NOT) || (row && row.scrollLeft > 1))) return;
    bk = { x: e.clientX, x0: e.clientX, y0: e.clientY, id: e.pointerId, t0: Date.now(), dx: 0, max: 0, on: false, tab: tab, row: row, mode: ui.mode };
    if (tab) {
      try { document.getElementById("edge").setPointerCapture(e.pointerId); } catch (err) {}
      backStart(e.clientX);
    }
  }, true);
  document.addEventListener("pointermove", function (e) {
    if (!bk || e.pointerId !== bk.id) return;
    if (ui.mode !== bk.mode) { backEnd(false); return; }       // la scheda e' cambiata da sola (telecomando, gioco)
    if (!bk.on) {
      var dx = e.clientX - bk.x0, dy = Math.abs(e.clientY - bk.y0);
      if (bk.grab && dx < 0) bk.row.scrollLeft = -dx;          // fila presa per sbaglio: scorre lo stesso
      if (dy > 14 && dy > dx) { if (!bk.grab) bk = null; return; }
      if (dx < 14 || dx < dy * 1.2) return;
      backStart(e.clientX);
    }
    bk.dx = Math.max(0, e.clientX - bk.x);
    bk.max = Math.max(bk.max, bk.dx);
    backDraw(bk.dx);
  }, true);
  document.addEventListener("pointerup", function (e) {
    if (!bk || e.pointerId !== bk.id) return;
    if (!bk.on) { bk = null; return; }
    if (!bk.tab) { bkClick = true; setTimeout(function () { bkClick = false; }, 350); }   // il dito che ha trascinato non preme
    var fast = e.clientX - bk.x0 > 32 && Date.now() - bk.t0 < 300;       // colpetto veloce: basta poco
    backEnd(bk.tab && bk.max < 10 ? bk.mode !== "assistant"
            : bk.dx > bk.max - 30 && (fast || bk.dx > window.innerWidth * 0.14));          // riportato indietro = ci ha ripensato
  }, true);
  document.addEventListener("pointercancel", function (e) { if (bk && e.pointerId === bk.id) backEnd(false); }, true);
  document.addEventListener("click", function (e) {
    if (bkClick) { bkClick = false; e.stopPropagation(); e.preventDefault(); }
  }, true);
  document.addEventListener("dragstart", function (e) { e.preventDefault(); });             // col mouse: niente copertina "staccata"
  // Il browser non deve prendersi il gesto per scorrere: nelle file di lato quando sono all'inizio, e sul telefono dappertutto
  // (la' la pagina puo' essere girata e touch-action non basta, vedi style.css).
  function backHold(e) {
    if (!bk || bk.tab || !e.touches.length) return;
    if (bk.on) { if (e.cancelable) e.preventDefault(); return; }
    var t = e.touches[0], dx = t.clientX - bk.x0;
    if (bk.grab || (dx > 0 && dx >= Math.abs(t.clientY - bk.y0))) {
      bk.grab = !!bk.row;
      if (e.cancelable) e.preventDefault();
    }
  }
  if (/[?&]inside=/.test(location.search)) {
    document.documentElement.classList.add("inside");
    document.addEventListener("touchmove", backHold, { passive: false });
  } else {
    document.querySelectorAll(BACK_ROWS).forEach(function (row) { row.addEventListener("touchmove", backHold, { passive: false }); });
  }

  // Campanello: il riquadro delle notifiche si apre verso l'alto
  var npop = document.getElementById("npop");
  function closeBell() {
    if (!npop.classList.contains("open")) return;
    npop.classList.remove("open");
    if (ui.mode !== "notif") forgetFresh();
  }
  // un tocco apre/chiude il riquadro delle ultime notifiche; due tocchi veloci aprono la scheda Notifications
  var bellTap = 0;
  document.getElementById("bbell").addEventListener("click", function (e) {
    e.stopPropagation();
    var now = Date.now(), dbl = now - bellTap < 400;
    bellTap = dbl ? 0 : now;
    if (dbl) {
      npop.classList.remove("open");
      if (mods.notif === false) { toast("Notifications is off: hold ⏻ in the hub to turn it on"); return; }
      if (ui.mode !== "notif") setMode("notif");
      return;
    }
    if (npop.classList.contains("open")) { closeBell(); return; }
    if (typeof closeCpu === "function") closeCpu();
    npop.classList.add("open");
    markSeen();
  });
  document.getElementById("npall").addEventListener("click", function () {
    npop.classList.remove("open");
    if (mods.notif === false) { toast("Notifications are off: hold ⏻ in the hub to turn them on"); return; }
    setMode("notif");
  });

