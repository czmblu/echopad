  // ---- Scheda Timers: timer, sveglie e promemoria di Echo ----
  // I dati arrivano con /api/assistant (timers, alarms, reminders); i comandi passano da /api/clock/<intent>,
  // che Echo esegue senza parlare: la sua frase compare in un avviso.
  var clk = { custom: 20, ah: 7, am: 0, sig: "", rep: [] };
  // giorni della sveglia ripetuta come in Echo: 0 = lunedi' ... 6 = domenica
  var REP_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  var REP_ICON = '<svg class="alr" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" ' +
    'stroke-linecap="round" stroke-linejoin="round"><path d="M4 11a8 8 0 0 1 14.3-4.9M20 4v4.6h-4.6"/>' +
    '<path d="M20 13a8 8 0 0 1-14.3 4.9M4 20v-4.6h4.6"/></svg>';
  function repWord(r) {
    r = (r || []).slice().sort();
    if (r.length === 7) return "Every day";
    if (r.join() === "0,1,2,3,4") return "Weekdays";
    if (r.join() === "5,6") return "Weekends";
    return r.map(function (d) { return REP_DAYS[d]; }).join(", ");
  }
  function pad2(n) { return (n < 10 ? "0" : "") + n; }
  function fmtLeft(sec) {
    sec = Math.max(0, Math.ceil(sec));
    var h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), x = sec % 60;
    return h ? h + ":" + pad2(m) + ":" + pad2(x) : m + ":" + pad2(x);
  }
  function fmtDur(sec) {
    sec = Math.round(sec);
    if (sec % 3600 === 0) return sec / 3600 + " h";
    if (sec >= 3600) return Math.floor(sec / 3600) + " h " + Math.round(sec % 3600 / 60) + " min";
    if (sec % 60 === 0) return sec / 60 + " min";
    return sec < 60 ? sec + " s" : Math.floor(sec / 60) + " min " + sec % 60 + " s";
  }
  function dayWord(ts) {
    var d = new Date(ts * 1000), t = new Date();
    t.setHours(0, 0, 0, 0);
    var diff = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()) - t) / 86400000);
    if (diff === 0) return "Today";
    if (diff === 1) return "Tomorrow";
    return d.toLocaleDateString("en-GB", diff < 7 ? { weekday: "long" } : { weekday: "short", day: "numeric", month: "short" });
  }
  function hhmm(ts) { var d = new Date(ts * 1000); return pad2(d.getHours()) + ":" + pad2(d.getMinutes()); }
  // primo tocco: "Sure?" in rosso; secondo tocco entro 3 s: esegue
  function armTap(btn, label, fn) {
    if (btn.classList.contains("armed")) { clearTimeout(btn._arm); btn.classList.remove("armed"); btn.textContent = label; fn(); return; }
    btn.classList.add("armed");
    btn.textContent = "Sure?";
    btn._arm = setTimeout(function () { btn.classList.remove("armed"); btn.textContent = label; }, 3000);
  }
  function clockCmd(intent, args, btn, onOk) {
    if (btn) btn.classList.add("busy");
    function done() { if (btn) btn.classList.remove("busy"); }
    fetch("/api/clock/" + intent, { method: "POST", headers: { "X-Token": TOKEN, "Content-Type": "application/json" },
                                    body: JSON.stringify(args || {}) })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        if (!j.ok) { done(); toast(j.error || "Error"); return; }
        var tries = 0;
        (function wait() {
          api("/api/clock/result?id=" + j.id).then(function (r) {
            if (r.done) { done(); toast(r.text, r.ok); pollAssistant(); if (r.ok && onOk) onOk(); return; }
            if (++tries > 30) { done(); toast("Echo didn't answer"); return; }
            setTimeout(wait, 300);
          }).catch(function () { done(); toast("PC unreachable"); });
        })();
      }).catch(function () { done(); toast("PC unreachable"); });
  }
  function clockNow() { return Date.now() / 1000 + jOffset; }
  function renderClock() {
    var j = jData || {}, now = clockNow();
    var timers = (j.timers || []).filter(function (t) { return t.end > now; });
    var alarms = j.alarms || [], rems = j.reminders || [];
    // scheda nell'hub: il timer che scade prima, se no la prossima sveglia
    if (mods.timers !== false)
      cardSub("timers", timers.length ? "⏱ " + fmtLeft(timers[0].end - now) + (timers.length > 1 ? " +" + (timers.length - 1) : "") :
                        alarms.length ? "⏰ " + hhmm(alarms[0].at) + (dayWord(alarms[0].at) === "Today" ? "" : " · " + dayWord(alarms[0].at).slice(0, 3)) : "");
    if (ui.mode !== "timers") return;
    // elenco ridisegnato solo quando cambia; i secondi si aggiornano a parte
    var sig = JSON.stringify([timers.map(function (t) { return t.start; }), alarms, rems]);
    if (sig !== clk.sig) {
      clk.sig = sig;
      var tl = document.getElementById("tmlist");
      tl.innerHTML = timers.length ? "" : '<div class="tmempty">No timers running<small>Tap + to start one</small></div>';
      document.getElementById("tmcnt").textContent = timers.length > 1 ? timers.length : "";
      timers.forEach(function (t) {
        var row = document.createElement("div");
        row.className = "tmi";
        row.dataset.start = t.start; row.dataset.end = t.end;
        row.innerHTML = '<div class="tmt"></div><div class="tmm"><span></span><small></small></div>' +
                        '<button class="tmx">✕</button><div class="tmbar"><i></i></div>';
        row.querySelector("span").textContent = fmtDur(t.end - t.start) + " timer";
        row.querySelector("small").textContent = "Ends at " + hhmm(t.end);
        var x = row.querySelector(".tmx");
        x.addEventListener("click", function () { armTap(x, "✕", function () { clockCmd("timer_cancel", { start: t.start }, x); }); });
        tl.appendChild(row);
      });
      document.getElementById("tmall").style.visibility = timers.length > 1 ? "" : "hidden";
      var al = document.getElementById("allist");
      al.innerHTML = alarms.length || rems.length ? "" : '<div class="tmempty">No alarms<small>Tap + to set one</small></div>';
      document.getElementById("alcnt").textContent = alarms.length > 1 ? alarms.length : "";
      function item(e, rem) {
        var row = document.createElement("div");
        row.className = "ali" + (rem ? " rem" : "");
        row.innerHTML = '<b></b><div class="alt"><span></span></div><button class="tmx">✕</button>';
        row.querySelector("b").textContent = hhmm(e.at);
        var rr = !rem && e.repeat && e.repeat.length;
        row.querySelector("span").textContent = rem ? e.title : rr ? repWord(e.repeat) : dayWord(e.at);
        if (rr) {
          row.querySelector("span").insertAdjacentHTML("afterbegin", REP_ICON);
          row.querySelector(".alt").insertAdjacentHTML("beforeend", "<small>Next: " + dayWord(e.at) + "</small>");
        }
        if (rem) row.querySelector(".alt").insertAdjacentHTML("beforeend", "<small>" + dayWord(e.at) + "</small>");
        if (e.priority) row.querySelector(".alt").insertAdjacentHTML("beforeend", '<em class="alp">LOUD</em>');
        var x = row.querySelector(".tmx");
        x.addEventListener("click", function () {
          armTap(x, "✕", function () { clockCmd(rem ? "reminder_cancel" : "alarm_cancel", { id: e.id }, x); });
        });
        al.appendChild(row);
      }
      alarms.forEach(function (e) { item(e, false); });
      if (rems.length) {
        if (!alarms.length) al.insertAdjacentHTML("beforeend", '<div class="tmempty" style="flex:none">No alarms</div>');
        var lb = document.createElement("div");
        lb.className = "alsub"; lb.textContent = "REMINDERS";
        al.appendChild(lb);
        rems.forEach(function (e) { item(e, true); });
      }
    }
    tickTimers();
  }
  function tickTimers() {
    var now = clockNow();
    document.querySelectorAll("#tmlist .tmi").forEach(function (row) {
      var st = +row.dataset.start, en = +row.dataset.end;
      var tt = row.querySelector(".tmt"), txt = fmtLeft(en - now);
      if (tt.textContent !== txt) tt.textContent = txt;
      row.querySelector(".tmbar i").style.transform = "scaleX(" + Math.max(0, Math.min(1, (en - now) / (en - st))).toFixed(3) + ")";
    });
  }
  setInterval(function () { if (ui.mode === "timers" || ui.mode === "hub") renderClock(); }, 1000);
  function alarmWhen() {
    var d = new Date();
    d.setHours(clk.ah, clk.am, 0, 0);
    if (d.getTime() <= Date.now() + 30000) d.setDate(d.getDate() + 1);
    for (var i = 0; clk.rep.length && i < 7 && clk.rep.indexOf((d.getDay() + 6) % 7) < 0; i++) d.setDate(d.getDate() + 1);
    return d;
  }
  function renderPicker() {
    document.getElementById("alh").textContent = pad2(clk.ah);
    document.getElementById("alm").textContent = pad2(clk.am);
    document.getElementById("alday").textContent = clk.rep.length ? repWord(clk.rep) : dayWord(alarmWhen().getTime() / 1000);
    document.querySelectorAll("#alrep button").forEach(function (b) {
      var on = b.dataset.d != null ? clk.rep.indexOf(+b.dataset.d) >= 0
             : b.dataset.s === "all" ? clk.rep.length === 7 : clk.rep.join() === "0,1,2,3,4";
      b.classList.toggle("on", on);
    });
    document.getElementById("tmcustom").textContent = fmtDur(clk.custom * 60);
  }
  (function () {
    var q = document.getElementById("tmquick");
    [1, 3, 5, 10, 15, 30].forEach(function (m) {
      var b = document.createElement("button");
      b.innerHTML = "<b>" + m + "</b><small>min</small>";
      b.addEventListener("click", function () { clockCmd("timer_add", { sec: m * 60 }, b, closeSheets); });
      q.appendChild(b);
    });
    function step(d) {
      var c = clk.custom;
      clk.custom = Math.max(1, Math.min(600, c + d * (c >= 60 ? 15 : c >= 20 ? 5 : 1)));
      renderPicker();
    }
    document.getElementById("tmminus").addEventListener("click", function () { step(-1); });
    document.getElementById("tmplus").addEventListener("click", function () { step(1); });
    document.getElementById("tmstart").addEventListener("click", function () {
      clockCmd("timer_add", { sec: clk.custom * 60 }, this, closeSheets);
    });
    var all = document.getElementById("tmall");
    all.addEventListener("click", function () { armTap(all, "Cancel all", function () { clockCmd("timer_cancel_all", {}, all); }); });
    document.querySelectorAll("#alpick .alspin button").forEach(function (b) {
      b.addEventListener("click", function () {
        var t = (clk.ah * 60 + clk.am + +b.dataset.d + 1440) % 1440;
        clk.ah = Math.floor(t / 60); clk.am = t % 60;
        renderPicker();
      });
    });
    var rp = document.getElementById("alrep");
    REP_DAYS.forEach(function (n, i) {
      var b = document.createElement("button");
      b.dataset.d = i; b.textContent = n.slice(0, 2);
      b.addEventListener("click", function () {
        var k = clk.rep.indexOf(i);
        if (k >= 0) clk.rep.splice(k, 1); else clk.rep.push(i);
        clk.rep.sort();
        renderPicker();
      });
      rp.appendChild(b);
    });
    [["all", "Daily", [0, 1, 2, 3, 4, 5, 6]], ["wd", "Weekdays", [0, 1, 2, 3, 4]]].forEach(function (x) {
      var b = document.createElement("button");
      b.className = "sc"; b.dataset.s = x[0]; b.textContent = x[1];
      b.addEventListener("click", function () {
        clk.rep = clk.rep.join() === x[2].join() ? [] : x[2].slice();   // di nuovo = una volta sola
        renderPicker();
      });
      rp.appendChild(b);
    });
    var prio = document.getElementById("alprio"), aset = document.getElementById("alset");
    prio.addEventListener("click", function () {
      clk.prio = !clk.prio;
      prio.classList.toggle("on", clk.prio);
      aset.classList.toggle("prio", clk.prio);
      aset.textContent = clk.prio ? "Set loud alarm" : "Set alarm";
      toast(clk.prio ? "Priority alarm: loud, full volume" : "Normal alarm", true);
    });
    aset.addEventListener("click", function () {
      var d = alarmWhen();
      clockCmd("alarm_add", { at: d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate()) + "T" +
                                  pad2(d.getHours()) + ":" + pad2(d.getMinutes()), priority: !!clk.prio,
                                  repeat: clk.rep.slice() }, this, closeSheets);
    });
    renderPicker();
    setInterval(function () { if (ui.mode === "timers") renderPicker(); }, 30000);
    // il + apre il pannello; si chiude con ✕, toccando fuori o da solo quando il comando riesce
    document.getElementById("tmaddt").addEventListener("click", function () { openSheet("tmnew"); });
    document.getElementById("tmadda").addEventListener("click", function () { renderPicker(); openSheet("alnew"); });
    document.querySelectorAll(".tmsheet").forEach(function (sh) {
      sh.addEventListener("click", function (e) { if (e.target === sh || e.target.closest(".tmclose")) closeSheets(); });
    });
  })();
  function openSheet(id) { closeSheets(); document.getElementById(id).classList.add("open"); }
  function closeSheets() { document.querySelectorAll(".tmsheet.open").forEach(function (x) { x.classList.remove("open"); }); }

