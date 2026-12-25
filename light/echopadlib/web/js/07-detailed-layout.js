  // ---- Modalita' dettagliata (24/11/2026) ----
  // A riposo: due colonne di dati dal vivo ai lati del centro; nell'hub una riga sopra e una sotto il centro.
  // Usa solo quello che la pagina riceve gia' (stato del PC, righe delle schede): niente richieste in piu'.
  var hudTemps = [], hudRows = {};
  function hudSub(id) {                         // la riga piccola della scheda dell'hub (meteo, sveglie...)
    var c = document.querySelector('.card[data-tab="' + id + '"] .csub');
    var t = c ? c.textContent.trim() : "";
    return t === "off" ? "" : t;
  }
  function hudRow(col, key, ico, label) {
    var r = hudRows[key];
    if (!r) {
      r = hudRows[key] = document.createElement("div");
      r.className = "hrow";
      r.innerHTML = '<span class="hi"></span><span class="ht"><div class="hl"></div><div class="hv"></div></span>';
      r.querySelector(".hi").innerHTML = tabIcon({ ico: ico });
      r.querySelector(".hl").textContent = label;
      document.getElementById(col).appendChild(r);
    }
    return r;
  }
  function hudSet(r, text) {
    r.style.display = text ? "" : "none";
    var v = r.querySelector(".hv");
    if (v.textContent !== text) v.textContent = text;
  }
  function renderHud(s) {
    if (!document.body.classList.contains("detailed")) return;
    var m = (s && s.media) || {}, t = (s && s.temps) || {};
    var on = m.title && (m.status === "playing" || m.status === "paused");
    // colonna sinistra: il tempo e le cose da ricordare
    hudSet(hudRow("hudl", "wx", "weather", "Weather"), hudSub("weather"));
    hudSet(hudRow("hudl", "tm", "timers", "Next"), hudSub("timers"));
    hudSet(hudRow("hudl", "ag", "cal", "Agenda"), hudSub("agenda"));
    hudSet(hudRow("hudl", "nt", "notif", "Notifications"), s && s.notif ? (s.notif.unread ? s.notif.unread + " new" : "All read") : "");
    // colonna destra: musica, PC, giochi
    var mr = hudRow("hudr", "mu", "music", m.status === "paused" ? "Paused" : "Playing");
    if (!mr.querySelector(".hb")) { var hb = document.createElement("div"); hb.className = "hb"; hb.innerHTML = "<i></i>"; mr.querySelector(".ht").appendChild(hb); }
    mr.querySelector(".hl").textContent = m.status === "paused" ? "Paused" : "Playing";
    hudSet(mr, on ? m.title + (m.artist ? " · " + m.artist : "") : "");
    var pr = hudRow("hudr", "pc", "pc", "CPU · GPU");
    if (!pr.querySelector("canvas")) { var cv = document.createElement("canvas"); pr.querySelector(".ht").appendChild(cv); }
    if (t.cpu != null) {
      hudTemps.push([t.cpu, t.gpu]);
      if (hudTemps.length > 120) hudTemps.shift();
    }
    hudSet(pr, t.cpu != null ? t.cpu + "°  ·  " + (t.gpu != null ? t.gpu + "°" : "–") + (t.use != null ? "  ·  " + t.use + "%" : "") : "");
    hudSpark(pr.querySelector("canvas"));
    hudSet(hudRow("hudr", "gm", "game", "Games today"), hudSub("games"));
    hudSet(hudRow("hudr", "in", "info", "PC status"), hudSub("info"));
    // hub: una riga sopra e una sotto il centro
    var top = t.cpu != null ? "CPU " + t.cpu + "°  ·  GPU " + (t.gpu != null ? t.gpu + "°" : "–") : "";
    var bot = hudSub("timers") || hudSub("agenda") || hudSub("weather");   // la canzone c'e' gia' nella barra
    if (document.getElementById("hudtop").textContent !== top) document.getElementById("hudtop").textContent = top;
    if (document.getElementById("hudbot").textContent !== bot) document.getElementById("hudbot").textContent = bot;
  }
  // mini grafico delle temperature (ultimi ~2-4 minuti): CPU nel colore del tema, GPU in verde
  function hudSpark(cv) {
    if (!cv || hudTemps.length < 2) return;
    var w = cv.clientWidth, h = cv.clientHeight;
    if (!w) return;
    if (cv.width !== w) { cv.width = w; cv.height = h; }
    var ctx = cv.getContext("2d"), n = hudTemps.length, lo = 30, hi = 90;
    ctx.clearRect(0, 0, w, h);
    [[0, getComputedStyle(document.body).getPropertyValue("--jc").trim() || "#4fd1ff"], [1, "#6fdc8c"]].forEach(function (k) {
      ctx.strokeStyle = k[1]; ctx.lineWidth = 1.5; ctx.globalAlpha = k[0] ? .7 : 1;
      ctx.beginPath();
      hudTemps.forEach(function (p, i) {
        var v = p[k[0]]; if (v == null) return;
        var x = i / (n - 1) * (w - 2) + 1, y = h - 1 - (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo) * (h - 2);
        if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y);
      });
      ctx.stroke();
    });
    ctx.globalAlpha = 1;
  }
  // barra della canzone: una volta al secondo, con la posizione stimata della pagina
  setInterval(function () {
    var r = hudRows.mu;
    if (!r || !document.body.classList.contains("detailed")) return;
    var f = prog.len ? Math.max(0, Math.min(1, musPos() / prog.len)) : 0;
    r.querySelector(".hb i").style.transform = "scaleX(" + f.toFixed(3) + ")";
  }, 1000);
  function cardSub(id, text) {
    var c = document.querySelector('.card[data-tab="' + id + '"] .csub');
    if (c && c.textContent !== text) c.textContent = text;
  }

  // tocco lungo generico: onHold dopo ms millisecondi fermo, onTap se lo lasci prima
  function holdable(el, ms, onHold, onTap) {
    var h = null;
    function end() { if (h) { clearTimeout(h.timer); el.classList.remove("holding"); h = null; } }
    el.addEventListener("pointerdown", function (e) {
      end();
      h = { x: e.clientX, y: e.clientY, held: false };
      try { el.setPointerCapture(e.pointerId); } catch (err) {}
      el.classList.add("holding");
      h.timer = setTimeout(function () { if (h) { h.held = true; el.classList.remove("holding"); onHold(); } }, ms);
    });
    el.addEventListener("pointermove", function (e) {
      if (h && Math.abs(e.clientX - h.x) + Math.abs(e.clientY - h.y) > 14) end();
    });
    el.addEventListener("pointerup", function () {
      var tap = h && !h.held;
      end();
      if (tap && onTap) onTap();
    });
    el.addEventListener("pointercancel", end);
  }

