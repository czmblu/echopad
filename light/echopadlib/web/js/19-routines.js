  // ---- Scheda Routine (21/11/2026): elenco, esecuzione e editor ----
  var rtData = null, rtEdit = null, rtNew = null, rtGames = [], rtSinks = [];
  var RT_ICONS = ["game", "moon", "sun", "rec", "music", "work", "star"];
  var RT_TYPES = [
    ["app", "Open app"], ["game", "Start game"], ["music", "Music"], ["volume", "Volume"], ["mode", "Echo mode"],
    ["obs", "OBS"], ["alarm", "Alarm"], ["timer", "Timer"], ["shutdown", "Shut down"], ["wait", "Wait"],
    ["sink", "Audio output"], ["lock", "Lock screen"]];
  var RT_DAYS = ["S", "M", "T", "W", "T", "F", "S"];
  function trigText(tr) {
    if (!tr) return "";
    if (tr.type === "time") {
      var d = tr.days || [], days = d.length === 7 ? "every day" : d.join() === "1,2,3,4,5" ? "Mon–Fri" :
        d.join() === "0,6" ? "weekends" : d.map(function (x) { return ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][x]; }).join(" ");
      return "⏰ " + tr.time + " · " + days;
    }
    if (tr.type === "game") {
      if (tr.appid === "any") return "🎮 when any game starts";
      var g = rtGames.filter(function (x) { return x.appid === tr.appid; })[0];
      return "🎮 when " + (g ? g.name : "the game") + " starts";
    }
    return "";
  }
  var RT_MODES = [["private_on", "Private on"], ["private_off", "Private off"], ["night_on", "Night on"],
    ["night_off", "Night off"], ["quiet_on", "Quiet on"], ["quiet_off", "Quiet off"], ["dnd_on", "DND on"],
    ["dnd_off", "DND off"], ["normal_mode", "Normal"]];
  var RT_OBS = [["replay_start", "Replay buffer on"], ["replay_stop", "Replay buffer off"], ["rec_start", "Start recording"],
    ["rec_stop", "Stop recording"]];
  function stepText(st) {
    var app = ((rtData || {}).apps || []).filter(function (a) { return a.id === st.app; })[0];
    var game = rtGames.filter(function (g) { return g.appid === st.appid; })[0];
    switch (st.type) {
      case "app": return "Open " + (app ? app.label : st.app);
      case "game": return "Start " + (game ? game.name : "game " + st.appid);
      case "music": return { play: "Play music", pause: "Pause music", next: "Next song" }[st.action];
      case "volume": return "Music volume " + st.value + "%";
      case "mode": return "Echo: " + (RT_MODES.filter(function (m) { return m[0] === st.intent; })[0] || [0, st.intent])[1];
      case "obs": return "OBS: " + (RT_OBS.filter(function (m) { return m[0] === st.cmd; })[0] || [0, st.cmd])[1].toLowerCase();
      case "alarm": return "Alarm at " + st.time + (st.priority ? " (loud)" : "");
      case "timer": return "Timer " + fmtDur(st.min * 60);
      case "shutdown": return "Shut down PC in " + fmtDur(st.min * 60);
      case "wait": return "Wait " + st.sec + " s";
      case "sink": return "Audio to " + (st.desc || st.name);
      case "lock": return "Lock the screen";
    }
    return st.type;
  }
  function rtIcon(n) { return tabIcon({ ico: n }); }
  function loadRoutines() {
    if (mods.routines === false) return;
    api("/api/routines").then(function (d) { rtData = d; renderRoutines(); }).catch(function () {});
  }
  setInterval(function () { if (ui.mode === "routines" || (rtData && rtData.run && rtData.run.running)) loadRoutines(); }, 1000);
  function renderRoutines() {
    var d = rtData || {}, run = d.run || {};
    if (mods.routines !== false) cardSub("routines", run.running ? "▶ " + run.name : (d.routines || []).length + " routines");
    if (ui.mode !== "routines") return;
    var rb = document.getElementById("rtrun"), recent = run.at && Date.now() / 1000 - run.at < 8;
    rb.hidden = !(run.running || (recent && run.log && run.log.length));
    if (!rb.hidden) {
      setText("rtrunname", (run.running ? "▶ " : "✓ ") + (run.name || ""));
      rb.querySelector(".bar i").style.width = (run.total ? (run.running ? run.step - 1 : run.total) / run.total * 100 : 0) + "%";
      var lg = (run.log || [])[run.log.length - 1];
      var span = document.getElementById("rtrunlog");
      span.textContent = lg ? (lg.ok ? "" : "⚠ ") + lg.text : "";
      document.getElementById("rtstop").style.display = run.running ? "" : "none";
    }
    var box = document.getElementById("rtlist"), sig = JSON.stringify([d.routines, run.running]);
    if (box.dataset.sig === sig) return;
    box.dataset.sig = sig;
    box.innerHTML = "";
    (d.routines || []).forEach(function (r) {
      var c = document.createElement("div");
      c.className = "rtc" + (run.running === r.id ? " run" : "");
      c.innerHTML = '<div class="rtt">' + rtIcon(r.icon) + '<span></span></div>' +
                    (r.trigger ? '<div class="rtw"></div>' : "") + '<small></small>' +
                    '<div class="rtb"><button class="go">▶ Run</button><button class="ed">✎</button></div>';
      c.querySelector(".rtt span").textContent = r.name;
      if (r.trigger) c.querySelector(".rtw").textContent = trigText(r.trigger);
      c.querySelector("small").textContent = r.steps.length ? r.steps.map(stepText).join(" · ") : "No steps yet";
      c.querySelector(".go").addEventListener("click", function () {
        var b = this;
        b.classList.add("busy");
        api("/api/routines/run?id=" + encodeURIComponent(r.id), "POST").then(function (j) {
          b.classList.remove("busy"); toast(j.ok ? j.text : j.error, j.ok); loadRoutines();
        }).catch(function () { b.classList.remove("busy"); toast("PC unreachable"); });
      });
      c.querySelector(".ed").addEventListener("click", function () { openRtEditor(r); });
      box.appendChild(c);
    });
    var nb = document.createElement("button");
    nb.className = "rtc rtnew";
    nb.textContent = "+ New routine";
    nb.addEventListener("click", function () { openRtEditor(null); });
    box.appendChild(nb);
  }
  document.getElementById("rtstop").addEventListener("click", function () {
    api("/api/routines/stop", "POST").then(function (j) { toast(j.text || j.error, j.ok); }).catch(function () {});
  });
  function openRtEditor(r) {
    rtEdit = r ? JSON.parse(JSON.stringify(r)) : { id: "", name: "", icon: "star", steps: [], trigger: null };
    rtEdit._new = !r;
    document.getElementById("rtname").value = rtEdit.name;
    api("/api/games").then(function (g) { rtGames = g.games || []; renderRtEditor(); }).catch(function () {});
    api("/api/pc").then(function (p) { rtSinks = p.sinks || []; }).catch(function () {});
    renderRtEditor();
    document.getElementById("rted").classList.add("open");
  }
  function renderRtEditor() {
    if (!rtEdit) return;
    var ic = document.getElementById("rticons");
    ic.innerHTML = "";
    RT_ICONS.forEach(function (n) {
      var b = document.createElement("button");
      b.innerHTML = rtIcon(n);
      if (rtEdit.icon === n) b.className = "cur";
      b.addEventListener("click", function () { rtEdit.icon = n; renderRtEditor(); });
      ic.appendChild(b);
    });
    // quando parte: solo col tocco, a un'ora (in certi giorni) o quando si apre un gioco
    var tb = document.getElementById("rttrig"), to = document.getElementById("rttrigo"), tr = rtEdit.trigger;
    tb.innerHTML = ""; to.innerHTML = "";
    function tbtn(box, label, on, fn) {
      var b = document.createElement("button");
      b.textContent = label;
      if (on) b.className = "cur";
      b.addEventListener("click", function () { fn(); renderRtEditor(); });
      box.appendChild(b);
    }
    tbtn(tb, "Only by tap", !tr, function () { rtEdit.trigger = null; });
    tbtn(tb, "At a time", tr && tr.type === "time", function () { rtEdit.trigger = { type: "time", time: "23:30", days: [0, 1, 2, 3, 4, 5, 6] }; });
    tbtn(tb, "When a game starts", tr && tr.type === "game", function () { rtEdit.trigger = { type: "game", appid: "any" }; });
    if (tr && tr.type === "time") {
      var mins = +tr.time.slice(0, 2) * 60 + +tr.time.slice(3);
      function setTr(x) { x = (x + 1440) % 1440; tr.time = pad2(Math.floor(x / 60)) + ":" + pad2(x % 60); }
      tbtn(to, "−", false, function () { setTr(mins - 15); });
      var n = document.createElement("div"); n.className = "num"; n.textContent = tr.time; to.appendChild(n);
      tbtn(to, "+", false, function () { setTr(mins + 15); });
      [1, 2, 3, 4, 5, 6, 0].forEach(function (d) {
        tbtn(to, RT_DAYS[d], tr.days.indexOf(d) >= 0, function () {
          var i = tr.days.indexOf(d);
          if (i >= 0) { if (tr.days.length > 1) tr.days.splice(i, 1); } else tr.days.push(d);
        });
      });
    } else if (tr && tr.type === "game") {
      tbtn(to, "Any game", tr.appid === "any", function () { tr.appid = "any"; });
      rtGames.forEach(function (g) { tbtn(to, g.name, tr.appid === g.appid, function () { tr.appid = g.appid; }); });
    }
    var box = document.getElementById("rtsteps");
    box.innerHTML = rtEdit.steps.length ? "" : '<div class="shint">No steps yet: tap "+ Add step".</div>';
    rtEdit.steps.forEach(function (st, i) {
      var row = document.createElement("div");
      row.className = "rts";
      row.innerHTML = "<b>" + (i + 1) + "</b><span></span><button>▲</button><button>▼</button><button>✕</button>";
      row.querySelector("span").textContent = stepText(st);
      var bs = row.querySelectorAll("button");
      bs[0].disabled = i === 0;
      bs[1].disabled = i === rtEdit.steps.length - 1;
      bs[0].addEventListener("click", function () { rtEdit.steps.splice(i - 1, 0, rtEdit.steps.splice(i, 1)[0]); renderRtEditor(); });
      bs[1].addEventListener("click", function () { rtEdit.steps.splice(i + 1, 0, rtEdit.steps.splice(i, 1)[0]); renderRtEditor(); });
      bs[2].addEventListener("click", function () { rtEdit.steps.splice(i, 1); renderRtEditor(); });
      box.appendChild(row);
    });
    var del = document.getElementById("rtdel");
    del.style.display = rtEdit._new ? "none" : "";
  }
  function saveRoutines(list, msg) {
    return fetch("/api/routines/save", { method: "POST", headers: { "X-Token": TOKEN, "Content-Type": "application/json" },
                                         body: JSON.stringify(list) })
      .then(function (r) { return r.json(); })
      .then(function (j) { toast(j.ok ? (msg || j.text) : j.error, j.ok); if (j.ok) loadRoutines(); return j.ok; })
      .catch(function () { toast("PC unreachable"); return false; });
  }
  document.getElementById("rtsave").addEventListener("click", function () {
    rtEdit.name = document.getElementById("rtname").value.trim() || "Routine";
    var list = ((rtData || {}).routines || []).slice();
    if (rtEdit._new) { rtEdit.id = "r" + Date.now(); list.push(rtEdit); }
    else list = list.map(function (r) { return r.id === rtEdit.id ? rtEdit : r; });
    saveRoutines(list.map(function (r) { var c = {}; for (var k in r) if (k !== "_new") c[k] = r[k]; return c; }), "Saved " + rtEdit.name)
      .then(function (ok) { if (ok) document.getElementById("rted").classList.remove("open"); });
  });
  document.getElementById("rtdel").addEventListener("click", function () {
    var b = this;
    armTap(b, "Delete", function () {
      var list = ((rtData || {}).routines || []).filter(function (r) { return r.id !== rtEdit.id; });
      saveRoutines(list, "Deleted " + rtEdit.name).then(function (ok) {
        if (ok) document.getElementById("rted").classList.remove("open");
      });
    });
  });
  ["rted", "rtstep"].forEach(function (id) {
    document.getElementById(id).addEventListener("click", function (e) {
      if (e.target === this || e.target.closest(".tmclose")) this.classList.remove("open");
    });
  });
  // aggiungere un passo: prima il tipo, poi le sue opzioni
  document.getElementById("rtadd").addEventListener("click", function () {
    rtNew = { type: "app", app: "obs" };
    renderRtStep();
    document.getElementById("rtstep").classList.add("open");
  });
  var RT_DEFAULT_STEP = { app: { app: "obs" }, game: { appid: "" }, music: { action: "pause" }, volume: { value: 50 },
    mode: { intent: "night_on" }, obs: { cmd: "replay_start" }, alarm: { time: "07:30", priority: false }, timer: { min: 10 },
    shutdown: { min: 30 }, wait: { sec: 5 }, sink: { name: "", desc: "" }, lock: {} };
  function renderRtStep() {
    var tb = document.getElementById("rtstypes");
    tb.innerHTML = "";
    RT_TYPES.forEach(function (t) {
      if (!HAS_J && ["mode", "alarm", "timer", "shutdown"].indexOf(t[0]) >= 0) return;
      var b = document.createElement("button");
      b.textContent = t[1];
      if (rtNew.type === t[0]) b.className = "cur";
      b.addEventListener("click", function () {
        rtNew = JSON.parse(JSON.stringify(RT_DEFAULT_STEP[t[0]]));
        rtNew.type = t[0];
        if (t[0] === "game" && rtGames[0]) rtNew.appid = rtGames[0].appid;
        if (t[0] === "sink" && rtSinks[0]) { rtNew.name = rtSinks[0].name; rtNew.desc = rtSinks[0].desc; }
        renderRtStep();
      });
      tb.appendChild(b);
    });
    var ob = document.getElementById("rtsopts");
    ob.innerHTML = "";
    function opt(label, on, fn) {
      var b = document.createElement("button");
      b.textContent = label;
      if (on) b.className = "cur";
      b.addEventListener("click", function () { fn(); renderRtStep(); });
      ob.appendChild(b);
    }
    function num(text, minus, plus) {
      opt("−", false, minus);
      var n = document.createElement("div"); n.className = "num"; n.textContent = text; ob.appendChild(n);
      opt("+", false, plus);
    }
    var st = rtNew;
    switch (st.type) {
      case "app": ((rtData || {}).apps || []).forEach(function (a) { opt(a.label, st.app === a.id, function () { st.app = a.id; }); }); break;
      case "game": rtGames.forEach(function (g) { opt(g.name, st.appid === g.appid, function () { st.appid = g.appid; }); }); break;
      case "music": [["play", "Play"], ["pause", "Pause"], ["next", "Next song"]].forEach(function (m) {
        opt(m[1], st.action === m[0], function () { st.action = m[0]; }); }); break;
      case "volume": num(st.value + "%", function () { st.value = Math.max(0, st.value - 5); },
                         function () { st.value = Math.min(100, st.value + 5); }); break;
      case "mode": RT_MODES.forEach(function (m) { opt(m[1], st.intent === m[0], function () { st.intent = m[0]; }); }); break;
      case "obs": RT_OBS.forEach(function (m) { opt(m[1], st.cmd === m[0], function () { st.cmd = m[0]; }); }); break;
      case "alarm":
        var t = +st.time.slice(0, 2) * 60 + +st.time.slice(3);
        function setT(x) { x = (x + 1440) % 1440; st.time = pad2(Math.floor(x / 60)) + ":" + pad2(x % 60); }
        num(st.time, function () { setT(t - 15); }, function () { setT(t + 15); });
        opt("Loud", st.priority, function () { st.priority = !st.priority; }); break;
      case "timer": case "shutdown":
        var stp = function (m, d) { return m + d * (m >= 60 ? 15 : m >= 20 ? 5 : 1); };
        num(fmtDur(st.min * 60), function () { st.min = Math.max(1, stp(st.min, -1)); }, function () { st.min = Math.min(600, stp(st.min, 1)); }); break;
      case "wait": num(st.sec + " s", function () { st.sec = Math.max(1, st.sec - (st.sec > 10 ? 5 : 1)); },
                       function () { st.sec = Math.min(120, st.sec + (st.sec >= 10 ? 5 : 1)); }); break;
      case "sink": rtSinks.forEach(function (x) { opt(x.desc, st.name === x.name, function () { st.name = x.name; st.desc = x.desc; }); }); break;
      case "lock": ob.innerHTML = '<div class="shint">Locks the PC screen.</div>'; break;
    }
  }
  document.getElementById("rtsok").addEventListener("click", function () {
    if (rtNew.type === "game" && !rtNew.appid) { toast("Pick a game"); return; }
    if (rtNew.type === "sink" && !rtNew.name) { toast("Pick an audio output"); return; }
    rtEdit.steps.push(JSON.parse(JSON.stringify(rtNew)));
    document.getElementById("rtstep").classList.remove("open");
    renderRtEditor();
  });

