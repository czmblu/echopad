  // ---- Pagine dell'hub (22/11/2026) ----
  // Le schede, nell'ordine delle impostazioni, vanno in pagine da HUB_PER_PAGE (4 per lato). Dal 30/11/2026 una
  // scheda spenta col suo ⏻ resta al suo posto, grigia, e si riaccende tenendo premuto di nuovo il ⏻; sparisce
  // (in #cardsoff) solo se la si nasconde con l'occhio in Settings -> Tabs. Si sfoglia trascinando in orizzontale;
  // il reattore e' un elemento a parte e non si muove.
  var HUB_PER_PAGE = 8, hubPage = 0, hubSig = "";
  // Senza Echo (pacchetto leggero) le schede che passano da lui non esistono proprio
  var HAS_J = true, J_TABS = ["assistant", "timers", "agenda"];
  function tabAvail(t) { return (HAS_J || J_TABS.indexOf(t.id) < 0) && (t.id !== "security" || secAvail()); }
  // nascosta (24/11/2026) = non compare nell'hub ma resta accesa (notifiche, tempo di gioco... continuano);
  // spenta = il modulo si ferma. Tutte e due si sistemano da Settings -> Tabs.
  var hiddenTabs = [];
  function tabHidden(t) { return hiddenTabs.indexOf(t.id) >= 0; }
  function hubVisible(t) { return tabAvail(t) && !tabHidden(t); }
  function setHasAssistant(v) {
    v = v !== false;
    if (v === HAS_J) return;
    HAS_J = v;
    document.body.classList.toggle("noassistant", !v);
    if (!v && sPane === "voice") sPane = "theme";
    arrangePages(true);
    if (ui.mode === "settings") renderSettings();
  }
  function arrangePages(force) {
    var vis = TABS.filter(hubVisible), sig = vis.map(function (t) { return t.id; }).join();
    if (sig === hubSig && !force) return;
    hubSig = sig;
    var box = document.getElementById("cards"), off = document.getElementById("cardsoff");
    var n = Math.max(1, Math.ceil(vis.length / HUB_PER_PAGE));
    var pages = Array.prototype.slice.call(box.querySelectorAll(".hpage"));
    while (pages.length < n) {
      var pg = document.createElement("div");
      pg.className = "hpage";
      pg.innerHTML = '<div class="hside l"></div><div class="hside r"></div>';
      box.appendChild(pg);
      pages.push(pg);
    }
    TABS.forEach(function (t) {
      var el = document.querySelector('.card[data-tab="' + t.id + '"]');
      if (!el) return;
      var i = vis.indexOf(t);
      (i < 0 ? off : pages[Math.floor(i / HUB_PER_PAGE)].querySelector(".hside.l")).appendChild(el);
    });
    pages.slice(n).forEach(function (pg) { pg.remove(); });
    hubPage = Math.min(hubPage, n - 1);
    var dots = document.getElementById("hdots");
    dots.hidden = n < 2;
    dots.innerHTML = "";
    for (var k = 0; k < n; k++) (function (k) {
      var b = document.createElement("button");
      b.innerHTML = "<i></i>";
      b.addEventListener("click", function () { if (k !== hubPage) { hubPage = k; placePages(0, true, null, true); } });
      dots.appendChild(b);
    })(k);
    layoutCards();
  }
  // k = quanto si vede una pagina (1 tutta fuori, 0 rientrata dietro il reattore). Rientrando i due lati vanno verso
  // il centro, si stringono un po' e svaniscono; il reattore non si muove (e' un elemento a parte).
  function sideK(pg, k) {
    var vw = window.innerWidth / 100;
    pg.querySelectorAll(".hside").forEach(function (sd) {
      var dir = sd.classList.contains("l") ? 1 : -1;
      sd.style.transform = "translate3d(" + (dir * (1 - k) * 11 * vw).toFixed(1) + "px,0,0) scale(" + (0.92 + 0.08 * k).toFixed(3) + ")";
      sd.style.opacity = Math.max(0, Math.min(1, k * 1.4 - 0.4)).toFixed(3);
    });
    pg.classList.toggle("hid", k <= 0.001);
  }
  // p = avanzamento del gesto (0-1) verso la pagina "to". In sequenza, mai due pagine insieme: nella prima meta'
  // la pagina attuale rientra, nella seconda esce quella nuova. Animando (al rilascio o coi pallini) quella che
  // esce parte un attimo dopo che l'altra e' rientrata.
  function placePages(p, anim, to, late) {
    var sh = to != null ? p : 0;
    document.querySelectorAll("#cards .hpage").forEach(function (pg, i) {
      pg.classList.toggle("anim", !!anim);
      var k = i === hubPage ? (to != null ? Math.max(0, 1 - 2 * sh) : 1) : (i === to ? Math.max(0, 2 * sh - 1) : 0);
      pg.querySelectorAll(".hside").forEach(function (sd) {
        sd.style.transitionDelay = anim && late && i === hubPage ? ".2s, .2s" : "0s, 0s";
      });
      sideK(pg, k);
    });
    document.querySelectorAll("#hdots button").forEach(function (b, i) { b.classList.toggle("on", i === hubPage); });
  }
  // sfogliare si puo' da qualunque punto dello schermo (anche dal reattore e dagli spazi vuoti), tranne la barra
  (function () {
    var sw = null, eatClick = false;
    document.addEventListener("pointerdown", function (e) {
      if (ui.mode !== "hub" || e.target.closest("#sbar, #npop, #cpop, #hdots, .tmsheet")) return;
      sw = { x: e.clientX, y: e.clientY, t: Date.now(), on: false, p: 0, to: null };
    }, true);
    document.addEventListener("pointermove", function (e) {
      if (!sw) return;
      var dx = e.clientX - sw.x, dy = e.clientY - sw.y, n = document.querySelectorAll("#cards .hpage").length;
      if (!sw.on) {
        if (Math.abs(dx) < 14 || Math.abs(dx) < Math.abs(dy) * 1.2) return;
        if (n < 2) { sw = null; return; }
        sw.on = true;
        sw.x = e.clientX;
        sw.t = Date.now();
        dx = 0;
      }
      // trascinando verso sinistra si va alla pagina dopo, verso destra a quella prima
      var to = dx < 0 ? hubPage + 1 : hubPage - 1;
      var p = Math.min(1, Math.abs(dx) / (window.innerWidth * 0.42));
      if (to < 0 || to >= n) { to = null; p = 0; }
      sw.p = p; sw.to = to; sw.dx = dx;
      placePages(p, false, to);
      if (to == null) {                          // niente pagina da quella parte: le schede resistono un po'
        var k = 1 - Math.min(0.12, Math.abs(dx) / window.innerWidth * 0.3);
        sideK(document.querySelectorAll("#cards .hpage")[hubPage], k);
      }
    }, true);
    function end() {
      if (!sw) return;
      if (sw.on) {
        var v = Math.abs(sw.dx || 0) / Math.max(1, Date.now() - sw.t);
        var go = sw.to != null && (sw.p > 0.35 || v > 0.45);
        if (go) hubPage = sw.to;
        placePages(0, true, null, go && sw.p < 0.5);   // se la nuova non era ancora uscita, esce dopo
        eatClick = true;                         // il dito che ha sfogliato non deve anche aprire una scheda
        setTimeout(function () { eatClick = false; }, 350);
      }
      sw = null;
    }
    document.addEventListener("pointerup", end, true);
    document.addEventListener("pointercancel", end, true);
    document.addEventListener("click", function (e) {
      if (eatClick) { eatClick = false; e.stopPropagation(); e.preventDefault(); }
    }, true);
  })();

