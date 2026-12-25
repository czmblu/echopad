  // ---- Telecomando (30/11/2026) ----
  // Il pannello dentro EchoPad Control (aperto sul PC con ?remote=1) dice al PC quale scheda apre; le pagine
  // degli altri dispositivi aspettano (/api/nav, attesa lunga) e aprono la stessa, se "Follow the PC" e' On.
  var REMOTE = !IS_ECHO && /[?&]remote=1(&|$)/.test(location.search), navSeq = -1;
  function followPref() { try { return localStorage.getItem("echopad.follow") !== "off"; } catch (e) { return true; } }
  function sendNav(m) {
    if (REMOTE) fetch("/api/nav?mode=" + encodeURIComponent(m), { method: "POST", headers: { "X-Token": TOKEN } }).catch(function () {});
  }
  function whenIdle(fn) { if (ui.igniting) setTimeout(function () { whenIdle(fn); }, 100); else fn(); }
  function applyNav(m) {
    if (!followPref() || !m) return;
    var known = m === "rest" || m === "hub" || m === "settings" || m === "credits" ||
                TABS.some(function (t) { return t.id === m && tabAvail(t); });
    if (!known) return;
    whenIdle(function () {
      if (m === ui.mode) return;
      if (m === "rest") { if (ui.mode !== "hub") setMode("hub"); powerDown(); return; }
      if (ui.mode === "rest") {                          // dal riposo: prima l'accensione, poi la scheda
        ignite();
        if (m !== "hub") whenIdle(function () { setMode(m); });
        return;
      }
      setMode(m);
    });
  }
  function navLoop() {
    api("/api/nav?after=" + navSeq).then(function (j) {
      var fresh = navSeq >= 0 && j.seq !== navSeq && j.now - j.t < 10;   // all'apertura si ignora quello vecchio
      navSeq = j.seq;
      if (fresh) applyNav(j.mode);
      navLoop();
    }).catch(function () { setTimeout(navLoop, 3000); });
  }
  // chi fa sentire la voce di Echo (24/11/2026): lo dice il PC (campo "speaker" di /api/status), ma ogni
  // dispositivo puo' scegliere da Settings -> Connect (salvato solo su quel dispositivo)
  var SPEAKER = false, speechRunning = false;
  function speakerPref() { try { return localStorage.getItem("echopad.speaker") || "auto"; } catch (e) { return "auto"; } }
  (function () {          // web app: il manifest porta il codice, cosi' l'icona sulla Home apre gia' collegata
    var l = document.createElement("link");
    l.rel = "manifest"; l.href = "/manifest.webmanifest?k=" + encodeURIComponent(TOKEN);
    document.head.appendChild(l);
  })();
  function setSpeaker(fromPc) {
    var p = speakerPref(), v = p === "on" ? true : p === "off" ? false : !!fromPc;
    if (v === SPEAKER) return;
    SPEAKER = v;
    if (!v && keepSrc) { try { keepSrc.stop(); } catch (e) {} keepSrc = null; }
    if (v) {
      setTimeout(requestUnlock, 1500);
      keepAudioAwake();
      loadAlarmSounds();
      if (!speechRunning) { speechRunning = true; speechLoop(); }   // un ciclo solo: si ferma da se' se v diventa falso
    }
  }

  // ogni audio in fila si scarica subito, cosi' tra un pezzo e l'altro non c'e' pausa
  function queueSpeech(id) {
    var item = { id: id };
    item.data = fetch("/speech?id=" + id + "&k=" + encodeURIComponent(TOKEN))
      .then(function (r) { if (!r.ok) throw new Error(); return r.arrayBuffer(); });
    item.data.catch(function () {});
    speechQueue.push(item);
  }

  function nextSpeech() {
    if (speechBusy || !speechQueue.length) return;
    if (!audioCtx || audioCtx.state !== "running") {
      requestUnlock();
      toast("Tap the screen to hear Echo");
      return;
    }
    speechBusy = true;
    var item = speechQueue.shift();
    function done() { speechBusy = false; jPlaying = false; nextSpeech(); }
    item.data
      .then(function (buf) {
        audioCtx.decodeAudioData(buf, function (decoded) {
          var src = audioCtx.createBufferSource();
          src.buffer = decoded;
          src.connect(analyser || audioCtx.destination);
          src.onended = function () { if (curSpeech === src) curSpeech = null; done(); };
          curSpeech = src;
          jPlaying = true;
          src.start(0);
        }, function () { toast("Audio error"); done(); });
      })
      .catch(function () { done(); });
  }

  // L'Echo resta "in linea": il PC risponde appena c'e' un audio nuovo.
  function speechLoop() {
    if (!SPEAKER) { speechRunning = false; return; }
    var after = lastSpeech === null ? -1 : lastSpeech;
    api("/api/speech?after=" + after).then(function (j) {
      if (lastSpeech !== null && j.id > lastSpeech) {
        // "from": il primo audio che il PC ha ancora (dopo un riavvio di EchoPad nessuno: niente richieste a vuoto)
        for (var i = Math.max(lastSpeech + 1, j.id - 7, j.from || 0); i <= j.id; i++) queueSpeech(i);
        nextSpeech();
      }
      lastSpeech = j.id;
      speechLoop();
    }).catch(function () { setTimeout(speechLoop, 2000); });
  }

