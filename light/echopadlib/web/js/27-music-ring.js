  // ---- Musica intorno al centro (24/11/2026) ----
  // Il PC manda 48 bande (0-63, una lettera ciascuna) e il battito con Server-Sent Events (/api/viz), ~30 al
  // secondo, solo mentre la pagina e' aperta su una schermata col centro. Le barre sono speculari (96 in tutto),
  // i bassi in alto. Lunghezza massima secondo lo spazio: a riposo lunghe, nell'hub corte (ci sono le schede).
  var VIZ_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
  var viz = { es: null, target: new Float32Array(48), disp: new Float32Array(48), beat: 0, last: 0, run: false, energy: 0,
              color: "", colorAt: 0, w: 0, rot: 0, ph: 0, kick: 0, kickVis: 0, prevTs: 0, react: 0, eFast: 0, eSlow: 0.2,
              lx: new Float32Array(96), ly: new Float32Array(96), len: new Float32Array(96) };
  function vizMode() { return (cfg && cfg.viz) || "on"; }
  function vizWanted() { return vizMode() !== "off" && (reactorVisible() || rxElsewhere()) && !document.hidden &&
    !document.documentElement.classList.contains("seclocked"); }
  function vizSync() {
    var want = vizWanted();
    if (want && !viz.es) {
      viz.es = new EventSource("/api/viz?k=" + encodeURIComponent(TOKEN));
      viz.es.onmessage = function (e) {
        var d = e.data;
        var sum = 0;
        for (var i = 0; i < 48; i++) { viz.target[i] = Math.max(0, VIZ_CHARS.indexOf(d.charAt(i))) / 63; sum += viz.target[i]; }
        viz.energy = sum / 48;
        if (viz.energy > 0.04) viz.musicUntil = Date.now() + 3000;   // tiene lo spazio anche nei momenti piu' bassi
        var f = +d.charAt(48) || 0;                      // forza del battito: 0 niente, 1-9
        if (f > 0) { viz.beat = Math.max(viz.beat, f / 9); viz.kick = Math.max(viz.kick, f / 9); }
        viz.bpm = +d.substr(49) || 0;                    // tempo della canzone (0 = non ancora chiaro)
        viz.last = Date.now();
        if (!viz.run) { viz.run = true; requestAnimationFrame(vizFrame); }
      };
    } else if (!want && viz.es) {
      viz.es.close(); viz.es = null;
      for (var i = 0; i < 48; i++) viz.target[i] = 0;
    }
    document.getElementById("rviz").classList.toggle("on", want);
  }
  setInterval(vizSync, 1000);
  document.addEventListener("visibilitychange", vizSync);
  // ---- Stili dell'anello (11/12/2026) ----
  // Bars = barre a puntini di sempre; Line = una sola linea morbida che si gonfia con le bande e gira piano;
  // Twist = tre fili che si intrecciano come una corda e si aprono con la musica; Dots = particelle su tre
  // giri, come un'onda di puntini; Blob = forma piena e trasparente col bordo. Colore: quello del tema o
  // "Prism" (sfumatura iridescente che gira). Solo tracciati semplici: niente ombre ne' filtri (GPU dell'Echo).
  var VIZ_STYLES = ["bars", "line", "twist", "dots", "blob"];
  function vizStyle() { return (cfg && cfg.vizStyle) || "bars"; }
  var PRISM = ["#4f7dff", "#38d6ff", "#7dffcf", "#ffe46b", "#ff7ab8", "#a07bff", "#4f7dff"];
  function vizPrism(ctx, c, now) {
    var g, a = (now / 1000 * 0.35) % (Math.PI * 2);
    if (ctx.createConicGradient) g = ctx.createConicGradient(a, c, c);
    else g = ctx.createLinearGradient(c + Math.cos(a) * c, c + Math.sin(a) * c, c - Math.cos(a) * c, c - Math.sin(a) * c);
    for (var i = 0; i < PRISM.length; i++) g.addColorStop(i / (PRISM.length - 1), PRISM[i]);
    return g;
  }
  function vizPaint(ctx, c, w, now) {
    return cfg && cfg.vizColor === "prism" ? vizPrism(ctx, c, now) : viz.color;
  }
  // Colore "Reactive" (11/12/2026): l'anello si disegna col colore del tema, poi sopra si stende il Prism solo
  // dove c'e' gia' qualcosa (source-atop), da vicino al centro fino a dove arriva l'intensita' della canzone:
  // piano = tutto colore del tema, forte = tutto Prism. Il Prism con la sua sfumatura radiale si prepara su un
  // canvas a parte (2 rettangoli), cosi' la forma dell'anello si disegna una volta sola.
  // intensita' della canzone (0-1), una volta per fotogramma: serve all'anello e alla scia Reactive e al tema Reactive
  function vizIntensity() {
    // intensita': il PC normalizza il volume (guadagno automatico), quindi conta per meta' quanto e' "piena"
    // la musica adesso (tante bande alte = drop, ritornello) e per meta' quanto e' piu' forte o piu' piano
    // degli ultimi secondi (crescendo e stacchi), piu' una spinta sui battiti
    var e = viz.energy;
    viz.eFast += (e - viz.eFast) * 0.25;
    viz.eSlow += (e - viz.eSlow) * 0.012;
    var full = Math.min(1, Math.max(0, (viz.eFast - 0.1) / 0.3));
    var rel = Math.min(1, Math.max(0, 0.5 + 1.5 * (viz.eFast - viz.eSlow) / (viz.eSlow + 0.05)));
    var target = Math.min(1, 0.5 * full + 0.5 * rel + viz.kickVis * 0.15);
    viz.react += (target - viz.react) * (target > viz.react ? 0.15 : 0.04);   // sale svelto, scende piano
  }
  function vizReactive(ctx, c, w, r0, maxLen, now) {
    var I = viz.react;
    if (I < 0.02) return;
    var oc = viz.oc || (viz.oc = document.createElement("canvas"));
    if (oc.width !== w) { oc.width = w; oc.height = w; }
    var o = oc.getContext("2d"), rMax = r0 + maxLen * 1.05;
    o.globalCompositeOperation = "copy";
    // da r0 al bordo: Prism pieno fino a e1, poi sfuma fino a e2; a volume pieno e1 >= 1 (tutto Prism)
    var soft = 0.3, e2 = I * (1 + soft), e1 = e2 - soft, m = o.createRadialGradient(c, c, r0, c, c, rMax);
    m.addColorStop(0, "rgba(0,0,0,1)");
    if (e1 > 0) m.addColorStop(Math.min(1, e1), "rgba(0,0,0,1)");
    if (e2 < 1) { m.addColorStop(Math.max(0.002, e2), "rgba(0,0,0,0)"); m.addColorStop(1, "rgba(0,0,0,0)"); }
    o.fillStyle = m; o.fillRect(0, 0, w, w);
    o.globalCompositeOperation = "source-in";
    o.fillStyle = vizPrism(o, c, now); o.fillRect(0, 0, w, w);
    ctx.save();
    ctx.globalAlpha = 1; ctx.globalCompositeOperation = "source-atop";
    ctx.drawImage(oc, 0, 0);
    ctx.restore();
  }
  // lunghezza (gia' ammorbidita fra vicini) di ognuno dei 96 raggi, bassi in alto e speculari
  function vizLens(maxLen, soft) {
    var L = viz.len, raw = vizLens.raw || (vizLens.raw = new Float32Array(96));
    for (var k = 0; k < 96; k++) raw[k] = Math.pow(viz.disp[k < 48 ? k : 95 - k], 1.5) * maxLen;
    for (k = 0; k < 96; k++) {
      L[k] = soft ? (raw[(k + 95) % 96] + 2 * raw[k] + raw[(k + 1) % 96]) / 4 : raw[k];
    }
    return L;
  }
  // bassi in basso (predefinito dall'11/12/2026) o in alto (Settings -> Center -> Bass): l'anello capovolto di 180 gradi
  function vizAng(k, rot) {
    return (cfg && cfg.vizBass === "top" ? -Math.PI / 2 : Math.PI / 2) + (k + 0.5) / 96 * Math.PI * 2 + rot;
  }
  // linea chiusa e morbida che passa vicino ai punti (curve fra i punti medi)
  function vizCurve(ctx, x, y) {
    ctx.moveTo((x[95] + x[0]) / 2, (y[95] + y[0]) / 2);
    for (var i = 0; i < 96; i++) {
      var j = (i + 1) % 96;
      ctx.quadraticCurveTo(x[i], y[i], (x[i] + x[j]) / 2, (y[i] + y[j]) / 2);
    }
    ctx.closePath();
  }
  var VIZ_DRAW = {
    bars: function (ctx, c, r0, maxLen, dot, S) {
      ctx.lineWidth = Math.max(2, S * 0.011);
      ctx.setLineDash([dot, dot * 0.8]);
      ctx.beginPath();
      for (var k = 0; k < 96; k++) {
        var band = k < 48 ? k : 95 - k, v = viz.disp[band];
        if (v < 0.03) continue;
        var a = vizAng(k, 0), ca = Math.cos(a), sa = Math.sin(a);
        var len = Math.max(dot, Math.pow(v, 1.5) * maxLen);   // i picchi spiccano, i bassi volumi restano corti
        ctx.moveTo(c + ca * r0, c + sa * r0);
        ctx.lineTo(c + ca * (r0 + len), c + sa * (r0 + len));
      }
      ctx.stroke();
      ctx.setLineDash([]);
    },
    line: function (ctx, c, r0, maxLen, dot, S) {
      var L = vizLens(maxLen, true), x = viz.lx, y = viz.ly, base = r0 + dot * 1.5;
      for (var k = 0; k < 96; k++) {
        var a = vizAng(k, viz.rot), r = base + L[k];
        x[k] = c + Math.cos(a) * r; y[k] = c + Math.sin(a) * r;
      }
      ctx.lineJoin = "round";
      // piccola sfumatura dentro la linea (11/12/2026): 4 copie della stessa curva, un po' piu' verso il
      // centro e sempre piu' trasparenti, larghe abbastanza da toccarsi (niente righe separate)
      var step = Math.max(1.5, S * 0.008), xi = viz.fx || (viz.fx = new Float32Array(96)),
          yi = viz.fy || (viz.fy = new Float32Array(96));
      ctx.lineWidth = step * 1.3;
      for (var j = 4; j >= 1; j--) {
        for (k = 0; k < 96; k++) {
          var dx = x[k] - c, dy = y[k] - c, d = Math.sqrt(dx * dx + dy * dy) || 1, f = Math.max(0, d - j * step) / d;
          xi[k] = c + dx * f; yi[k] = c + dy * f;
        }
        ctx.globalAlpha = 0.32 * (1 - j / 5);
        ctx.beginPath(); vizCurve(ctx, xi, yi); ctx.stroke();
      }
      ctx.globalAlpha = 1;
      ctx.lineWidth = Math.max(2, S * 0.009);
      ctx.beginPath(); vizCurve(ctx, x, y); ctx.stroke();
    },
    twist: function (ctx, c, r0, maxLen, dot, S) {
      // tre fili sfasati di 120 gradi: dove la musica e' forte si allontanano, dove e' piano si incrociano
      var L = vizLens(maxLen, true), x = viz.lx, y = viz.ly, base = r0 + dot * 1.5, LOBES = 5;
      ctx.lineWidth = Math.max(1.5, S * 0.006);
      ctx.lineJoin = "round";
      for (var s = 0; s < 3; s++) {
        var off = s * Math.PI * 2 / 3;
        for (var k = 0; k < 96; k++) {
          var a = vizAng(k, viz.rot), th = (k + 0.5) / 96 * Math.PI * 2;
          var r = base + L[k] * (0.5 + 0.5 * Math.sin(th * LOBES + viz.ph + off)) + dot * 0.6 * Math.sin(th * LOBES * 2 - viz.ph + off);
          x[k] = c + Math.cos(a) * r; y[k] = c + Math.sin(a) * r;
        }
        ctx.globalAlpha = s === 0 ? 1 : s === 1 ? 0.7 : 0.45;
        ctx.beginPath(); vizCurve(ctx, x, y); ctx.stroke();
      }
      ctx.globalAlpha = 1;
    },
    dots: function (ctx, c, r0, maxLen, dot, S) {
      // tre giri di puntini: il primo sempre, gli altri escono con la musica; i puntini piu' fuori sono piu' piccoli
      var L = vizLens(maxLen, true), base = r0 + dot * 1.8, R = Math.max(1.6, S * 0.0115);
      ctx.beginPath();
      for (var k = 0; k < 96; k++) {
        var a = vizAng(k, viz.rot * 0.5), ca = Math.cos(a), sa = Math.sin(a);
        for (var j = 0; j < 3; j++) {
          if (j && L[k] < dot * j * 1.2) break;
          var r = base + L[k] * (j + 1) / 3, rr = R * (1 - j * 0.22);
          var px = c + ca * r, py = c + sa * r;
          ctx.moveTo(px + rr, py); ctx.arc(px, py, rr, 0, Math.PI * 2);
        }
      }
      ctx.fill();
    },
    blob: function (ctx, c, r0, maxLen, dot, S) {
      var L = vizLens(maxLen, true), x = viz.lx, y = viz.ly, base = r0 + dot;
      for (var k = 0; k < 96; k++) {
        var a = vizAng(k, -viz.rot * 0.6), r = base + L[k] * (1 + 0.12 * viz.kickVis);
        x[k] = c + Math.cos(a) * r; y[k] = c + Math.sin(a) * r;
      }
      ctx.beginPath(); vizCurve(ctx, x, y);
      ctx.moveTo(c + r0, c); ctx.arc(c, c, r0, 0, Math.PI * 2, true);   // buco al posto del centro
      ctx.globalAlpha = 0.55; ctx.fill("evenodd");
      // sfumatura verso l'interno (11/12/2026): si cancella il riempimento con un gradiente radiale, tutto
      // vicino al centro e niente sul bordo piu' esterno; poi il bordo si disegna sopra, pieno
      var mx = 0;
      for (k = 0; k < 96; k++) if (L[k] > mx) mx = L[k];
      var rOut = base + mx * (1 + 0.12 * viz.kickVis) + 1;
      var g = ctx.createRadialGradient(c, c, r0, c, c, rOut);
      g.addColorStop(0, "rgba(0,0,0,1)"); g.addColorStop(0.45, "rgba(0,0,0,0.6)"); g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.globalAlpha = 1; ctx.globalCompositeOperation = "destination-out";
      ctx.fillStyle = g; ctx.fillRect(c - rOut, c - rOut, rOut * 2, rOut * 2);
      ctx.globalCompositeOperation = "source-over";
      ctx.globalAlpha = 0.9; ctx.lineWidth = Math.max(1.5, S * 0.006);
      ctx.beginPath(); vizCurve(ctx, x, y); ctx.stroke();
      ctx.globalAlpha = 1;
    }
  };
  // ---- Tema "Reactive" (11/12/2026, rifatto a strati leggeri il 12/12) ----
  // Settings -> Theme -> REACTIVE, solo con MUSIC RING su Intense: tutto tranne il centro (sfondi, schede,
  // pulsanti, barra) prende i colori del Prism, tanto piu' quanto la canzone e' intensa.
  // Storia: riscrivere le variabili del tema 12 volte al secondo ridisegnava tutta la pagina; uno strato unico in
  // fusione "color" sopra a tutto costava 10-17 fps sull'Echo. Ora lo sfondo e' uno strato sotto le schede
  // (#rxwash, vedi style.css) e bordi e icone delle schede sono due canvas, uno per lato, dentro .hside: si
  // muovono con le schede quando si sfoglia. La loro sagoma (bianca) si prepara una volta sola (rxMask) quando le
  // schede sono ferme; per far girare i colori basta ricopiarla e riempirla, 8 volte al secondo.
  var rx = { on: false, o: -1, at: 0, sig: "", ready: 0, sides: [], drawn: 0, imgs: {} };
  var RX_WASH = 0.30, RX_SLIDE = 0.85;             // opacita' massima: sotto le schede, e sopra le altre schermate
  // la ruota di colori dello sfondo: 96 px ingranditi dalla GPU (una sfumatura non perde niente e si legge meno
  // memoria: sull'Echo i cali a ~50 fps diventano piu' rari)
  (function rxWheel() {
    var cv = document.querySelector("#rxwash .rxspin"), x = cv.getContext("2d"), C = cv.width / 2;
    var g = x.createConicGradient ? x.createConicGradient(-Math.PI / 2, C, C) : x.createLinearGradient(0, 0, 0, 2 * C);
    ["#2a4dff", "#00b4ff", "#00e0a0", "#ffc21a", "#ff2f86", "#8a3dff", "#2a4dff"].forEach(function (c, i) { g.addColorStop(i / 6, c); });
    x.fillStyle = g; x.fillRect(0, 0, 2 * C, 2 * C);
  })();
  function rxOpacity(o) {
    var top = !reactorVisible();
    document.getElementById("rxwash").style.opacity = (o * (top ? RX_SLIDE : RX_WASH)).toFixed(3);
    rxEdgeOpacity(o);
  }
  function rxEdgeOpacity(o) { rx.sides.forEach(function (d) { d.cv.style.opacity = o; }); }
  function rxWanted() { return !!(cfg && cfg.themeReactive && vizMode() === "intense"); }
  // schermate senza centro in cui serve lo stesso la musica (il desktop dell'Echo no: si colorerebbero le app)
  function rxElsewhere() { return rxWanted() && !reactorVisible() && ui.mode !== "desk"; }
  function rxClear() {
    if (!rx.on) return;
    document.body.classList.remove("rx");
    rxOpacity(0);
    rx.on = false; rx.o = -1; rx.sides = []; rx.sig = "";
  }
  function rxSync() { if (!rxWanted()) rxClear(); }
  // icona SVG -> immagine bianca (una volta sola per icona)
  function rxIcon(svg) {
    var key = svg.outerHTML, im = rx.imgs[key];
    if (im) return im;
    var c = svg.cloneNode(true);
    c.setAttribute("xmlns", "http://www.w3.org/2000/svg");
    c.setAttribute("width", 64); c.setAttribute("height", 64);
    c.setAttribute("style", "color:#fff");
    // un filo piu' spessa, cosi' copre del tutto l'icona vera che sta sotto
    c.setAttribute("stroke-width", (parseFloat(svg.getAttribute("stroke-width")) || 1.7) * 1.25);
    var st = document.createElementNS("http://www.w3.org/2000/svg", "style");
    st.textContent = ".f{fill:#fff;stroke:none;opacity:.85}.k{fill:none}";
    c.insertBefore(st, c.firstChild);
    im = rx.imgs[key] = new Image();
    im.onload = function () { im.ok = true; rx.stale = true; };     // arrivata: la sagoma si rifa'
    im.src = "data:image/svg+xml," + encodeURIComponent(new XMLSerializer().serializeToString(c));
    return im;
  }
  function rxSide(side) {
    var cards = Array.prototype.slice.call(side.querySelectorAll(".card")).filter(function (c) {
      return !c.classList.contains("off");
    });
    if (!cards.length) return null;
    var o = side.getBoundingClientRect(), b = null, parts = [], icons = [];
    cards.forEach(function (c) {
      c.querySelectorAll("svg.shape").forEach(function (s) {
        var r = s.getBoundingClientRect(), x = r.left - o.left, y = r.top - o.top;
        parts.push({ x: x, y: y, d: s.firstChild.getAttribute("d") });
        b = b ? [Math.min(b[0], x), Math.min(b[1], y), Math.max(b[2], x + r.width), Math.max(b[3], y + r.height)]
              : [x, y, x + r.width, y + r.height];
      });
      c.querySelectorAll(".cico svg, .cpow svg.pi").forEach(function (s) {
        var r = s.getBoundingClientRect(), im = rxIcon(s);
        if (im.ok) icons.push({ im: im, x: r.left - o.left, y: r.top - o.top, w: r.width, h: r.height });
      });
    });
    var m = 2, k = Math.min(1.5, window.devicePixelRatio || 1), x0 = Math.floor(b[0]) - m, y0 = Math.floor(b[1]) - m;
    var w = Math.ceil(b[2]) + m - x0, h = Math.ceil(b[3]) + m - y0;
    var cv = side.querySelector("canvas.rxedge");
    if (!cv) { cv = document.createElement("canvas"); cv.className = "rxedge"; side.appendChild(cv); }
    cv.style.left = x0 + "px"; cv.style.top = y0 + "px"; cv.style.width = w + "px"; cv.style.height = h + "px";
    cv.width = Math.round(w * k); cv.height = Math.round(h * k);
    var mask = document.createElement("canvas");
    mask.width = cv.width; mask.height = cv.height;
    var g = mask.getContext("2d");
    g.scale(k, k); g.translate(-x0, -y0);
    g.strokeStyle = "rgba(255,255,255,.8)"; g.fillStyle = "rgba(255,255,255,.1)"; g.lineWidth = 1.5; g.lineJoin = "round";
    parts.forEach(function (p) {
      var pa = new Path2D(p.d);
      g.save(); g.translate(p.x, p.y); g.fill(pa); g.stroke(pa); g.restore();
    });
    icons.forEach(function (i) { g.drawImage(i.im, i.x, i.y, i.w, i.h); });
    // il Prism gira intorno al centro dello schermo, come lo sfondo
    var ref = cards[0].querySelector(".cmain svg.shape"), rr = ref.getBoundingClientRect(), cr = cv.getBoundingClientRect();
    return { cv: cv, mask: mask, ref: ref, dx: rr.left - cr.left, dw: rr.width, cx: (window.innerWidth / 2 - o.left - x0) * k, cy: (window.innerHeight / 2 - o.top - y0) * k };
  }
  function rxShifted(d) {
    var r = d.ref.getBoundingClientRect(), c = d.cv.getBoundingClientRect();
    return Math.abs(r.width - d.dw) > 2 || Math.abs(r.left - c.left - d.dx) > 2;
  }
  function rxPaint(d, a) {
    var c = d.cv.getContext("2d"), g;
    if (c.createConicGradient) g = c.createConicGradient(a, d.cx, d.cy);
    else g = c.createLinearGradient(0, 0, 0, d.cv.height);
    for (var i = 0; i < PRISM.length; i++) g.addColorStop(i / (PRISM.length - 1), PRISM[i]);
    c.globalCompositeOperation = "copy"; c.drawImage(d.mask, 0, 0);
    c.globalCompositeOperation = "source-in"; c.fillStyle = g; c.fillRect(0, 0, d.cv.width, d.cv.height);
  }
  // qualcosa nella pagina delle schede si sta ancora muovendo? (non basta aspettare un tempo fisso: se i fotogrammi
  // rallentano l'animazione finisce dopo, e i bordi verrebbero presi a meta' strada, sfalsati)
  function rxMoving(pg) {
    if (!pg.getAnimations) return false;
    return pg.getAnimations({ subtree: true }).some(function (a) {
      var t = a.effect && a.effect.target;
      if (a.playState !== "running" || (t && t.classList.contains("rxedge"))) return false;
      var d = a.effect && a.effect.getTiming ? a.effect.getTiming() : {};
      return d.iterations !== Infinity;
    });
  }
  function rxEdges(now) {
    if (ui.mode !== "hub") { rx.sides = []; rx.sig = ""; return; }
    var pg = document.querySelectorAll("#cards .hpage")[hubPage];
    if (!pg) return;
    // cosa c'e' a schermo, senza chiedere misure alla pagina: se cambia, i bordi spariscono finche' e' tutto fermo
    var sig = hubPage + "|" + window.innerWidth + "|" + Math.round(hubRoom);
    pg.querySelectorAll(".card").forEach(function (c) {
      sig += "|" + c.dataset.tab + c.style.top + (c.classList.contains("off") ? "x" : "") +
             c.querySelector(".cico").innerHTML.length;
    });
    if (sig !== rx.sig) {
      rx.ready = now + 750;                        // le schede finiscono di muoversi (HUB_ROOM_MS = 650)
      rx.sig = sig;
      rxEdgeOpacity(0);
      rx.stale = true;
    }
    if (rx.stale) {
      if (now < rx.ready || rxMoving(pg)) return;
      rx.stale = false;
      rx.sides = Array.prototype.map.call(pg.querySelectorAll(".hside"), rxSide).filter(Boolean);
      rx.drawn = 0;
    }
    if (now - rx.drawn < 120) return;
    rx.drawn = now;
    // controllo di sicurezza: se una sagoma non combacia piu' con la sua scheda si rifa'
    if (rx.sides.some(rxShifted)) { rx.stale = true; rx.ready = 0; rxEdgeOpacity(0); return; }
    var sp = document.querySelector("#rxwash .rxspin"), an = sp.getAnimations ? sp.getAnimations()[0] : null;
    var a = ((an && an.currentTime ? an.currentTime : now) / 18000 % 1) * Math.PI * 2 - Math.PI / 2;
    rx.sides.forEach(function (d) { rxPaint(d, a); });
    rxEdgeOpacity(rx.o);
  }
  function rxFrame(now, stop) {
    // scia del centro con RING COLOUR Reactive: diventa Prism con l'intensita' (solo opacita', costa poco)
    var hp = document.getElementById("rhprism");
    if (hp && cfg && cfg.vizColor === "reactive") {
      var ho = stop ? 0 : Math.round(viz.react * 10) / 10;
      if (hp._o !== ho) { hp._o = ho; hp.style.opacity = ho; }
    } else if (hp && hp._o !== undefined) { hp._o = undefined; hp.style.opacity = ""; }
    if (stop || !rxWanted() || ui.mode === "desk") { rxClear(); return; }
    if (now - rx.at < 60) return;
    rx.at = now;
    var o = Math.round(Math.min(1, viz.react * 1.1) * 20) / 20;
    if (!rx.on && o < 0.05) return;
    if (!rx.on) { document.body.classList.add("rx"); rx.on = true; }
    if (o !== rx.o || rx.mode !== ui.mode) { rx.o = o; rx.mode = ui.mode; rxOpacity(o); if (rx.stale) rxEdgeOpacity(0); }
    rxEdges(now);
  }
  function vizFrame(ts) {
    // 30 disegni al secondo bastano (i dati arrivano a 30): sull'Echo dimezza il lavoro
    if (ts && viz.lastDraw && ts - viz.lastDraw < 30) { requestAnimationFrame(vizFrame); return; }
    viz.lastDraw = ts || 0;
    var cv = document.getElementById("rviz");
    var w = Math.round(cv.clientWidth);
    if (!w) { viz.run = false; return; }
    if (w !== viz.w) { viz.w = w; cv.width = w; cv.height = w; }
    var now = Date.now();
    if (now - viz.colorAt > 1000) {        // colore del tema (cambia con le modalita')
      viz.colorAt = now;
      viz.color = getComputedStyle(document.getElementById("reactor")).getPropertyValue("--jc").trim() || "#7fd8ff";
    }
    var stale = now - viz.last > 600, any = false;
    for (var i = 0; i < 48; i++) {
      var t = stale ? 0 : viz.target[i], d = viz.disp[i];
      viz.disp[i] = d + (t - d) * (t > d ? 0.55 : 0.18);         // sale svelto, scende piano
      if (viz.disp[i] > 0.01) any = true;
    }
    if (!reactorVisible()) {                                     // altre schermate: solo il tema Reactive
      if (any) vizIntensity(); else viz.react *= 0.9;
      rxFrame(now, !any && stale);
      if (any || !stale) requestAnimationFrame(vizFrame);
      else { viz.run = false; viz.react = 0; }
      return;
    }
    var ctx = cv.getContext("2d"), c = w / 2, S = w / 1.5;       // S = grandezza del centro
    ctx.clearRect(0, 0, w, w);
    // spazio delle schede: segue (piu' o meno) il loro movimento, che dura HUB_ROOM_MS
    hubRoomVis += (hubRoom - hubRoomVis) * 0.22;
    if (Math.abs(hubRoom - hubRoomVis) < 0.3) hubRoomVis = hubRoom;
    if (any) {
      var vhp = window.innerHeight / 100, sc = jScale * (1 + pulseNow(performance.now()));
      var maxLen = ui.mode === "rest" ? S * 0.24 : ui.mode === "hub" ? 0.8 * (3.2 * vhp + hubRoomVis) / HUB_K : S * 0.14;
      var r0 = S * 0.5 * sc, dot = Math.max(2, S * 0.011);
      maxLen = Math.max(dot, maxLen - S * 0.5 * (sc - 1));   // il centro che si allarga si mangia un po' di spazio
      // rotazione e "torsione" (stili a linea): piu' veloci con la musica forte e a ogni battito
      var dt = viz.prevTs ? Math.min(0.1, (ts - viz.prevTs) / 1000) : 0.03;
      viz.kickVis = Math.max(viz.kick, viz.kickVis * Math.pow(0.02, dt)); viz.kick = 0;
      // la rotazione si accende da Settings -> Center -> Ring spin (spenta di default: i bassi restano in alto)
      if (cfg && cfg.vizSpin) viz.rot += dt * (0.12 + viz.energy * 0.9 + viz.kickVis * 1.2);
      else viz.rot = 0;
      viz.ph += dt * (0.7 + viz.energy * 3 + viz.kickVis * 4);
      ctx.strokeStyle = ctx.fillStyle = vizPaint(ctx, c, w, now);
      VIZ_DRAW[VIZ_STYLES.indexOf(vizStyle()) >= 0 ? vizStyle() : "bars"](ctx, c, r0, maxLen, dot, S);
      vizIntensity();
      if (cfg && cfg.vizColor === "reactive") vizReactive(ctx, c, w, r0, maxLen, now);
    }
    if (!any) viz.react *= 0.9;
    rxFrame(now);
    viz.prevTs = ts;
    if (any || !stale) requestAnimationFrame(vizFrame);
    else { viz.run = false; viz.react = 0; rxFrame(now, true); }
  }
  var jPlaying = false, jAmp = 0, analyser = null, ampBuf = null, jScale = 1;
  // Battito della modalita' intensa (24/11/2026, sera): prima il centro si ingrandiva scrivendo lo stile a ogni
  // fotogramma, e a riposo sull'Echo i fotogrammi in ritardo erano tanti. Ora a ogni battito parte una sola
  // animazione della proprieta' "scale" (si somma al transform di ringFrame), che fa la GPU da sola:
  // stessa curva di prima (si allarga subito, rientra in modo esponenziale). pulseNow() da' lo stesso valore
  // alle barre, senza toccare la pagina.
  // 07/12/2026: la pulsazione segue il tempo della canzone. Rientra in circa un quarto dell'intervallo fra due
  // battiti (80 BPM ~190 ms, 128 ~120 ms, 174 ~85 ms); senza tempo chiaro come prima (150 ms, 0,7 s in tutto)
  var pulse = { amp: 0, at: 0, anim: null, tau: 150, ms: 700 }, PULSE_TAU = 150, PULSE_MS = 700;
  function pulseShape() {
    var iv = viz.bpm >= 60 ? 60000 / viz.bpm : 0;
    return iv ? { tau: iv * 0.25, ms: Math.max(300, Math.min(PULSE_MS, iv * 1.2)) } : { tau: PULSE_TAU, ms: PULSE_MS };
  }
  function pulseNow(now) {
    var t = (now - pulse.at) * ANIM.k;           // l'animazione va piu' veloce con Animations 2x/3x
    return pulse.amp && t < pulse.ms ? pulse.amp * Math.exp(-t / pulse.tau) : 0;
  }
  function beatPulse(a) {
    var now = performance.now();
    if (a <= pulseNow(now)) return;              // un colpo piu' debole di quello in corso non conta
    var sh = pulseShape();
    pulse.amp = a; pulse.at = now; pulse.tau = sh.tau; pulse.ms = sh.ms;
    var ring = document.getElementById("jring");
    if (!ring.animate || !("scale" in ring.style)) return;
    var frames = [];
    for (var k = 0; k < 10; k++) frames.push({ scale: (1 + a * Math.exp(-k * sh.ms / 10 / sh.tau)).toFixed(4), offset: k / 10 });
    frames.push({ scale: "1", offset: 1 });
    if (pulse.anim) pulse.anim.cancel();
    pulse.anim = ring.animate(frames, { duration: sh.ms, easing: "linear" });
  }

  function liveLoop() {
    api("/api/live?after=" + liveId).then(function (j) {
      // conta solo un cambio vero: quando l'attesa (20 s) scade il PC rimanda l'ultimo stato con lo
      // stesso id, e prima la pagina lo rifaceva da capo (il reattore "parlava" da solo ogni tanto).
      // All'apertura della pagina lo stato e' vecchio: si ignora.
      var fresh = liveId >= 0 && j.id !== liveId;
      liveId = j.id;
      if (fresh) {
        jLive.state = j.state;
        jLive.at = Date.now();
        if (j.state === "speaking") jLive.until = Date.now() + (j.dur || 0) * 1000;
      }
      liveLoop();
    }).catch(function () { setTimeout(liveLoop, 2000); });
  }
  liveLoop();

  function ringMode() {
    var now = Date.now();
    if (jPlaying || now < jLive.until) return "speaking";
    if (jLive.state === "listening" && now - jLive.at < 10000) return "listening";
    if (jLive.state === "thinking" && now - jLive.at < 15000) return "thinking";
    return "idle";
  }


  // cosa mostrare al centro: timer > promemoria entro un'ora > pulizia in corso > ora e temperature
  function setText(id, text) {
    var el = document.getElementById(id);
    if (el.textContent !== text) el.textContent = text;
  }

  // Centro calmo (15/12/2026, per il calore): dopo un'ora senza tocchi, se Echo non parla e non c'e'
  // musica nell'anello, la scia gira molto piano con 5 disegni al secondo invece di 60 e l'anello dei secondi scatta una
  // volta al secondo. Un tocco, la voce o la musica lo riportano subito com'era.
  var CALM_MS = 3600000, CALM_FRAME = 200, calm = { on: false, timer: 0, voice: 0, center: 0 };
  function calmCheck() {
    var now = Date.now(), b = document.body.classList;
    if (ringMode() !== "idle") calm.voice = now;       // dopo che ha parlato resta sveglio un minuto
    var on = now - lastTouch > CALM_MS && now - calm.voice > 60000 && !(viz.es && now < (viz.musicUntil || 0)) &&
             !b.contains("waking") && !b.contains("moving");
    if (on !== calm.on) {
      calm.on = on;
      b.toggle("calm", on);
      if (!on && calm.timer) { clearTimeout(calm.timer); calm.timer = 0; requestAnimationFrame(ringFrame); }
    }
    return on;
  }
  setInterval(calmCheck, 250);
  document.addEventListener("pointerdown", calmCheck, true);   // dopo quello di 20-night, che segna il tocco

  function updateCenter() {
    // mentre il reattore si sposta non si ridisegna niente al suo interno (sull'Echo farebbe scattare)
    if (document.body.classList.contains("moving")) return;
    if (calm.on && !(jData && ((jData.timers || []).length || jData.shutdown))) {
      if (Date.now() - calm.center < 900) return;
      calm.center = Date.now();
    }
    var j = jData || {}, now = Date.now() / 1000 + jOffset;
    var big, small, small2 = "", frac;
    var t = (j.timers || []).filter(function (x) { return x.end > now; })[0];
    var up = j.upcoming && j.upcoming.at > now ? j.upcoming : null;
    var alive = !!j.alive && now - j.alive < 30;
    var sd = j.shutdown && j.shutdown.end > now ? j.shutdown : null;
    if (sd) {
      big = fmtTime(sd.end - now + 0.999);
      small = "⏻ SHUTDOWN";
      frac = (sd.end - now) / Math.max(1, sd.end - sd.start);
    } else if (t) {
      big = fmtTime(t.end - now + 0.999);
      small = "TIMER";
      frac = (t.end - now) / Math.max(1, t.end - t.start);
    } else if (up) {
      var mins = Math.ceil((up.at - now) / 60);
      big = mins + " min";
      small = up.kind === "alarm" ? "ALARM" : up.kind === "event" ? "NEXT EVENT" : "REMINDER";
      small2 = up.kind === "alarm" ? "" : up.title;
      frac = (up.at - now) / 3600;
    } else {
      var d = new Date();
      big = reactorBig(d);
      small = !HAS_J ? reactorSmall(d, j) : !alive ? (Date.now() - lastStatusOk > 12000 ? "PC OFFLINE" : "ECHO OFFLINE") : document.body.classList.contains("micoff") ? "MIC OFF" :
              reactorSmall(d, j);
      frac = (d.getSeconds() + d.getMilliseconds() / 1000) / 60;
    }
    setText("jpct", big);
    var pct = document.getElementById("jpct"), long = big.length > 5;
    if (pct._long !== long) { pct._long = long; pct.classList.toggle("long", long); }
    setText("jbat", small);
    setText("jbat2", small2);
    setStyle(document.getElementById("jprogc"), "strokeDashoffset",
             (289 * (1 - Math.max(0, Math.min(1, frac)))).toFixed(1));
  }

  function setStyle(el, prop, val) {
    var key = "_s_" + prop;
    if (el[key] === val) return;
    el[key] = val;
    el.style[prop] = val;
  }

  function ringFrame() {
    var mode = ringMode();
    var ring = document.getElementById("jring");
    if (ring.className !== mode) ring.className = mode;
    var target = 0;
    if (mode === "speaking") {
      if (jPlaying && analyser) {                       // la voce vera, analizzata mentre suona
        if (!ampBuf) ampBuf = new Uint8Array(analyser.fftSize);
        analyser.getByteTimeDomainData(ampBuf);
        var sum = 0;
        for (var i = 0; i < ampBuf.length; i++) { var v = (ampBuf[i] - 128) / 128; sum += v * v; }
        target = Math.min(1, Math.sqrt(sum / ampBuf.length) * 4);
      } else {                                          // modalita' privata: onda simulata
        var tt = Date.now();
        target = 0.35 + 0.3 * Math.abs(Math.sin(tt / 110) * Math.sin(tt / 47));
      }
    }
    jAmp = jAmp * 0.65 + target * 0.35;
    // grandezza del cerchio: ascolta = piu' grande e fermo; parla = pulsa tra normale e grande.
    // Ci arriva sempre piano (12% della distanza a fotogramma): quando smette non scatta.
    var goal = 1;
    if (mode === "listening") goal = 1.07;
    else if (mode === "speaking") goal = 1.035 - 0.035 * Math.cos(Date.now() / 750 * 2 * Math.PI);
    // modalita' intensa: a ogni battito della musica il centro si allarga un poco e torna
    if (vizMode() === "intense" && viz.es && viz.beat > 0) {
      // colpo: si allarga subito (fino al 10% nell'hub, dove le schede hanno fatto spazio), poi rientra piano
      beatPulse((ui.mode === "hub" ? 0.10 : 0.06) * viz.beat);
      viz.beat = 0;
    }
    jScale += (goal - jScale) * 0.12;
    if (Math.abs(goal - jScale) < 0.0005) jScale = goal;
    // si scrive nello stile solo quando il valore cambia: ogni scrittura costa un ricalcolo sull'Echo
    setStyle(ring, "transform", jScale === 1 ? "" : "scale(" + jScale.toFixed(3) + ")");
    var core = document.getElementById("jcorew");
    setStyle(core, "transform", jAmp < 0.005 ? "" : "scale(" + (1 + jAmp * 0.22).toFixed(3) + ")");
    setStyle(core, "opacity", mode === "speaking" ? (0.45 + jAmp * 0.55).toFixed(2) : "");
    if (document.body.classList.contains("core-halo")) haloFrame(mode, target);
    if (!reactorVisible()) ringRunning = false;
    else if (calm.on) calm.timer = setTimeout(function () { calm.timer = 0; requestAnimationFrame(ringFrame); }, CALM_FRAME);
    else requestAnimationFrame(ringFrame);
  }

  // Halo: la scia gira a una velocita' per ogni stato e ci arriva piano (~1 s); la luce segue la voce
  // con le frasi, non le singole sillabe (sale in ~0,2 s, scende in ~0,5 s)
  var HALO_SPEED = { idle: 51, rest: 26, calm: 5, listening: 220, thinking: 110, speaking: 70 };   // gradi al secondo
  var hAng = 0, hSpd = 51, hAmp = 0, hGlow = 1, hLast = 0;
  function haloFrame(mode, target) {
    if (!HALO_SPEED) return;                       // primi fotogrammi prima che lo script arrivi qui
    var now = performance.now(), dt = hLast ? Math.min(calm.on ? 0.3 : 0.1, (now - hLast) / 1000) : 0.016;
    hLast = now;
    var b = document.body.classList;
    var key = calm.on ? "calm" : mode === "idle" && b.contains("m-rest") && !b.contains("waking") ? "rest" : mode;
    hSpd += ((HALO_SPEED[key] || HALO_SPEED.idle) - hSpd) * (1 - Math.exp(-dt / 0.45));
    hAng = (hAng + hSpd * dt) % 360;
    hAmp += (target - hAmp) * (1 - Math.exp(-dt / (target > hAmp ? 0.2 : 0.5)));
    var g = 1;
    if (mode === "listening") g = 0.7 + 0.15 * Math.sin(now / 1400 * 2 * Math.PI);
    else if (mode === "thinking") g = 0.8;
    else if (mode === "speaking") g = 0.7 + 0.3 * Math.min(1, hAmp * 1.3);
    hGlow += (g - hGlow) * (1 - Math.exp(-dt / 0.25));
    setStyle(document.getElementById("rhcomet"), "transform", "rotate(" + hAng.toFixed(1) + "deg)");
    var glow = document.getElementById("rhglow");
    setStyle(glow, "opacity", hGlow.toFixed(2));
    setStyle(glow, "transform", mode === "speaking" || hAmp > 0.01 ? "scale(" + (1 + hAmp * 0.04).toFixed(3) + ")" : "");
  }

  var centerTimer = null;
  buildCards();
  pollAssistant();
  assistantTimers();
  placeReactor();
  startRing();
  // niente animazioni al primo disegno: il reattore parte gia' al centro
  requestAnimationFrame(function () {
    requestAnimationFrame(function () { document.body.classList.remove("noanim"); });
  });

  function loadPadApps() {
  api("/api/config").then(function (cfg) {
    var box = document.getElementById("apps");
    box.innerHTML = "";
    cfg.apps.forEach(function (a) {
      var b = document.createElement("button");
      b.dataset.a = a.id;
      b.innerHTML = '<span class="ico"></span><span class="lbl"></span>';
      var ico = b.querySelector(".ico");
      ico.textContent = a.icon;
      if (a.img) {
        var img = document.createElement("img");
        img.alt = "";
        img.onload = function () { ico.innerHTML = ""; ico.appendChild(img); };
        img.src = a.img + "&k=" + encodeURIComponent(TOKEN);
      }
      b.querySelector(".lbl").textContent = a.label;
      bind(b);
      box.appendChild(b);
    });
  }).catch(function () { toast("PC unreachable"); });
  }
  loadPadApps();

  document.querySelectorAll("#media button, #call button").forEach(bind);
  setupSeekBar();

  // Orologio (usa l'ora dell'Echo, funziona anche a PC spento)
  var DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function tick() {
    var d = new Date();
    var hh = (d.getHours() < 10 ? "0" : "") + d.getHours();
    var mm = (d.getMinutes() < 10 ? "0" : "") + d.getMinutes();
    document.getElementById("time").textContent = hh + ":" + mm;
    document.getElementById("btime").textContent = hh + ":" + mm;
    document.getElementById("date").textContent =
      DAYS[d.getDay()] + " " + d.getDate() + " " + MONTHS[d.getMonth()];
  }
  tick();
  setInterval(tick, 1000);
  poll();
  setInterval(poll, 2000);

