  // ---- Scheda Music ----
  // Dati veri dalla pagina di YouTube Music (script di Violentmonkey); testi da LRCLIB o da YouTube Music.
  var ICON_VOL = '<svg viewBox="0 0 24 24"><path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
  var ICON_MUTED = '<svg viewBox="0 0 24 24"><path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16 9l5 6M21 9l-5 6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
  var mus = { key: null, lyr: null, line: -1, qrev: -1, tab: "lyrics", art: null, vol: null, volHold: 0,
              userScroll: 0, playing: null, muted: null };
  function musicCmd(cmd, extra) {
    var qs = "/api/music/cmd?cmd=" + cmd;
    Object.keys(extra || {}).forEach(function (k) { qs += "&" + k + "=" + encodeURIComponent(extra[k]); });
    api(qs, "POST").then(function (j) { if (!j.ok) toast(j.error || "Error"); setTimeout(poll, 350); })
      .catch(function () { toast("PC unreachable"); });
  }
  // cursore generico (barra della canzone e volume): onMove mentre trascini, onDone quando lasci
  function makeSlider(el, onMove, onDone) {
    var drag = false;
    function frac(e) { var r = el.querySelector(".mtrack").getBoundingClientRect(); return Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)); }
    el.addEventListener("pointerdown", function (e) {
      drag = true; el.classList.add("drag");
      try { el.setPointerCapture(e.pointerId); } catch (err) {}
      onMove(frac(e));
    });
    el.addEventListener("pointermove", function (e) { if (drag) onMove(frac(e)); });
    el.addEventListener("pointerup", function (e) { if (!drag) return; drag = false; el.classList.remove("drag"); onDone(frac(e)); });
    el.addEventListener("pointercancel", function () { drag = false; el.classList.remove("drag"); });
    return { dragging: function () { return drag; } };
  }
  function setSlider(el, f) {
    f = Math.max(0, Math.min(1, f || 0));
    el.querySelector(".mfill").style.width = (f * 100) + "%";
    el.querySelector(".mknob").style.left = (f * 100) + "%";
  }
  var mSeek = document.getElementById("mseek"), mVol = document.getElementById("mvol"), mSeekDrag = null;
  var seekSl = makeSlider(mSeek, function (f) {
    if (!prog.len) return;
    mSeekDrag = f; setSlider(mSeek, f); setText("mcur", fmtTime(f * prog.len));
  }, function (f) {
    if (!prog.len || !prog.seekable) { mSeekDrag = null; return; }
    var target = f * prog.len;
    mSeekDrag = null;
    prog.pos = target; prog.at = Date.now(); prog.holdUntil = Date.now() + 1500;
    api("/api/seek?pos=" + target.toFixed(1), "POST").catch(function () { toast("PC unreachable"); });
  });
  var volSl = makeSlider(mVol, function (f) {
    mus.vol = Math.round(f * 100); mus.volHold = Date.now() + 2000; setSlider(mVol, f); setText("mvval", mus.vol + "%");
  }, function (f) {
    mus.vol = Math.round(f * 100); mus.volHold = Date.now() + 2000;
    musicCmd("volume", { value: mus.vol });
  });
  function musPos() {
    var pos = prog.pos || 0;
    if (prog.playing) pos += (Date.now() - prog.at) / 1000;
    return prog.len ? Math.min(pos, prog.len) : pos;
  }
  // copertina che non si carica (indirizzo scaduto, lettore senza immagini): si torna alla nota
  document.getElementById("martimg").addEventListener("error", function () { this.removeAttribute("src"); });
  // scheda Music nell'hub (19/12/2026): titolo della canzone e una barra sottile che avanza
  var musCard = { on: false };
  function musicCard(m) {
    var card = document.querySelector('.card[data-tab="music"]');
    if (!card) return;
    if (m) {
      musCard.on = !!(m.title && (m.status === "playing" || m.status === "paused"));
      var sub = card.querySelector(".csub");
      if (sub.textContent !== "off") cardSub("music", musCard.on ? (m.status === "paused" ? "❚❚ " : "") + m.title : "");
    }
    var bar = card.querySelector(".cbar");
    if (!bar) {
      bar = document.createElement("i"); bar.className = "cbar"; bar.innerHTML = "<b></b>";
      card.querySelector(".cmain").appendChild(bar);
    }
    var show = musCard.on && !card.classList.contains("off") && prog.len > 0;
    bar.classList.toggle("on", show);
    if (show) bar.firstChild.style.transform = "scaleX(" + Math.max(0, Math.min(1, musPos() / prog.len)).toFixed(3) + ")";
  }
  setInterval(function () { if (ui.mode === "hub" && musCard.on) musicCard(); }, 1000);
  function renderMusic(s) {
    var m = s.media || {};
    var on = m.title && (m.status === "playing" || m.status === "paused");
    musicCard(m);
    setText("mtitle", on ? m.title : "Nothing playing");
    setText("martist", on ? (m.artist || "") : (m.status === "none" ? "Play some music on the PC" : ""));
    setText("malbum", on && m.album ? m.album : "");
    // piattaforma (24/11/2026): YouTube Music, Spotify, Spotify Web, Mornye... e i tasti che funzionano li'
    // con l'icona del lettore (07/12/2026): Mornye, Spotify... (YouTube Music nel browser: quella del sito)
    var plat = document.getElementById("mplat"), platKey = on && m.label ? m.label + "|" + (m.source || "") : "";
    if (plat.dataset.k !== platKey) {
      plat.dataset.k = platKey;
      plat.innerHTML = "";
      if (platKey) {
        if (m.source) {
          var pi = document.createElement("img");
          pi.alt = ""; pi.onerror = function () { this.remove(); };
          pi.src = m.source + "&k=" + encodeURIComponent(TOKEN);
          plat.appendChild(pi);
        }
        plat.appendChild(document.createTextNode("on " + m.label));
      }
    }
    var caps = m.caps || [], cap = function (c) { return caps.indexOf(c) >= 0; };
    document.getElementById("mrate").classList.toggle("hidden", on && !cap("like"));
    ["queue", "lists"].forEach(function (t) {
      var b = document.querySelector('#mtabs button[data-t="' + t + '"]');
      b.classList.toggle("hidden", !cap(t));
      if (!cap(t) && mus.tab === t) document.querySelector('#mtabs button[data-t="lyrics"]').click();
    });
    var ft = document.getElementById("mftitle"), ftKey = on ? m.title + "|" + (m.artist || "") : "";
    if (ft.dataset.k !== ftKey) {
      ft.dataset.k = ftKey;
      ft.innerHTML = "";
      if (on) { ft.appendChild(el("b", "", m.title)); if (m.artist) ft.appendChild(document.createTextNode("  ·  " + m.artist)); }
    }
    var art = on ? (m.art || "") : "";
    if (art !== mus.art) { mus.art = art; var im = document.getElementById("martimg"); if (art) im.src = art; else im.removeAttribute("src"); }
    var playing = m.status === "playing";
    if (playing !== mus.playing) { mus.playing = playing; document.getElementById("mplay").innerHTML = playing ? ICON_PAUSE : ICON_PLAY; }
    document.getElementById("mlike").classList.toggle("on", m.like === "LIKE");
    document.getElementById("mdislike").classList.toggle("on", m.like === "DISLIKE");
    var rep = document.getElementById("mrep");
    rep.classList.toggle("on", m.repeat === "ALL" || m.repeat === "ONE");
    rep.classList.toggle("one", m.repeat === "ONE");
    mus.shufKnown = typeof m.shuffle === "boolean";
    if (Date.now() > mus.shufHold) document.getElementById("mshuf").classList.toggle("on", m.shuffle === true);
    [["mlike", "like"], ["mdislike", "like"], ["mshuf", "shuffle"], ["mrep", "repeat"]].forEach(function (b) {
      document.getElementById(b[0]).classList.toggle("dim", !cap(b[1]));
    });
    if (Date.now() > mus.volHold && s.volume != null) { mus.vol = s.volume; setSlider(mVol, s.volume / 100); setText("mvval", s.volume + "%"); }
    if (!!s.muted !== mus.muted) { mus.muted = !!s.muted; document.getElementById("mmute").innerHTML = s.muted ? ICON_MUTED : ICON_VOL; }
    document.getElementById("mmute").classList.toggle("on", !!s.muted);
    if (m.key && cap("lyrics") && m.key !== mus.key) { mus.key = m.key; mus.line = -1; loadLyrics(); }
    if (!(m.key && cap("lyrics")) && mus.key !== "none") { mus.key = "none"; mus.lyr = null; drawLyrics(); }
    // Mornye (12/12/2026): senza abbinamento coda e playlist si vedono soltanto
    mus.connect = !!(on && m.connect);
    if (m.qrev != null && (m.qrev !== mus.qrev || mus.connect !== mus.qcon)) {
      var other = m.platform !== mus.plat;
      mus.qrev = m.qrev; mus.qcon = mus.connect; mus.plat = m.platform;
      loadQueue();
      if (mus.tab === "lists" || other) loadLists();
    }
  }
  function loadLyrics() {
    var key = mus.key;
    api("/api/music/lyrics").then(function (d) {
      if (key !== mus.key) return;
      mus.lyr = d; mus.line = -1; drawLyrics();
      if (d.status === "loading" || d.key !== key) setTimeout(function () { if (key === mus.key) loadLyrics(); }, 1500);
    }).catch(function () {});
  }
  function drawLyrics() {
    var box = document.getElementById("mlyrics"), d = mus.lyr;
    box.innerHTML = "";
    setText("msrc", d && d.source ? d.source : "");
    if (!d || mus.key === "none") { box.appendChild(el("div", "mmsg", "Lyrics appear when a song is playing on the PC")); return; }
    if (d.status === "loading") { box.appendChild(el("div", "mmsg", "Looking for lyrics…")); return; }
    if (d.status === "instrumental") { box.appendChild(el("div", "mmsg", "♪ Instrumental")); return; }
    if (d.status === "plain") { box.appendChild(el("div", "mplain", d.plain || "")); return; }
    if (d.status !== "synced" || !(d.lines || []).length) { box.appendChild(el("div", "mmsg", "No lyrics found")); return; }
    d.lines.forEach(function (l, i) {
      var r = el("div", "ml" + (l[1] ? "" : " gap"), l[1] || "");
      r.addEventListener("click", function () {   // tocca una riga: la canzone salta li'
        prog.pos = l[0]; prog.at = Date.now(); prog.holdUntil = Date.now() + 1500;
        api("/api/seek?pos=" + l[0].toFixed(1), "POST").catch(function () {});
      });
      box.appendChild(r);
    });
  }
  ["pointerdown", "wheel"].forEach(function (ev) {
    document.getElementById("mlyrics").addEventListener(ev, function () { mus.userScroll = Date.now() + 4000; });
  });
  function loadQueue() {
    api("/api/music/queue").then(function (d) {
      var box = document.getElementById("mqueue"), selEl = null;
      box.innerHTML = "";
      connectRow(box);
      (d.items || []).forEach(function (it) {
        var r = el("div", "mq" + (it.sel ? " sel" : ""));
        var im = el("img"); im.alt = ""; im.loading = "lazy"; if (it.thumb) im.src = it.thumb; r.appendChild(im);
        var t = el("div", "mqt"); t.appendChild(el("div", "mqn", it.title)); t.appendChild(el("div", "mqa", it.artist)); r.appendChild(t);
        r.appendChild(el("div", "mqd", it.dur));
        r.addEventListener("click", function () {
          if (mus.connect) { openPair(); return; }
          musicCmd("playqueue", { index: it.i });
        });
        box.appendChild(r);
        if (it.sel) selEl = r;
      });
      if (!box.children.length) box.appendChild(el("div", "mmsg", "The queue is empty"));
      if (selEl && mus.tab === "queue") box.scrollTop = Math.max(0, selEl.offsetTop - box.clientHeight * 0.3);
    }).catch(function () {});
  }
  // ---- collegare Mornye (12/12/2026): si abbina una volta, con il codice di 6 cifre che Mornye mostra sul PC
  var pairCode = "";
  function connectRow(box) {
    if (!mus.connect) return;
    var r = el("div", "mpl mcon");
    r.appendChild(el("div", "mpi", "🔗"));
    r.appendChild(el("div", "mpn", "Connect Mornye to use these"));
    r.appendChild(el("div", "mps", "once, with a code"));
    r.addEventListener("click", openPair);
    box.appendChild(r);
  }
  function drawPair(msg) {
    var out = "";
    for (var i = 0; i < 6; i++) out += '<i class="' + (i < pairCode.length ? "on" : "") + '">' + (pairCode[i] || "") + "</i>";
    document.getElementById("mpcode").innerHTML = out;
    if (msg != null) setText("mpmsg", msg);
  }
  function openPair() {
    pairCode = ""; drawPair("");
    document.getElementById("mpair").classList.add("open");
  }
  function closePair() { document.getElementById("mpair").classList.remove("open"); }
  (function () {
    var keys = document.getElementById("mpkeys");
    ["1", "2", "3", "4", "5", "6", "7", "8", "9", "✕", "0", "⌫"].forEach(function (k) {
      var b = el("button", "", k);
      b.addEventListener("click", function () {
        if (k === "✕") { closePair(); return; }
        if (mus.pairing) return;
        if (k === "⌫") { pairCode = pairCode.slice(0, -1); drawPair(""); return; }
        if (pairCode.length >= 6) return;
        pairCode += k; drawPair("");
        if (pairCode.length < 6) return;
        mus.pairing = true; drawPair("Connecting…");
        fetch("/api/music/mornye", { method: "POST", headers: { "X-Token": TOKEN, "Content-Type": "application/json" },
                                     body: JSON.stringify({ code: pairCode }) })
          .then(function (r) { return r.json(); }).then(function (j) {
            mus.pairing = false;
            if (j.ok) { closePair(); toast("Mornye connected", true); poll(); return; }
            pairCode = ""; drawPair(j.error || "Error");
          }).catch(function () { mus.pairing = false; pairCode = ""; drawPair("PC unreachable"); });
      });
      keys.appendChild(b);
    });
    document.getElementById("mpair").addEventListener("click", function (e) { if (e.target === this) closePair(); });
  })();
  // playlist: le tue (playlists.txt di Echo) e quelle della libreria di YouTube Music
  function loadLists() {
    api("/api/music/playlists").then(function (d) {
      var box = document.getElementById("mlists");
      box.innerHTML = "";
      connectRow(box);
      (d.items || []).forEach(function (pl) {
        var r = el("div", "mpl" + (pl.list === d.current ? " cur" : ""));
        r.appendChild(el("div", "mpi", pl.list === d.current ? "▶" : "♫"));
        r.appendChild(el("div", "mpn", pl.name));
        r.appendChild(el("div", "mps", pl.src));
        r.addEventListener("click", function () {
          if (mus.connect) { openPair(); return; }
          musicCmd("openlist", { list: pl.list });
          toast("Starting " + pl.name);
          setTimeout(loadLists, 6000);
        });
        box.appendChild(r);
      });
      if (!box.children.length) box.appendChild(el("div", "mmsg", "No playlists yet"));
    }).catch(function () {});
  }
  function musicTick() {
    if (ui.mode !== "music") return;
    var pos = musPos();
    if (mSeekDrag === null) {
      setSlider(mSeek, prog.len ? pos / prog.len : 0);
      setText("mcur", fmtTime(pos));
    }
    setText("mdur", prog.len ? fmtTime(prog.len) : "0:00");
    var d = mus.lyr;
    if (!d || d.status !== "synced" || mus.tab !== "lyrics") return;
    var lines = d.lines, idx = -1;
    for (var i = 0; i < lines.length; i++) { if (lines[i][0] <= pos + 0.3) idx = i; else break; }
    if (idx === mus.line) return;
    var box = document.getElementById("mlyrics");
    if (mus.line >= 0 && box.children[mus.line]) box.children[mus.line].classList.remove("cur");
    mus.line = idx;
    var cur = box.children[idx];
    if (!cur) return;
    cur.classList.add("cur");
    if (Date.now() > mus.userScroll) box.scrollTo({ top: Math.max(0, cur.offsetTop - box.clientHeight * 0.38), behavior: "smooth" });
  }
  setInterval(musicTick, 250);
  // schermo intero del testo (pulsante ⤢): nasconde la colonna sinistra, il testo diventa grande
  var FULL_ON = document.getElementById("mfull").innerHTML;
  var FULL_OFF = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/></svg>';
  document.getElementById("mfull").addEventListener("click", function () {
    var full = !document.getElementById("music").classList.contains("lyfull");
    document.getElementById("music").classList.toggle("lyfull", full);
    this.innerHTML = full ? FULL_OFF : FULL_ON;
    if (full && mus.tab !== "lyrics") document.querySelector('#mtabs button[data-t="lyrics"]').click();
    mus.line = -1; mus.userScroll = 0;            // ricentra subito la riga in corso
  });
  document.querySelectorAll("#mtabs button[data-t]").forEach(function (b) {
    b.addEventListener("click", function () {
      mus.tab = b.dataset.t;
      document.querySelectorAll("#mtabs button").forEach(function (o) { o.classList.toggle("on", o === b); });
      document.getElementById("mlyrics").classList.toggle("hidden", mus.tab !== "lyrics");
      document.getElementById("mqueue").classList.toggle("hidden", mus.tab !== "queue");
      document.getElementById("mlists").classList.toggle("hidden", mus.tab !== "lists");
      mus.line = -1;
      if (mus.tab === "queue") loadQueue();
      if (mus.tab === "lists") loadLists();
    });
  });
  document.getElementById("mplay").addEventListener("click", function () { act("play_pause", this); });
  document.getElementById("mprev").addEventListener("click", function () { act("prev", this); });
  document.getElementById("mnext").addEventListener("click", function () { act("next", this); });
  document.getElementById("mmute").addEventListener("click", function () { act("mute", this); });
  mus.shufHold = 0;
  document.getElementById("mshuf").addEventListener("click", function () {
    if (mus.connect) { openPair(); return; }
    var b = this, on = !b.classList.contains("on");
    musicCmd("shuffle");
    // con lo script vecchio (senza lo stato del casuale) non so se si e' acceso: niente previsione
    if (mus.shufKnown) { b.classList.toggle("on", on); mus.shufHold = Date.now() + 1500; toast(on ? "Shuffle on" : "Shuffle off", true); }
    else toast("Queue shuffled", true);
  });
  document.getElementById("mrep").addEventListener("click", function () {
    if (mus.connect) { openPair(); return; }
    musicCmd("repeat");
  });
  document.getElementById("mlike").addEventListener("click", function () { musicCmd("like"); });
  document.getElementById("mdislike").addEventListener("click", function () { musicCmd("dislike"); });
  document.getElementById("bsong").addEventListener("click", function () {
    if (ui.mode === "rest") return;
    if (mods.music === false) { toast("Music is off: hold ⏻ in the hub to turn it on"); return; }
    setMode("music");
  });

  // "Clear all": il primo tocco chiede conferma, il secondo (entro 3 s) cancella l'elenco
  var nclear = document.getElementById("nclear"), clearTimer = null;
  nclear.addEventListener("click", function () {
    if (!nclear.classList.contains("armed")) {
      nclear.classList.add("armed");
      nclear.textContent = "Tap again";
      clearTimer = setTimeout(function () { nclear.classList.remove("armed"); nclear.textContent = "Clear all"; }, 3000);
      return;
    }
    clearTimeout(clearTimer);
    nclear.classList.remove("armed");
    nclear.textContent = "Clear all";
    notif.items = [];
    renderNotif();
    api("/api/notifications/clear", "POST").catch(function () {});
  });
  setInterval(function () { if (ui.mode === "notif" || npop.classList.contains("open")) renderNotif(); }, 30000);
  // il tocco fuori che chiude un riquadro della barra lo chiude e basta: non arriva alla scheda sotto
  var swallowClick = false;
  document.addEventListener("pointerdown", function (e) {
    ui.last = Date.now();
    var shut = false;
    if (npop.classList.contains("open") && !e.target.closest("#npop, #bbell")) { closeBell(); shut = !e.target.closest("#sbar"); }
    if (cpop.classList.contains("open") && !e.target.closest("#cpop, #bcpu")) { closeCpu(); shut = shut || !e.target.closest("#sbar"); }
    if (shut) { swallowClick = true; e.stopPropagation(); }
  }, true);
  document.addEventListener("click", function (e) {
    if (swallowClick) { swallowClick = false; e.stopPropagation(); e.preventDefault(); }
  }, true);
  document.addEventListener("pointerup", function () { setTimeout(function () { swallowClick = false; }, 400); }, true);
  // chi usa la CPU: il riquadro si aggiorna ogni 2 s finche' e' aperto
  var cpop = document.getElementById("cpop");
  function closeCpu() { cpop.classList.remove("open"); document.getElementById("bcpu").classList.remove("on"); }
  function loadCpu() {
    api("/api/procs").then(function (d) {
      setText("cptot", d.total != null ? d.total + "% total" : "");
      var mx = Math.max(10, d.procs.length ? d.procs[0].cpu : 0);
      document.getElementById("cplist").innerHTML = d.procs.map(function (p) {
        return '<div class="cpr"><span>' + esc(p.name) + (p.n > 1 ? "<small>×" + p.n + "</small>" : "") + '</span>' +
               '<div class="bar"><i style="width:' + Math.min(100, p.cpu / mx * 100).toFixed(0) + '%"></i></div>' +
               '<b>' + p.cpu.toFixed(1) + '%</b><em>' + (p.mem >= 1024 ? (p.mem / 1024).toFixed(1) + " GB" : p.mem + " MB") + '</em></div>';
      }).join("");
    }).catch(function () {});
  }
  document.getElementById("bcpu").addEventListener("click", function (e) {
    e.stopPropagation();
    if (cpop.classList.contains("open")) { closeCpu(); return; }
    closeBell();
    cpop.classList.add("open");
    this.classList.add("on");
    if (!document.getElementById("cplist").innerHTML) document.getElementById("cplist").innerHTML = '<div class="shint">Measuring…</div>';
    loadCpu();
  });
  setInterval(function () { if (cpop.classList.contains("open")) loadCpu(); }, 2000);
  setInterval(function () {
    if (ui.mode === "hub" && Date.now() - ui.last > IDLE_MS) powerDown();
  }, 5000);

  // Barra in basso: canzone, OBS, temperature, uso CPU
  function renderBar(s) {
    var m = s.media || {};
    var on = m.title && (m.status === "playing" || m.status === "paused");
    var song = on ? m.title + (m.artist ? "  ·  " + m.artist : "") : "—";
    var st = document.getElementById("bsongt");
    if (st.textContent !== song) st.textContent = song;
    document.getElementById("bsong").classList.toggle("paused", m.status === "paused");
    var t = s.temps || {};
    document.getElementById("btcpu").textContent = t.cpu == null ? "--°C" : t.cpu + "°C";
    document.getElementById("btgpu").textContent = t.gpu == null ? "--°C" : t.gpu + "°C";
    document.getElementById("bcpuv").textContent = t.use == null ? "--%" : t.use + "%";
    document.getElementById("bobsd").className = s.obs === true ? "rec" : s.obs === false ? "idle" : "";
    if (s.build) setText("bbuild", s.demo ? "DEMO · NOTHING HAPPENS" : "build " + s.build);
    if (mods.pad !== false) cardSub("pad", on ? (m.status === "paused" ? "⏸ " : "▶ ") + m.title : "");
  }

  function assistantTimers() {
    clearInterval(jTimer);
    clearInterval(centerTimer);
    jTimer = setInterval(pollAssistant, reactorVisible() || ui.mode === "timers" ? 2000 : 15000);
    if (reactorVisible()) {
      updateCenter();
      centerTimer = setInterval(updateCenter, 250);
    }
  }
  function startRing() {
    if (ringRunning || !reactorVisible()) return;
    ringRunning = true;
    requestAnimationFrame(ringFrame);
  }
  window.addEventListener("resize", function () {
    placeReactor(); layoutCards();
    requestAnimationFrame(function () { placeReactor(); layoutCards(); });   // su iPhone le misure arrivano un attimo dopo
  });

  function jAgo(sec) {
    if (sec < 20) return "live";
    if (sec < 90) return "updated " + Math.round(sec) + " s ago";
    if (sec < 5400) return "updated " + Math.round(sec / 60) + " min ago";
    return "updated " + Math.round(sec / 3600) + " h ago";
  }

