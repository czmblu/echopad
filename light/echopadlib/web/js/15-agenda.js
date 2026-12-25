  // ---- Scheda Agenda (22/11/2026): appuntamenti, promemoria e sveglie di Echo divisi per giorno ----
  var agNew = { kind: "event", day: 0, mins: 9 * 60, allDay: false }, agSig = "";
  function agDayName(ts) {
    var w = dayWord(ts);
    if (w === "Today" || w === "Tomorrow") return w.toUpperCase();
    var d = new Date(ts * 1000);
    return R_DAYS[d.getDay()] + " " + d.getDate() + " " + R_MONTHS[d.getMonth()];
  }
  function renderAgenda(force) {
    var j = jData || {}, items = [];
    (j.events || []).forEach(function (e) { items.push({ k: "event", id: e.id, title: e.title, at: e.at, allDay: e.all_day }); });
    (j.reminders || []).forEach(function (e) { items.push({ k: "reminder", id: e.id, title: e.title, at: e.at }); });
    (j.alarms || []).forEach(function (e) { items.push({ k: "alarm", id: e.id, at: e.at,
      title: (e.priority ? "Loud alarm" : "Alarm") + (e.repeat && e.repeat.length ? " · " + repWord(e.repeat) : "") }); });
    items.sort(function (a, b) { return a.at - b.at || (b.allDay ? 1 : 0) - (a.allDay ? 1 : 0); });
    if (mods.agenda !== false) {
      var nx = items.filter(function (x) { return x.k !== "alarm"; })[0];
      cardSub("agenda", nx ? (dayWord(nx.at) === "Today" ? (nx.allDay ? "" : hhmm(nx.at) + " ") : dayWord(nx.at).slice(0, 3) + " ") + nx.title : "");
    }
    if (ui.mode !== "agenda") return;
    var sig = JSON.stringify(items);
    if (sig === agSig && !force) return;
    agSig = sig;
    var box = document.getElementById("aglist");
    box.innerHTML = items.length ? "" : '<div class="shint">Nothing planned. Tap + to add an appointment or a reminder.</div>';
    var groups = {};
    items.forEach(function (x) { var k = agDayName(x.at); (groups[k] = groups[k] || []).push(x); });
    Object.keys(groups).forEach(function (k) {
      var g = document.createElement("div");
      g.className = "agday" + (k === "TODAY" ? " today" : "");
      g.innerHTML = "<b>" + esc(k) + "</b>";
      groups[k].forEach(function (x) {
        var r = document.createElement("div");
        r.className = "agi";
        r.innerHTML = '<div class="t' + (x.allDay ? " ad" : "") + '"></div><div class="w"><span></span><small></small></div><button>✕</button>';
        r.querySelector(".t").textContent = x.allDay ? "ALL DAY" : hhmm(x.at);
        r.querySelector("span").textContent = (x.k === "alarm" ? "⏰ " : x.k === "reminder" ? "🔔 " : "") + x.title;
        r.querySelector("small").textContent = { event: "Appointment", reminder: "Reminder", alarm: "Alarm" }[x.k];
        var b = r.querySelector("button");
        b.addEventListener("click", function () { armTap(b, "✕", function () { clockCmd(x.k + "_cancel", { id: x.id }, b); }); });
        g.appendChild(r);
      });
      box.appendChild(g);
    });
  }
  setInterval(function () { if (ui.mode === "agenda" || ui.mode === "hub") renderAgenda(); }, 2000);
  function renderAgNew() {
    chips("agkind", [["event", "Appointment"], ["reminder", "Reminder"]], agNew.kind, function (v) {
      agNew.kind = v; if (v === "reminder") agNew.allDay = false; renderAgNew(); });
    var d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() + agNew.day);
    setText("agday", agNew.day === 0 ? "Today" : agNew.day === 1 ? "Tomorrow" :
      R_DAYS[d.getDay()].slice(0, 3) + " " + d.getDate() + " " + R_MONTHS[d.getMonth()]);
    setText("agtime", agNew.allDay ? "—" : pad2(Math.floor(agNew.mins / 60)) + ":" + pad2(agNew.mins % 60));
    var ad = document.getElementById("agallday");
    ad.style.display = agNew.kind === "event" ? "" : "none";
    ad.classList.toggle("cur", agNew.allDay);
  }
  (function () {
    document.getElementById("agadd").addEventListener("click", function () {
      var n = new Date();
      agNew = { kind: "event", day: 0, mins: Math.min(23 * 60 + 45, Math.ceil((n.getHours() * 60 + n.getMinutes() + 30) / 15) * 15), allDay: false };
      document.getElementById("agtitle").value = "";
      renderAgNew();
      document.getElementById("agnew").classList.add("open");
    });
    document.getElementById("agnew").addEventListener("click", function (e) {
      if (e.target === this || e.target.closest(".tmclose")) this.classList.remove("open");
    });
    document.getElementById("agdm").addEventListener("click", function () { agNew.day = Math.max(0, agNew.day - 1); renderAgNew(); });
    document.getElementById("agdp").addEventListener("click", function () { agNew.day = Math.min(59, agNew.day + 1); renderAgNew(); });
    document.getElementById("agtm").addEventListener("click", function () { agNew.mins = (agNew.mins + 1440 - 15) % 1440; renderAgNew(); });
    document.getElementById("agtp").addEventListener("click", function () { agNew.mins = (agNew.mins + 15) % 1440; renderAgNew(); });
    document.getElementById("agallday").addEventListener("click", function () { agNew.allDay = !agNew.allDay; renderAgNew(); });
    document.getElementById("agsave").addEventListener("click", function () {
      var title = document.getElementById("agtitle").value.trim();
      if (!title) { toast("Write what it is first"); return; }
      var d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() + agNew.day);
      var at = d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate()) + "T" +
               (agNew.allDay ? "00:00" : pad2(Math.floor(agNew.mins / 60)) + ":" + pad2(agNew.mins % 60));
      clockCmd(agNew.kind + "_add", { title: title, at: at, all_day: agNew.allDay }, this, function () {
        document.getElementById("agnew").classList.remove("open");
        agSig = "";
      });
    });
  })();

