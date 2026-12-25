  // ---- aggiornamenti di EchoPad sul PC (01/12/2026): Settings -> Updates ----
  var pcUpd = { st: null, asked: "" };
  function renderPcUpdate() {
    var u = pcUpd.st || {}, v = document.getElementById("supv"), mode = cfg.pcUpdate || "auto";
    if (!v) return;
    var busy = u.state ? " · " + u.state + "…" : "";
    v.textContent = !u.installed ? "Version " + (u.version || "?") + " · not an installed copy: updates are off"
      : "Version " + u.version + (u.available ? " · version " + u.latest + " is ready" : u.checked ? " · up to date" : "") + busy;
    document.getElementById("supgo").classList.toggle("hidden", !u.available || !!u.state);
    document.getElementById("supchk").classList.toggle("hidden", !u.installed);
    document.querySelectorAll("#supm button").forEach(function (b) { b.classList.toggle("on", b.dataset.v === mode); });
    var off = lastStatus && lastStatus.offline;
    document.getElementById("suphint").textContent = u.error ? u.error
      : off ? "Offline mode is on: EchoPad doesn't look for updates."
      : mode === "auto" ? "EchoPad checks once a day and installs new versions by itself, then restarts (a few seconds)."
      : mode === "ask" ? "EchoPad checks once a day and tells you: then tap Update now."
      : "EchoPad never looks for updates. Install new versions by hand.";
  }
  function checkPcUpdate(s) {
    if (!s.pc_update) return;
    pcUpd.st = s.pc_update;
    renderPcUpdate();
    if (s.pc_update.available && (cfg.pcUpdate || "auto") === "ask" && pcUpd.asked !== s.pc_update.latest) {
      pcUpd.asked = s.pc_update.latest;
      toast("EchoPad " + s.pc_update.latest + " is out: Settings → Updates → Update now", true);
    }
  }
  document.getElementById("supchk").addEventListener("click", function () {
    toast("Checking…", true);
    api("/api/update/check", "POST").then(function (j) {
      if (j.update) { pcUpd.st = j.update; renderPcUpdate(); }
      toast(j.update && j.update.error ? j.update.error : j.update && j.update.available ? "EchoPad " + j.update.latest + " is ready"
            : "EchoPad is up to date", !(j.update && j.update.error));
    }).catch(function () { toast("PC unreachable"); });
  });
  document.getElementById("supgo").addEventListener("click", function () {
    api("/api/update/apply", "POST").then(function () { toast("Updating EchoPad: it restarts by itself", true); })
      .catch(function () { toast("PC unreachable"); });
  });
  document.querySelectorAll("#supm button").forEach(function (b) {
    b.addEventListener("click", function () { saveUi({ pcUpdate: b.dataset.v }); setTimeout(renderPcUpdate, 300); });
  });

  var pageVer = null;
  function render(s) {
    checkAppUpdate(s);
    checkPcUpdate(s);
    if ("assistant_installed" in s) setHasAssistant(s.assistant_installed);   // prima dei suoni delle sveglie
    if (typeof s.speaker === "boolean") setSpeaker(s.speaker);
    document.body.classList.toggle("demo", !!s.demo);
    renderHud(s);
    if (s.away && !s.demo) {           // uscito di casa col pannello aperto (Tailscale): al suo posto l'avviso con Control
      try { if (parent !== window && parent.ECHOPAD_PHONE) { parent.location.reload(); return; } } catch (e) {}
      location.reload(); return;
    }
    if (s.ver) {                       // EchoPad aggiornato sul PC: ricarica la pagina nuova
      if (!pageVer) pageVer = s.ver;
      else if (s.ver !== pageVer) {
        try { if (parent !== window && parent.ECHOPAD_PHONE) { parent.location.reload(); return; } } catch (e) {}
        location.reload(); return;
      }
    }
    document.getElementById("dot").classList.remove("off");
    lastStatusOk = Date.now();
    lastStatus = s;
    playWatch(s);
    deskWatch(s);
    if (s.rtauto && s.rtauto.at !== rtAutoSeen) {
      if (rtAutoSeen !== null && Date.now() / 1000 - s.rtauto.at < 30)
        toast("Routine " + s.rtauto.name + " started" + (s.rtauto.why === "game" ? " (game opened)" : " (scheduled)"), true);
      rtAutoSeen = s.rtauto.at;
    } else if (rtAutoSeen === null) rtAutoSeen = 0;
    var m = s.media || {};
    var icons = { playing: "▶️", paused: "⏸", stopped: "⏹" };
    setSource(m.source, icons[m.status] || "⏹");
    document.getElementById("title").textContent =
      m.status === "missing" ? "Install playerctl on the PC" :
      (m.title || "Nothing playing");
    document.getElementById("artist").innerHTML = m.artist ? "" : "&nbsp;";
    if (m.artist) document.getElementById("artist").textContent = m.artist;
    var v = document.getElementById("vol");
    v.textContent = s.volume == null ? "🔊 --%" : (s.muted ? "🔇 MUTED" : "🔊 " + s.volume + "%");
    v.classList.toggle("muted", !!s.muted);

    setPlayIcon(m.status === "playing");
    lastS = s;
    setHasAssistant(s.assistant_installed);
    document.body.classList.toggle("noadb", s.echo_adb === false);
    if (s.settings && s.settings.rev > cfgRev) { cfgRev = s.settings.rev; applyUi(s.settings.ui); }
    renderBar(s);
    renderModules(s.modules);
    notifStatus(s.notif);
    renderMusic(s);
    showAlert((s.temps && s.temps.alerts) || []);
    var dk = s.discord_keys || [];
    ["mute", "deafen", "leave"].forEach(function (k) {
      var b = document.querySelector('#call [data-a="dc_' + k + '"]');
      if (b) b.hidden = dk.indexOf(k) < 0;
    });
    document.getElementById("call").classList.toggle("hidden", !s.call || !dk.length);
    document.getElementById("middle").classList.toggle("incall", !!s.call && dk.length > 0);

    prog.playing = m.status === "playing";
    // subito dopo uno spostamento il lettore puo' riportare ancora la vecchia
    // posizione: per un attimo teniamo quella scelta dal dito
    if (Date.now() >= prog.holdUntil) {
      prog.pos = m.position;
      prog.len = m.length;
      prog.seekable = !!m.seekable;
      prog.at = Date.now();
    }
    drawProgress();
  }

  // Avviso temperatura: nascosto con un tocco, ricompare se la situazione cambia
  var hiddenAlert = "";
  function showAlert(alerts) {
    var box = document.getElementById("alert");
    var parts = alerts.map(function (a) { return a.split(" ")[0]; }).join(",");
    if (!alerts.length) { hiddenAlert = ""; box.classList.add("hidden"); return; }
    document.getElementById("alerttext").textContent = "⚠ " + alerts.join("  ·  ");
    box.classList.toggle("hidden", parts === hiddenAlert);
  }
  document.getElementById("alert").addEventListener("click", function () {
    var t = document.getElementById("alerttext").textContent.replace("⚠ ", "");
    hiddenAlert = t.split("  ·  ").map(function (a) { return a.split(" ")[0]; }).join(",");
    this.classList.add("hidden");
  });

  // Nome della schermata Echo: un tocco mostra l'acronimo intero per qualche secondo (24/11/2026)
  (function () {
    var t = document.getElementById("jtitle"), SHORT = "E.C.H.O.",
        LONG = "<b>E</b>nhanced <b>C</b>omputer &amp; <b>H</b>ouse <b>O</b>perator", back = 0;
    function show(full) {
      t.classList.add("swap");
      setTimeout(function () {
        t.classList.toggle("full", full);
        t.innerHTML = full ? LONG : SHORT;
        t.classList.remove("swap");
      }, aT(180));
    }
    t.addEventListener("click", function () {
      var full = !t.classList.contains("full");
      clearTimeout(back);
      show(full);
      if (full) back = setTimeout(function () { show(false); }, 6000);   // tempo per leggere: non segue la velocita delle animazioni
    });
  })();

  // Icona accanto al titolo: l'app o il sito che sta riproducendo
  var shownSource;
  function setSource(src, fallback) {
    var box = document.getElementById("state");
    var key = src || ("emoji:" + fallback);
    if (key === shownSource) return;
    shownSource = key;
    if (!src) { box.textContent = fallback; return; }
    var img = document.createElement("img");
    img.alt = "";
    img.onerror = function () { box.textContent = fallback; };
    img.src = src + "&k=" + encodeURIComponent(TOKEN);
    box.innerHTML = "";
    box.appendChild(img);
  }

  // Pulsante play/pausa: mostra cosa succede toccandolo
  var ICON_PLAY = '<svg viewBox="0 0 24 24"><path d="M7 4.9v14.2a1 1 0 0 0 1.53.85l11.1-7.1a1 1 0 0 0 0-1.7L8.53 4.05A1 1 0 0 0 7 4.9z"/></svg>';
  var ICON_PAUSE = '<svg viewBox="0 0 24 24"><rect x="5.5" y="4.5" width="4.6" height="15" rx="1.2"/><rect x="13.9" y="4.5" width="4.6" height="15" rx="1.2"/></svg>';
  var shownPlaying = null;
  function setPlayIcon(playing) {
    if (playing === shownPlaying) return;
    shownPlaying = playing;
    document.getElementById("pp").innerHTML = playing ? ICON_PAUSE : ICON_PLAY;
  }
  setPlayIcon(false);

  // Barra di avanzamento: tra un aggiornamento e l'altro avanza da sola
  var prog = { pos: null, len: null, playing: false, at: 0, holdUntil: 0 };
  var drag = null;  // frazione 0..1 mentre trascini, altrimenti null

  function fracFromEvent(e) {
    var r = document.getElementById("bar").getBoundingClientRect();
    return Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
  }

  function setupSeekBar() {
    var wrap = document.getElementById("barwrap");
    wrap.addEventListener("pointerdown", function (e) {
      if (!prog.len || !prog.seekable) return;
      drag = fracFromEvent(e);
      try { wrap.setPointerCapture(e.pointerId); } catch (err) {}
      wrap.classList.add("drag");
      drawProgress();
    });
    wrap.addEventListener("pointermove", function (e) {
      if (drag === null) return;
      drag = fracFromEvent(e);
      drawProgress();
    });
    wrap.addEventListener("pointerup", function () {
      if (drag === null) return;
      var target = drag * prog.len;
      drag = null;
      wrap.classList.remove("drag");
      prog.pos = target;
      prog.at = Date.now();
      prog.holdUntil = Date.now() + 1500;
      drawProgress();
      api("/api/seek?pos=" + target.toFixed(1), "POST")
        .then(function (j) { if (!j.ok) { prog.holdUntil = 0; toast(j.error || "Error"); } })
        .catch(function () { prog.holdUntil = 0; toast("PC unreachable"); });
    });
    wrap.addEventListener("pointercancel", function () {
      drag = null;
      wrap.classList.remove("drag");
      drawProgress();
    });
  }

  function fmtTime(sec) {
    sec = Math.max(0, Math.floor(sec));
    var h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    var ss = (s < 10 ? "0" : "") + s;
    if (h > 0) return h + ":" + (m < 10 ? "0" : "") + m + ":" + ss;
    return m + ":" + ss;
  }

  function drawProgress() {
    var box = document.getElementById("prog");
    if (prog.pos == null) { box.classList.add("hidden"); return; }
    box.classList.remove("hidden");
    box.classList.toggle("static", !prog.seekable);
    var pos = prog.pos;
    if (drag !== null) pos = drag * prog.len;
    else if (prog.playing) pos += (Date.now() - prog.at) / 1000;
    // senza durata: niente barra, solo il tempo trascorso
    document.getElementById("barwrap").style.display = prog.len ? "" : "none";
    if (!prog.len) { document.getElementById("times").textContent = fmtTime(pos); return; }
    pos = Math.min(pos, prog.len);
    var pct = (pos / prog.len * 100) + "%";
    document.getElementById("fill").style.width = pct;
    document.getElementById("knob").style.left = pct;
    document.getElementById("times").textContent = fmtTime(pos) + " / " + fmtTime(prog.len);
  }
  setInterval(drawProgress, 250);

  function act(id, el) {
    el.classList.add("hit");
    setTimeout(function () { el.classList.remove("hit"); }, aT(160));
    api("/api/action/" + encodeURIComponent(id), "POST")
      .then(function (j) {
        if (!j.ok) toast(j.error || "Error");
        if (j.status) render(j.status);
      })
      .catch(function () { toast("PC unreachable"); });
  }

  function bind(el) {
    el.addEventListener("click", function () { act(el.dataset.a, el); });
  }

  function poll() {
    api("/api/status").then(render).catch(function () {
      document.getElementById("dot").classList.add("off");
    });
  }

  // Voce: il PC manda un audio, l'Echo lo riproduce. Android vuole un tocco
  // sullo schermo prima di poter far suonare la pagina: il primo tocco la sblocca.
  // Gli audio vanno in fila: uno alla volta, nell'ordine in cui arrivano.
  var audioCtx = null, lastSpeech = null, speechQueue = [], speechBusy = false, curSpeech = null;
  function useAudio(ctx) {
    audioCtx = ctx;
    audioAt = Date.now();
    analyser = ctx.createAnalyser();
    analyser.fftSize = 512;
    analyser.connect(ctx.destination);
  }
  function unlockAudio() {
    var AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    if (!audioCtx) {
      useAudio(new AC());
      audioAt -= AUDIO_RENEW_MS - 60000;           // primo rinnovo dopo un minuto: vedi renewAudio
    }
    var s = audioCtx.createBufferSource();
    s.buffer = audioCtx.createBuffer(1, 1, 22050);
    s.connect(audioCtx.destination);
    s.start(0);
    keepAudioAwake();
    Promise.resolve(audioCtx.resume()).then(nextSpeech);
  }
  // 30/11/2026: dopo qualche secondo di silenzio l'uscita audio di Android si "addormenta" e il primo pezzo di
  // un suono si perde: il ding di Echo (0,23 s) a volte non si sentiva. Sul dispositivo che fa parlare Echo
  // un fruscio impercettibile (circa -90 dB) tiene l'uscita sempre sveglia.
  var keepSrc = null;
  function keepAudioAwake() {
    if (!audioCtx || keepSrc || !SPEAKER) return;
    var b = audioCtx.createBuffer(1, audioCtx.sampleRate, audioCtx.sampleRate), d = b.getChannelData(0);
    for (var i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * 0.00006;
    keepSrc = audioCtx.createBufferSource();
    keepSrc.buffer = b; keepSrc.loop = true;
    keepSrc.connect(audioCtx.destination);
    keepSrc.start(0);
  }
  // 12/12/2026: l'app sull'Echo si chiudeva da sola di notte (e da chiusa le sveglie non suonano). Con l'audio
  // sempre acceso, dopo 12 h 25 min Android 11 ha suonato 2^31 campioni (a 48 kHz), il suo contatore trabocca e
  // il sistema chiude l'app (SIGABRT in aaudio getBestTimestamp). Quindi ogni 6 ore l'audio riparte da zero,
  // quando non sta suonando niente. Prima si apre quello nuovo e si controlla che vada: solo allora si chiude il
  // vecchio (dove serve un tocco per sbloccarlo, per esempio sull'iPhone, resta quello di prima).
  // Un rinnovo anche un minuto dopo ogni caricamento: ricaricando la pagina Android riusa il flusso audio di
  // prima e il suo conteggio continua (misurato: 20 minuti di campioni con la pagina aperta da 14 secondi).
  var audioAt = 0, audioRenewing = false, AUDIO_RENEW_MS = 6 * 3600000, AUDIO_FORCE_MS = 11 * 3600000;
  function renewAudio() {
    var age = Date.now() - audioAt;
    if (!audioCtx || audioRenewing || audioCtx.state !== "running" || age < AUDIO_RENEW_MS) return;
    if ((speechBusy || speechQueue.length || alm.src || alm.cur) && age < AUDIO_FORCE_MS) return;
    audioRenewing = true;
    var old = audioCtx, next = new (window.AudioContext || window.webkitAudioContext)();
    Promise.resolve(next.resume()).catch(function () {});
    setTimeout(function () {
      audioRenewing = false;
      var busy = speechBusy || speechQueue.length || alm.src || alm.cur;
      if (next.state !== "running" || audioCtx !== old || (busy && age < AUDIO_FORCE_MS)) { next.close(); return; }
      if (keepSrc) { try { keepSrc.stop(); } catch (e) {} keepSrc = null; }
      useAudio(next);
      keepAudioAwake();
      old.close();
    }, 1500);
  }
  setInterval(renewAudio, 60000);
  document.addEventListener("pointerdown", unlockAudio, true);

  // Il PC simula un tocco (ADB) cosi' l'audio si sblocca senza toccare lo schermo
  var unlockWarned = false;
  function requestUnlock() {
    if (audioCtx && audioCtx.state === "running") return;
    // nell'app Android l'audio parte senza tocchi: niente tocco finto via ADB (finirebbe sul pannello)
    if (window.EchoPadApp) { unlockAudio(); return; }
    api("/api/unlock-audio", "POST").then(function (j) {
      if (!j.ok && !unlockWarned) { unlockWarned = true; toast(j.error || "Audio unlock failed"); }
    }).catch(function () {});
  }
  // la voce di Echo la riproduce solo la pagina dell'Echo: sul PC EchoPad si apre su 127.0.0.1
  // (pannello di EchoPad Control o browser) e altrimenti Echo parlerebbe due volte
  var IS_ECHO = !/^(127\.0\.0\.1|localhost|\[::1\])$/.test(location.hostname);
  document.body.classList.toggle("islocal", !IS_ECHO);
