  // ---- Sveglie: avviso a tutto schermo e, se serve, squillo suonato dalla pagina stessa ----
  // Di solito la sveglia la suona Echo (cuffie in private, se no l'Echo). Se all'ora della sveglia il PC
  // non risponde (spento) o Echo e' spento, la pagina dell'Echo suona da sola: l'Echo resta sempre acceso,
  // la pagina resta aperta anche col PC spento e i suoni li ha gia' presi prima (/alarm-sound).
  // L'elenco delle sveglie e' l'ultimo arrivato da Echo. Un tocco ovunque sull'avviso = STOP.
  var lastStatusOk = Date.now();
  var alm = { sounds: {}, rung: {}, src: null, timer: 0, cur: null };
  try { alm.rung = JSON.parse(localStorage.getItem("echopad.alarmsRung") || "{}") || {}; } catch (e) {}
  function loadAlarmSounds() {
    if (!HAS_J) return;                       // senza l'assistente non ci sono sveglie (ne' i loro suoni)
    ["normal", "priority"].forEach(function (k) {
      if (alm.sounds[k]) return;
      fetch("/alarm-sound?type=" + k + "&k=" + encodeURIComponent(TOKEN))
        .then(function (r) { if (!r.ok) throw new Error(); return r.arrayBuffer(); })
        .then(function (b) { alm.sounds[k] = b; }).catch(function () {});
    });
  }
  setInterval(function () { if (SPEAKER) loadAlarmSounds(); }, 600000);
  function playAlarmLocal(kind, secs) {
    var buf = alm.sounds[kind];
    if (!buf || !audioCtx) { toast("Alarm sound not available"); return; }
    if (audioCtx.state !== "running") audioCtx.resume();
    audioCtx.decodeAudioData(buf.slice(0), function (d) {
      stopAlarmLocal();
      var s = audioCtx.createBufferSource();
      s.buffer = d;
      s.loop = true;                                // ripetuto fino a secs secondi
      s.connect(audioCtx.destination);
      s.onended = function () { if (alm.src === s) alm.src = null; };
      s.start(0);
      s.stop(audioCtx.currentTime + secs);
      alm.src = s;
    }, function () {});
  }
  function stopAlarmLocal() {
    if (alm.src) { try { alm.src.stop(); } catch (e) {} alm.src = null; }
  }
  function showAlarm(a) {
    var ov = document.getElementById("alarmov");
    alm.cur = a;
    ov.classList.toggle("prio", !!a.priority);
    ov.querySelector(".aol").textContent = a.timer ? "TIMER DONE" : a.priority ? "PRIORITY ALARM" : "ALARM";
    ov.querySelector(".aot").textContent = a.timer ? fmtDur(a.dur) : hhmm(a.at);
    ov.classList.add("show");
    var pcDown = Date.now() - lastStatusOk > 12000;
    if (SPEAKER && (pcDown || !assistantOn() || !assistantAlive()))
      playAlarmLocal(a.priority ? "priority" : "normal", a.priority ? 60 : 10);
    clearTimeout(alm.timer);
    alm.timer = setTimeout(hideAlarm, a.priority ? 60000 : 20000);
  }
  function hideAlarm() {
    clearTimeout(alm.timer);
    alm.cur = null;
    document.getElementById("alarmov").classList.remove("show");
  }
  document.getElementById("alarmov").addEventListener("pointerup", function () {
    stopAlarmLocal();
    if (curSpeech) { try { curSpeech.stop(); } catch (e) {} }   // lo squillo mandato da Echo
    api("/api/alarm/stop", "POST").catch(function () {});
    hideAlarm();
  });
  // sveglie e timer che stanno per scattare: la pagina li ricorda anche se spariscono dall'elenco (Echo li
  // toglie appena suonano); uno che sparisce prima della sua ora e' stato annullato
  alm.pending = {};
  function checkAlarms() {
    var now = clockNow(), changed = false, seen = {};
    var ids = {};
    ((jData && jData.alarms) || []).forEach(function (a) {
      var key = a.id + "@" + a.at;
      ids[a.id] = 1; seen[key] = 1;
      alm.pending[key] = { id: key, aid: a.id, at: a.at, priority: a.priority, repeat: a.repeat || [] };
    });
    ((jData && jData.timers) || []).forEach(function (t) {
      var id = "t" + Math.round(t.start * 1000);
      seen[id] = 1; alm.pending[id] = { id: id, at: t.end, timer: true, dur: t.end - t.start };
    });
    Object.keys(alm.pending).forEach(function (id) {
      var a = alm.pending[id];
      // sveglia ripetuta passata: la pagina mette da sola la prossima volta (serve a PC spento, quando
      // l'elenco di Echo non si aggiorna); quando Echo risponde, la sua coincide con questa
      if (a.repeat && a.repeat.length && now > a.at + 120 && ids[a.aid]) {
        var d = new Date(a.at * 1000);
        for (var i = 0; i < 8; i++) {
          d.setDate(d.getDate() + 1);
          if (a.repeat.indexOf((d.getDay() + 6) % 7) >= 0 && d.getTime() / 1000 > now) break;
        }
        var nx = d.getTime() / 1000, key = a.aid + "@" + nx;
        if (!alm.pending[key]) alm.pending[key] = { id: key, aid: a.aid, at: nx, priority: a.priority, repeat: a.repeat, local: 1 };
      }
      var gone = a.aid != null ? (a.local ? !ids[a.aid] : !seen[id]) : !seen[id];
      if ((gone && now < a.at - 1) || now > a.at + 120) delete alm.pending[id];
    });
    Object.keys(alm.pending).forEach(function (id) {
      var a = alm.pending[id];
      if (alm.rung[a.id] || now < a.at || now > a.at + 120) return;
      alm.rung[a.id] = a.at;
      changed = true;
      showAlarm(a);
    });
    if (changed) {
      Object.keys(alm.rung).forEach(function (id) { if (alm.rung[id] < now - 86400) delete alm.rung[id]; });
      try { localStorage.setItem("echopad.alarmsRung", JSON.stringify(alm.rung)); } catch (e) {}
    }
  }
  setInterval(checkAlarms, 1000);

