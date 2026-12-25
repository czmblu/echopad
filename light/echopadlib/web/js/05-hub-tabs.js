  // ---- Schede dell'hub ----
  // Meta' a sinistra e meta' a destra del reattore (con un numero dispari, una in piu' a sinistra),
  // nell'ordine delle impostazioni: le prime a sinistra dall'alto, le altre a destra.
  // Il bordo verso il reattore segue un cerchio un po' piu' largo del reattore col centro spostato verso
  // l'esterno: vicine al reattore in mezzo, piu' strette in alto e in basso. Il bordo esterno e' obliquo
  // e li' c'e' il pulsante di accensione. Le schede di sinistra sono quelle di destra allo specchio.
  // Se le schede aumentano diventano piu' sottili da sole.
  // Modalita' intensa con la musica (24/11/2026): le schede si accorciano verso l'esterno per lasciare spazio al
  // centro che pulsa e alle barre; quando la musica si ferma tornano.
  // Senza scatti (24/11/2026, sera): prima le schede si ridisegnavano da capo a ogni fotogramma (forme SVG, stili,
  // clip-path di tutte le pagine), e sull'Echo andavano a scatti. Ora si ridisegnano una volta sola nella forma
  // finale e il movimento lo fa la GPU (tecnica "FLIP"): il fondo della scheda parte allargato verso il centro
  // (scaleX dal bordo esterno, che non si muove) e le scritte partono dalla posizione di prima, poi tornano a zero.
  // hubRoomVis segue lo stesso movimento solo per la lunghezza delle barre (nessun lavoro sulla pagina).
  var hubRoom = 0, hubRoomVis = 0, HUB_ROOM_MS = 650, HUB_ROOM_EASE = "cubic-bezier(.25,.8,.3,1)";
  function hubRoomTarget() {
    return vizMode() === "intense" && viz.es && Date.now() < (viz.musicUntil || 0) ? 9 * window.innerHeight / 100 : 0;
  }
  function hubRoomApply(t) {
    var pg = ui.mode === "hub" && !document.hidden ? document.querySelectorAll("#cards .hpage")[hubPage] : null;
    var mains = pg ? Array.prototype.slice.call(pg.querySelectorAll(".cmain")) : [];
    var before = mains.map(function (m) {
      return { w: m.getBoundingClientRect().width,
               xs: Array.prototype.map.call(m.children, function (c) { return c.getBoundingClientRect().left; }) };
    });
    hubRoom = t;
    layoutCards();
    if (!pg) { hubRoomVis = t; return; }
    var opt = { duration: HUB_ROOM_MS, easing: HUB_ROOM_EASE };
    mains.forEach(function (m, i) {
      var b = before[i], w = m.getBoundingClientRect().width;
      if (!b.w || !w) return;
      var left = m.parentNode.classList.contains("left");
      Array.prototype.forEach.call(m.children, function (c, j) {
        if (c._flip) c._flip.cancel();
        if (c.matches("svg.shape")) {
          var s = b.w / w;
          if (Math.abs(s - 1) < 0.002) return;
          c.style.transformOrigin = left ? "0 50%" : "100% 50%";   // il bordo esterno resta fermo
          c._flip = c.animate([{ transform: "scaleX(" + s.toFixed(4) + ")" }, { transform: "none" }], opt);
        } else if (c.classList.contains("csub")) {
          // la scritta piccola sta sul bordo esterno (non si sposta) ma diventa subito piu' lunga: quando la
          // scheda si allarga compare piano, altrimenti all'inizio finirebbe sotto il nome che sta arrivando
          if (w > b.w + 2) c._flip = c.animate([{ opacity: 0 }, { opacity: 0, offset: 0.5 }, { opacity: 1 }], opt);
        } else {
          var dx = b.xs[j] - c.getBoundingClientRect().left;
          if (Math.abs(dx) < 0.5) return;
          c._flip = c.animate([{ transform: "translateX(" + dx.toFixed(1) + "px)" }, { transform: "none" }], opt);
        }
      });
    });
  }
  setInterval(function () {
    var t = hubRoomTarget();
    if (Math.abs(t - hubRoom) >= 0.5) hubRoomApply(t);
  }, 400);
  function layoutCards() {
    var hub = document.getElementById("hub");
    var vh = window.innerHeight / 100, H = hub.clientHeight, W = hub.clientWidth;
    var c = hubCenter(), r = c.r, cx = c.x, cy = c.y;
    document.querySelectorAll("#cards .hpage").forEach(function (pg) { layoutPage(pg, vh, H, W, r, cx, cy); });
    placePages(0, false);
  }
  function layoutPage(pg, vh, H, W, r, cx, cy) {
    var rows = Array.prototype.slice.call(pg.querySelectorAll(".card")), n = rows.length;
    var nl = Math.ceil(n / 2);
    [rows.slice(0, nl), rows.slice(nl)].forEach(function (side, si) {
      var left = si === 0, m = side.length;
      if (!m) return;
      var gap = 2.4 * vh, pad = 2.6 * vh;
      var h = Math.min(14 * vh, (H - 2 * pad - gap * (m - 1)) / m);
      var total = m * h + (m - 1) * gap;
      var top0 = Math.max(pad, Math.min(H - pad - total, cy - total / 2));
      // bordo interno: vicino al reattore segue un cerchio concentrico (sempre la stessa distanza dal reattore);
      // le schede piu' in alto e in basso, oltre il reattore, non vanno sotto una distanza minima dal centro.
      // Le due cose si uniscono con un "massimo morbido", cosi' la curva non fa spigoli. (Prima era un cerchio
      // piu' largo e spostato: con 6 schede per lato quelle in cima arrivavano al centro e formavano un ovale a punta.)
      var Rc = r + 3.2 * vh + hubRoom, mMin = 0.5 * r, P = 4;   // hubRoom: spazio in piu' (modalita' intensa)
      function edge(y) {
        var dy = y - cy, circ = Math.sqrt(Math.max(0, Rc * Rc - dy * dy));
        return cx + Math.pow(Math.pow(circ, P) + Math.pow(mMin, P), 1 / P);
      }
      // il pulsante e' un parallelogramma: la sua riga a meta' altezza va da slant/2 a bw - slant/2,
      // quindi l'icona sta al centro esatto (bw/2) e non tocca mai i lati obliqui
      var slant = h * 0.4, bw = 12 * vh, bgap = 1.4 * vh, rightX = W - 2.4 * vh;
      var mainRight = rightX - bw - bgap + slant;      // angolo in basso verso l'esterno della scheda
      side.forEach(function (row, i) {
        var y0 = top0 + i * (h + gap), N = 10, pts = [], k;
        for (k = 0; k <= N; k++) pts.push(edge(y0 + h * k / N));
        var minX = Math.min.apply(null, pts), maxX = Math.max.apply(null, pts), mw = mainRight - minX;
        row.classList.toggle("left", left);
        var sideEl = pg.querySelector(left ? ".hside.l" : ".hside.r");
        if (sideEl && row.parentNode !== sideEl) sideEl.appendChild(row);
        row.dataset.row = i;
        row.style.top = y0.toFixed(1) + "px";
        row.style.height = h.toFixed(1) + "px";
        row.style.fontSize = (Math.min(h * 0.32, 4.6 * vh)).toFixed(1) + "px";
        var main = row.querySelector(".cmain"), pow = row.querySelector(".cpow");
        // calcolate come se fossero a destra; a sinistra si specchiano (x -> W - x)
        var inPad = (maxX - minX + 2.2 * vh).toFixed(1) + "px", outPad = (slant + 1.6 * vh).toFixed(1) + "px";
        main.style.left = (left ? W - mainRight : minX).toFixed(1) + "px";
        main.style.width = mw.toFixed(1) + "px";
        main.style.paddingLeft = left ? outPad : inPad;
        main.style.paddingRight = left ? inPad : outPad;
        var P = [[pts[0] - minX, 0], [mw - slant, 0], [mw, h]];
        for (k = N; k >= 0; k--) P.push([pts[k] - minX, h * k / N]);
        setShape(main, mw, h, path(P, left ? mw : 0));
        // il pulsante prende anche meta' dello spazio tra lui e la scheda: il confine dei tocchi e' la
        // linea obliqua a meta' (prima il suo rettangolo si mangiava l'angolo obliquo della scheda)
        var bx = mainRight - slant + bgap, pw = bw + bgap, hx = gap / 2;
        row.style.setProperty("--hx", hx.toFixed(1) + "px");
        pow.style.left = (left ? W - bx - bw : bx - bgap).toFixed(1) + "px";
        pow.style.width = pw.toFixed(1) + "px";
        pow.style.paddingLeft = left ? "0" : bgap.toFixed(1) + "px";
        pow.style.paddingRight = left ? bgap.toFixed(1) + "px" : "0";
        pow.querySelector("svg.shape").style.left = (left ? 0 : bgap).toFixed(1) + "px";
        setShape(pow, bw, h, path([[0, 0], [bw - slant, 0], [bw, h], [slant, h]], left ? bw : 0));
        var e = hx + 2, gx = function (y) { return bgap / 2 + slant * y / h; };
        var C = [[gx(-e), -e], [pw + 4, -e], [pw + 4, h + e], [gx(h + e), h + e]];
        pow.style.clipPath = "polygon(" + C.map(function (p) {
          return (left ? pw - p[0] : p[0]).toFixed(1) + "px " + p[1].toFixed(1) + "px";
        }).join(",") + ")";
      });
    });
  }
  // percorso SVG da una lista di punti; con flip = larghezza, specchiato in orizzontale
  function path(P, flip) {
    return P.map(function (p, i) {
      return (i ? "L" : "M") + (flip ? flip - p[0] : p[0]).toFixed(1) + " " + p[1].toFixed(1);
    }).join("") + "Z";
  }
  function setShape(el, w, h, d) {
    var svg = el.querySelector("svg.shape");
    svg.setAttribute("width", w.toFixed(1));
    svg.setAttribute("height", h.toFixed(1));
    svg.firstChild.setAttribute("d", d);
  }

  var POWER_ICON = '<svg class="pi" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" ' +
                   'stroke-linecap="round"><path d="M12 3.5v8"/><path d="M7.1 6.6a7 7 0 1 0 9.8 0"/></svg>';
  var SHAPE = '<svg class="shape"><path class="sh"/></svg>';
  var hubMove = { id: null, timer: null, held: false, x: 0, y: 0, end: null };
  function hubMoveStart(t, c) {
    hubMoveEnd();
    hubMove.id = t.id; hubMove.held = true;
    c.classList.add("moving");
    if (navigator.vibrate) try { navigator.vibrate(20); } catch (e) {}
    toast("Tap another tab to swap it with " + t.label + " (you can change page too)", true);
    hubMove.end = setTimeout(hubMoveEnd, 10000);
  }
  function hubMoveEnd() {
    clearTimeout(hubMove.end);
    hubMove.id = null;
    document.querySelectorAll(".card.moving").forEach(function (x) { x.classList.remove("moving"); });
  }
  function hubSwap(id) {
    var from = hubMove.id;
    hubMoveEnd();
    if (!from || from === id) return;
    var o = TABS.map(function (x) { return x.id; }), a = o.indexOf(from), b = o.indexOf(id);
    if (a < 0 || b < 0) return;
    o[a] = id; o[b] = from;
    saveUi({ order: o });
  }
  function buildCards() {
    var box = document.getElementById("cards");
    TABS.forEach(function (t) {
      var c = document.createElement("div");
      c.className = "card";
      c.dataset.tab = t.id;
      c.innerHTML = '<div class="cmain">' + SHAPE + '<span class="cico"></span><span class="clbl"></span>' +
                    '<span class="csub"></span></div><div class="cpow">' + SHAPE + POWER_ICON + '</div>';
      c.querySelector(".cico").innerHTML = tabIcon(t);
      c.querySelector(".clbl").textContent = t.label;
      var cm = c.querySelector(".cmain");
      cm.addEventListener("click", function () {
        if (ui.mode !== "hub") return;
        if (hubMove.held) { hubMove.held = false; return; }      // il dito che ha appena tenuto premuto
        if (hubMove.id) { hubSwap(t.id); return; }
        if (c.classList.contains("off")) { toast(t.label + " is off: hold ⏻ to turn it on"); return; }
        setMode(t.id);
      });
      // 19/12/2026: tenere premuta una scheda = spostarla; poi un tocco su un'altra scheda le scambia
      cm.addEventListener("pointerdown", function (e) {
        if (ui.mode !== "hub") return;
        clearTimeout(hubMove.timer);
        hubMove.x = e.clientX; hubMove.y = e.clientY;
        hubMove.timer = setTimeout(function () { hubMoveStart(t, c); }, 650);
      });
      cm.addEventListener("pointermove", function (e) {
        if (Math.abs(e.clientX - hubMove.x) + Math.abs(e.clientY - hubMove.y) > 14) clearTimeout(hubMove.timer);
      });
      ["pointerup", "pointercancel", "pointerleave"].forEach(function (ev) {
        cm.addEventListener(ev, function () { clearTimeout(hubMove.timer); });
      });
      holdable(c.querySelector(".cpow"), 700, function () { togglePower(t); }, function () {
        toast("Hold ⏻ to turn " + t.label + (c.classList.contains("off") ? " on" : " off"));
      });
      box.appendChild(c);
    });
    arrangePages(true);
  }
