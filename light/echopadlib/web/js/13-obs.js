  // ---- Scheda OBS (21/11/2026) ----
  // Stato da /api/obs ogni secondo mentre e' aperta; comandi su /api/obs/<cmd> (EchoPad parla con OBS da solo,
  // non serve Echo). Fermare la registrazione vuole due tocchi, come i ✕ dei timer.
  var obsData = null;
  function loadObs() {
    if (mods.obs === false) return;
    api("/api/obs").then(function (o) { obsData = o; renderObs(); }).catch(function () {});
  }
  setInterval(function () { if (ui.mode === "obs") loadObs(); }, 1000);
  function obsCmd(cmd, btn, arg, onOk) {
    if (btn) btn.classList.add("busy");
    api("/api/obs/" + cmd + (arg ? "?name=" + encodeURIComponent(arg) : ""), "POST").then(function (j) {
      if (btn) btn.classList.remove("busy");
      toast(j.ok ? j.text : (j.error || "Error"), j.ok);
      if (j.ok && onOk) onOk();
      loadObs();
    }).catch(function () { if (btn) btn.classList.remove("busy"); toast("PC unreachable"); });
  }
  function fmtBytes(b) { return b >= 1073741824 ? (b / 1073741824).toFixed(2) + " GB" : Math.round(b / 1048576) + " MB"; }
  function renderObs() {
    var o = obsData || {}, el = document.getElementById("obs");
    el.classList.toggle("closed", !o.connected);
    if (!o.connected) return;
    var rec = !!o.rec, btn = document.getElementById("obrec");
    btn.classList.toggle("on", rec);
    btn.classList.toggle("paused", !!o.paused);
    var dur = o.dur != null ? o.dur : rec && o.since ? o.now - o.since : 0;
    document.getElementById("obtime").textContent = fmtLeft(dur);
    document.getElementById("obsub").textContent = rec ? (o.paused ? "Paused" : "Recording") + (o.bytes ? " · " + fmtBytes(o.bytes) : "") :
                                                         "Not recording";
    var pb = document.getElementById("obpause");
    pb.hidden = !rec;
    pb.textContent = o.paused ? "Resume" : "Pause";
    if (document.getElementById("obset").classList.contains("open")) renderObsSet();
    var rb = document.getElementById("obrb");
    rb.classList.toggle("on", !!o.replay);
    rb.textContent = o.replay ? "On" : "Off";
    var c = o.clip, cm = document.getElementById("obclipmsg");
    cm.textContent = c && o.now - c.t < 120 ? (c.ok === null ? "Saving clip…" : c.ok ? "✓ " + c.text : c.text) :
                     o.replay ? "Keeps the last 5 minutes in memory" : "Turn the replay buffer on to save clips";
    var sc = document.getElementById("obscenes"), sig = JSON.stringify([o.scenes, o.scene]);
    if (sc.dataset.sig !== sig) {
      sc.dataset.sig = sig;
      sc.innerHTML = "";
      (o.scenes || []).forEach(function (n) {
        var b = document.createElement("button");
        b.textContent = n;
        if (n === o.scene) b.className = "cur";
        b.addEventListener("click", function () { if (n !== (obsData || {}).scene) obsCmd("scene", b, n); });
        sc.appendChild(b);
      });
    }
    var st = o.stats || {};
    document.getElementById("obstats").innerHTML =
      '<div class="obst"><small>FPS</small><b>' + (st.fps != null ? st.fps : "—") + '</b></div>' +
      '<div class="obst"><small>CPU</small><b>' + (st.cpu != null ? st.cpu + "%" : "—") + '</b></div>' +
      // frame persi in percentuale: giallo sopra lo 0,5%, rosso sopra l'1% (sotto si vede appena un numerino)
      '<div class="obst"><small>' + (st.drop_rec ? "DROPPED · REC" : "DROPPED") + '</small><b' +
        (st.drop_pct > 1 ? ' class="bad"' : st.drop_pct > 0.5 ? ' class="warn"' : "") + '>' +
        (st.drop_pct != null ? (st.drop_pct < 0.01 ? "0" : st.drop_pct.toFixed(st.drop_pct < 1 ? 2 : 1)) + "%" +
         (st.dropped ? "<u>" + st.dropped + "</u>" : "") : "—") + '</b></div>' +
      '<div class="obst"><small>DISK FREE</small><b>' + (st.disk != null ? fmtBytes(st.disk * 1048576) : "—") + '</b></div>';
  }
  (function () {
    // un tocco avvia; per fermare si tiene premuto (0,8 s), come i ⏻: con i due tocchi a volte il secondo
    // si perdeva e la registrazione non si fermava
    var btn = document.getElementById("obrec");
    function setRec(on) { if (obsData) { obsData.rec = on; obsData.since = on ? obsData.now : 0; } renderObs(); }
    holdable(btn, 800, function () {
      if ((obsData || {}).rec) obsCmd("rec_stop", btn, null, function () { setRec(false); });
      else obsCmd("rec_start", btn, null, function () { setRec(true); });
    }, function () {
      if ((obsData || {}).rec) toast("Hold to stop recording");
      else obsCmd("rec_start", btn, null, function () { setRec(true); });
    });
    document.getElementById("obpause").addEventListener("click", function () { obsCmd("rec_pause", this); });
    document.getElementById("obrb").addEventListener("click", function () {
      obsCmd((obsData || {}).replay ? "replay_stop" : "replay_start", this);
    });
    document.getElementById("obclip").addEventListener("click", function () { obsCmd("clip", this); });
    document.getElementById("obclipl").addEventListener("click", function () { obsCmd("clip_long", this); });
    document.getElementById("obopen").addEventListener("click", function () { obsCmd("open", this); });
    document.getElementById("obsetb").addEventListener("click", function () {
      var cur = (obsData || {}).settings || {};
      obsSet = { fps: cur.fps || 60, bitrate: cur.bitrate || 10000, preset: cur.preset || "p5",
                 rate: cur.rate === "CQP" ? "CQP" : "CBR", cqp: cur.cqp || 20 };
      renderObsSet();
      document.getElementById("obset").classList.add("open");
    });
    document.getElementById("obset").addEventListener("click", function (e) {
      if (e.target === this || e.target.closest(".tmclose")) this.classList.remove("open");
    });
    function stepBr(d) {
      var b = obsSet.bitrate, st = b < 10000 || (b === 10000 && d < 0) ? 1000 : b < 30000 || (b === 30000 && d < 0) ? 2500 : 5000;
      obsSet.bitrate = Math.max(1000, Math.min(100000, b + d * st));
      renderObsSet();
    }
    document.getElementById("osminus").addEventListener("click", function () { stepBr(-1); });
    document.getElementById("oscqm").addEventListener("click", function () { obsSet.cqp = Math.max(10, obsSet.cqp - 1); renderObsSet(); });
    document.getElementById("oscqp").addEventListener("click", function () { obsSet.cqp = Math.min(35, obsSet.cqp + 1); renderObsSet(); });
    document.getElementById("osplus").addEventListener("click", function () { stepBr(1); });
    document.getElementById("osapply").addEventListener("click", function () {
      var b = this;
      obsCmd("settings", b, JSON.stringify(obsSet), function () {
        document.getElementById("obset").classList.remove("open");
      });
    });
  })();
  // impostazioni della registrazione: si scelgono nel pannello e si applicano con Apply
  var obsSet = { fps: 60, bitrate: 10000, preset: "p5", rate: "CBR", cqp: 20 };
  var OBS_FPS = [24, 30, 48, 60, 120, 144, 240];
  var OBS_Q = [["p1", "Fastest"], ["p2", "Faster"], ["p3", "Fast"], ["p4", "Medium"], ["p5", "Good"], ["p6", "Better"], ["p7", "Best"]];
  function chips(id, items, cur, pick) {
    var box = document.getElementById(id), sig = JSON.stringify([items, cur]);
    if (box.dataset.sig === sig) return;
    box.dataset.sig = sig;
    box.innerHTML = "";
    items.forEach(function (it) {
      var b = document.createElement("button");
      b.innerHTML = it[1];
      if (it[0] === cur) b.className = "cur";
      b.addEventListener("click", function () { pick(it[0]); renderObsSet(); });
      box.appendChild(b);
    });
  }
  function renderObsSet() {
    var o = obsData || {}, cur = o.settings || {};
    chips("osfps", OBS_FPS.map(function (f) { return [f, String(f)]; }), obsSet.fps, function (v) { obsSet.fps = v; });
    document.getElementById("osbr").textContent = (obsSet.bitrate / 1000) + " Mbps";
    chips("osbrq", [6000, 10000, 20000, 40000].map(function (b) { return [b, b / 1000 + "M"]; }), obsSet.bitrate,
          function (v) { obsSet.bitrate = v; });
    // modalita': CBR (bitrate fisso, predefinita) oppure CQ (qualita' costante, livello 10-35)
    chips("osmode", [["CBR", "CBR<small>fixed bitrate</small>"], ["CQP", "CQ<small>constant quality</small>"]], obsSet.rate,
          function (v) { obsSet.rate = v; });
    // CQ e qualita' P1-P7 ci sono solo con NVENC: con gli altri encoder (x264, AMD, Intel) resta il bitrate
    var nv = cur.nvenc !== false, cq = nv && obsSet.rate === "CQP";
    document.getElementById("osrowmode").hidden = document.getElementById("osrowq").hidden = !nv;
    document.getElementById("osrowbr").hidden = cq;
    document.getElementById("osrowcq").hidden = !cq;
    document.getElementById("oscq").textContent = obsSet.cqp;
    chips("oscqq", [[16, "16<small>max</small>"], [18, "18<small>great</small>"], [20, "20<small>good</small>"],
                    [23, "23<small>smaller</small>"]], obsSet.cqp, function (v) { obsSet.cqp = v; });
    chips("osq", OBS_Q.map(function (q) { return [q[0], q[0].toUpperCase() + "<small>" + q[1] + "</small>"]; }), obsSet.preset,
          function (v) { obsSet.preset = v; });
    var info = document.getElementById("osinfo"), ap = document.getElementById("osapply");
    var curRate = cur.rate === "CQP" ? "CQP" : "CBR";
    var same = obsSet.fps === cur.fps && (!nv ? obsSet.bitrate === cur.bitrate :
               obsSet.preset === cur.preset && obsSet.rate === curRate &&
               (obsSet.rate === "CBR" ? obsSet.bitrate === cur.bitrate : obsSet.cqp === cur.cqp));
    if (o.rec) { info.textContent = "Stop the recording to change these"; info.className = "warn"; }
    else if (cur.error) { info.textContent = cur.error; info.className = "warn"; }
    else {
      info.textContent = "Now: " + cur.fps + " FPS · " + (nv && curRate === "CQP" ? "CQ " + cur.cqp : (cur.bitrate / 1000) + " Mbps") +
                         (nv ? " · " + String(cur.preset || "").toUpperCase() : "") +
                         (cur.res ? " · " + cur.res : "") + (o.replay ? " · replay buffer restarts" : "");
      info.className = "";
    }
    ap.disabled = !!o.rec || !!cur.error || same;
  }
  // nell'hub: stato di OBS in breve
  setInterval(function () {
    if (ui.mode !== "hub" || mods.obs === false || !lastStatus) return;
    var x = lastStatus.obsx || {};
    cardSub("obs", lastStatus.obs == null ? "Closed" : lastStatus.obs ?
      (x.paused ? "❚❚ Paused" : "● REC " + (x.since ? fmtLeft(Date.now() / 1000 - x.since) : "")) :
      x.replay ? "Replay on" : "Ready");
  }, 1000);

