  // ---- Impostazioni ----
  // Interfaccia (tema, ordine delle schede, testo del reattore) salvata sul PC: vale per la pagina
  // dell'Echo e per quella del PC, che la ricevono in /api/status (campo settings, con rev).
  // La voce di Echo la salva EchoPad in ~/echo-voice/voce.json e Echo la rilegge da solo.
  var THEMES = [{ id: "arc", label: "Sky", c: "#4fd1ff" }, { id: "cobalt", label: "Cobalt", c: "#6f8cff" },
                { id: "orange", label: "Orange", c: "#ff9a3c" }, { id: "silver", label: "Silver", c: "#dfe7ee" }];
  var R_BIG = [["time", "Time"], ["seconds", "Time + seconds"], ["date", "Date"], ["cpu", "CPU temp"],
               ["none", "Nothing"]];
  var R_SMALL = [["none", "Nothing"], ["date", "Date"], ["day", "Weekday"], ["song", "Song"],
                 ["temps", "Temperatures"], ["modes", "Modes"]];
  var R_DAYS = ["SUNDAY", "MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY"];
  var R_MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
  var cfg = { theme: "cobalt", modeColors: false, viz: "on", order: ["pad", "music", "assistant", "notif"],
              reactorBig: "time", reactorSmall: "none", nightOn: false, nightFrom: "23:00", nightTo: "07:00",
              nightIdle: 3, nightBri: 3, coreStyle: "halo" };
  document.body.classList.add("core-halo");
  var cfgRev = -1, voiceCfg = null, voiceList = [], lastS = {}, sPane = "theme";

  function reactorBig(d) {
    var b = cfg.reactorBig;
    if (b === "none") return "";
    if (b === "date") return d.getDate() + " " + R_MONTHS[d.getMonth()];
    if (b === "cpu") { var t = (lastS.temps || {}).cpu; return (t == null ? "--" : t) + "°"; }
    var hm = pad2(d.getHours()) + ":" + pad2(d.getMinutes());
    return b === "seconds" ? hm + ":" + pad2(d.getSeconds()) : hm;
  }
  function reactorSmall(d, j) {
    var b = cfg.reactorSmall;
    if (b === "date") return R_DAYS[d.getDay()].slice(0, 3) + " " + d.getDate() + " " + R_MONTHS[d.getMonth()];
    if (b === "day") return R_DAYS[d.getDay()];
    if (b === "song") {
      var m = lastS.media || {};
      return m.title && m.status === "playing" ? m.title : "";
    }
    if (b === "temps") {
      var t = lastS.temps || {};
      return "CPU " + (t.cpu == null ? "--" : t.cpu) + "° · GPU " + (t.gpu == null ? "--" : t.gpu) + "°";
    }
    if (b === "modes") {
      var l = [j.private ? "PRIVATE" : "PUBLIC"];
      if (j.night) l.push("NIGHT");
      if (j.quiet) l.push("QUIET");
      if (j.dnd) l.push("DND");
      return l.join(" · ");
    }
    return "";
  }

  function updatePreview() {
    if (ui.mode !== "settings" || sPane !== "reactor") return;
    var d = new Date(), big = reactorBig(d), el = document.getElementById("srbigp");
    setText("srbigp", big);
    el.classList.toggle("long", big.length > 5);
    setText("srsmallp", reactorSmall(d, jData || {}));
  }
  setInterval(updatePreview, 500);

  function applyUi(c) {
    cfg = c;
    setAnimSpeed(c.animSpeed || 1);
    document.body.classList.toggle("core-halo", c.coreStyle !== "reactor");
    document.body.classList.toggle("detailed", c.layout === "detailed");
    document.body.classList.toggle("core-prism", c.vizColor === "prism");   // centro iridescente (11/12/2026)
    THEMES.forEach(function (t) { document.body.classList.toggle("th-" + t.id, t.id === c.theme && t.id !== "arc"); });
    var all = TABS.slice();
    TABS.length = 0;
    c.order.forEach(function (id) { all.forEach(function (t) { if (t.id === id) TABS.push(t); }); });
    all.forEach(function (t) { if (TABS.indexOf(t) < 0) TABS.push(t); });
    hiddenTabs = (c.hidden || []).slice();
    arrangePages(true);
    setTheme(jWanted);
    if (typeof rxSync === "function") rxSync();
    updateCenter();
    if (ui.mode === "settings") renderSettings();
  }
  function saveUi(patch) {
    var c = {};
    for (var k in cfg) c[k] = cfg[k];
    for (k in patch) c[k] = patch[k];
    applyUi(c);                                    // subito, senza aspettare il PC
    fetch("/api/settings", { method: "POST", headers: { "X-Token": TOKEN, "Content-Type": "application/json" },
                             body: JSON.stringify({ ui: patch }) })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        if (!j.ok) { toast(j.error || "Error"); return; }
        if (j.rev > cfgRev) { cfgRev = j.rev; applyUi(j.ui); }
      }).catch(function () { toast("PC unreachable"); });
  }
  function saveVoice(patch) {
    for (var k in patch) voiceCfg[k] = patch[k];
    renderSettings();
    fetch("/api/settings", { method: "POST", headers: { "X-Token": TOKEN, "Content-Type": "application/json" },
                             body: JSON.stringify({ voice: patch }) })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        if (!j.ok) { toast(j.error || "Error"); loadSettings(); return; }
        voiceCfg = j.voice;
        renderSettings();
      }).catch(function () { toast("PC unreachable"); });
  }
  function loadSettings() {
    api("/api/settings").then(function (j) {
      voiceCfg = j.voice;
      voiceList = j.voices || [];
      if (j.rev > cfgRev) { cfgRev = j.rev; applyUi(j.ui); }
      renderSettings();
    }).catch(function () { toast("PC unreachable"); });
  }

  var EYE_ON = '<svg viewBox="0 0 24 24" width="1em" height="1em" fill="none" stroke="currentColor" stroke-width="2" ' +
               'stroke-linejoin="round"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>';
  var EYE_OFF = '<svg viewBox="0 0 24 24" width="1em" height="1em" fill="none" stroke="currentColor" stroke-width="2" ' +
                'stroke-linejoin="round" stroke-linecap="round"><path d="M2 12s3.6-7 10-7c2 0 3.8.7 5.2 1.7M22 12s-3.6 7-10 7c-2 0-3.8-.7-5.2-1.7"/>' +
                '<path d="M3 3l18 18"/></svg>';
  function sBtn(cls, html, on, fn) {
    var b = document.createElement("button");
    if (cls) b.className = cls;
    b.innerHTML = html;
    b.classList.toggle("on", !!on);
    b.addEventListener("click", fn);
    return b;
  }
  function esc(t) { var d = document.createElement("div"); d.textContent = t; return d.innerHTML; }
  function speedX() { return voiceCfg ? Math.round(0.9 / voiceCfg.speed * 10) / 10 : 1; }
  // Settings -> Weather: si cerca la citta' per nome e si sceglie dall'elenco
  var swList = [];
  function renderWeatherPane() {
    setText("swcity", weather && weather.city ? "Now: " + weather.city : "No city chosen yet: search yours below.");
    var box = document.getElementById("swres");
    box.innerHTML = "";
    swList.forEach(function (c) {
      box.appendChild(sBtn("", "<b>" + esc(c.name) + "</b><small>" + esc(c.area || "") + "</small>", false, function () {
        fetch("/api/weather/set", { method: "POST", headers: { "X-Token": TOKEN, "Content-Type": "application/json" },
                                    body: JSON.stringify({ name: c.name, lat: c.lat, lon: c.lon }) })
          .then(function (r) { return r.json(); })
          .then(function (j) {
            if (!j.ok) { toast(j.error || "Error"); return; }
            swList = []; document.getElementById("swq").value = "";
            toast("Weather: " + j.city, true);
            weather = { city: j.city };
            loadWeather(true);
            renderWeatherPane();
          }).catch(function () { toast("PC not reachable"); });
      }));
    });
  }
  function weatherSearch() {
    var q = document.getElementById("swq").value.trim();
    if (q.length < 2) return;
    document.getElementById("swq").blur();
    api("/api/weather/search?q=" + encodeURIComponent(q)).then(function (j) {
      swList = j.results || [];
      if (!j.ok) toast(j.error || "Search failed");
      else if (!swList.length) toast("No city found");
      renderWeatherPane();
    }).catch(function () { toast("PC not reachable"); });
  }
  document.getElementById("swgo").addEventListener("click", weatherSearch);
  document.getElementById("swloc").addEventListener("click", function () {
    var b = this;
    b.classList.add("busy");
    api("/api/weather/locate", "POST").then(function (j) {
      b.classList.remove("busy");
      if (!j.ok) { toast(j.error || "Location not found"); return; }
      toast("Weather: " + j.city, true);
      weather = { city: j.city };
      loadWeather(true);
      renderWeatherPane();
    }).catch(function () { b.classList.remove("busy"); toast("PC not reachable"); });
  });
  // Settings -> Apps: le app del pannello EchoPad (max 6), nell'ordine in cui si toccano
  var appCat = null;
  function renderAppsPane() {
    if (!appCat) {
      api("/api/apps/catalog").then(function (j) { appCat = j; renderAppsPane(); }).catch(function () {});
      return;
    }
    var box = document.getElementById("sapps");
    box.innerHTML = "";
    appCat.apps.forEach(function (a) {
      var pos = appCat.on.indexOf(a.id);
      box.appendChild(sBtn("", (pos >= 0 ? "<b>" + (pos + 1) + "</b> " : "") + esc(a.icon + " " + a.label), pos >= 0, function () {
        var on = appCat.on.slice(), k = on.indexOf(a.id);
        if (k >= 0) on.splice(k, 1);
        else if (on.length >= 6) { toast("Up to 6 apps: tap one to remove it first"); return; }
        else on.push(a.id);
        fetch("/api/apps", { method: "POST", headers: { "X-Token": TOKEN, "Content-Type": "application/json" },
                             body: JSON.stringify({ apps: on }) })
          .then(function (r) { return r.json(); })
          .then(function (j) { if (!j.ok) { toast(j.error || "Error"); return; } appCat.on = j.apps; renderAppsPane(); loadPadApps(); })
          .catch(function () { toast("PC not reachable"); });
      }));
    });
  }
  document.getElementById("swq").addEventListener("keydown", function (e) { if (e.key === "Enter") weatherSearch(); });
  var pairSel = { where: "home", page: "panel" };     // Connect: in casa o ovunque (VPN), pannello o Control (12/12/2026)
  ["where", "page"].forEach(function (k) {
    document.querySelectorAll("#sp" + k + " button").forEach(function (b) {
      b.addEventListener("click", function () { pairSel[k] = b.dataset.v; loadPair(); });
    });
  });
  function loadPair() {
    api("/api/pair?where=" + pairSel.where + "&page=" + pairSel.page).then(function (j) {
      document.querySelectorAll("#spwhere button").forEach(function (b) { b.classList.toggle("on", b.dataset.v === pairSel.where); });
      document.querySelectorAll("#sppage button").forEach(function (b) { b.classList.toggle("on", b.dataset.v === pairSel.page); });
      var missing = pairSel.where === "away" && !j.vpn;
      document.getElementById("spnovpn").classList.toggle("hidden", !missing);
      document.getElementById("spair").classList.toggle("hidden", missing);
      setText("sphow", pairSel.where === "away" ? "With Tailscale on, scan the code with the phone's camera" +
                                                  (pairSel.page === "panel" ? (lastS && lastS.anywhere ? ", or type:" : ". EchoPad opens on your home Wi-Fi; on mobile data it says so and offers Control (change it below).") : ", or type:")
                                                : "On the same Wi-Fi, scan the code with the camera of a phone or tablet, or type:");
      if (missing) { setText("spurl", ""); return; }
      var q = document.getElementById("spqr");
      q.classList.toggle("none", !j.svg);
      q.innerHTML = j.svg || "QR code not available:<br>install python3-qrcode on the PC";
      setText("spurl", j.url);
    }).catch(function () { toast("PC not reachable"); });
  }
  function renderSettings() {
    renderNight();
    if (sPane === "weather") renderWeatherPane();
    if (sPane === "apps") renderAppsPane();
    if (sPane === "pair" && !document.querySelector("#spwhere .on")) loadPair();
    document.querySelectorAll("#snav button").forEach(function (b) { b.classList.toggle("on", b.dataset.s === sPane); });
    document.querySelectorAll(".spane").forEach(function (p) { p.classList.toggle("hidden", p.id !== "s-" + sPane); });
    // voce
    var vb = document.getElementById("svoices");
    vb.innerHTML = "";
    voiceList.forEach(function (v) {
      var on = voiceCfg && voiceCfg.voice === v.voice && (voiceCfg.speaker == null ? null : voiceCfg.speaker) === v.speaker;
      vb.appendChild(sBtn("", "<b>" + esc(v.label) + "</b><small>" + esc(v.sub) + "</small>", on, function () {
        saveVoice({ voice: v.voice, speaker: v.speaker });
      }));
    });
    var x = speedX();
    setText("sspeed", x.toFixed(1) + "×");
    document.getElementById("sslow").disabled = x <= 0.6;
    document.getElementById("sfast").disabled = x >= 1.5;
    var eff = voiceCfg ? voiceCfg.effect : 1;
    document.querySelectorAll("#seffect button").forEach(function (b) {
      b.classList.toggle("on", Math.abs(parseFloat(b.dataset.v) - eff) < 0.2);
    });
    // tema
    var tb = document.getElementById("sthemes");
    tb.innerHTML = "";
    THEMES.forEach(function (t) {
      var b = sBtn("", '<i style="background:' + t.c + ';box-shadow:0 0 1.8vh ' + t.c + '"></i>' + t.label,
                   cfg.theme === t.id, function () { saveUi({ theme: t.id }); });
      tb.appendChild(b);
    });
    document.querySelectorAll("#smodec button").forEach(function (b) {
      b.classList.toggle("on", (b.dataset.v === "1") === !!cfg.modeColors);
    });
    document.querySelectorAll("#sreact button").forEach(function (b) {
      b.classList.toggle("on", (b.dataset.v === "1") === !!cfg.themeReactive);
      b.style.opacity = (cfg.viz || "on") !== "intense" && b.dataset.v === "1" ? ".4" : "";   // serve Intense
    });
    document.querySelectorAll("#sanim button").forEach(function (b) {
      b.classList.toggle("on", +b.dataset.v === (cfg.animSpeed || 1));
    });
    document.querySelectorAll("#sstyle button").forEach(function (b) {
      b.classList.toggle("on", b.dataset.v === (cfg.coreStyle || "halo"));
    });
    document.querySelectorAll("#sviz button").forEach(function (b) {
      b.classList.toggle("on", b.dataset.v === (cfg.viz || "on"));
    });
    document.querySelectorAll("#svizst button").forEach(function (b) {
      b.classList.toggle("on", b.dataset.v === (cfg.vizStyle || "bars"));
    });
    document.querySelectorAll("#svizcol button").forEach(function (b) {
      b.classList.toggle("on", b.dataset.v === (cfg.vizColor || "theme"));
    });
    document.querySelectorAll("#svizbass button").forEach(function (b) {
      b.classList.toggle("on", b.dataset.v === (cfg.vizBass || "bottom"));
    });
    document.querySelectorAll("#svizspin button").forEach(function (b) {
      b.classList.toggle("on", b.dataset.v === (cfg.vizSpin ? "on" : "off"));
    });
    document.querySelectorAll("#smoment button").forEach(function (b) {
      b.classList.toggle("on", b.dataset.v === (cfg.momentPage ? "on" : "off"));
    });
    beatSyncShow(cfg.beatSync == null ? 130 : cfg.beatSync);
    document.querySelectorAll("#slayout button").forEach(function (b) {
      b.classList.toggle("on", b.dataset.v === (cfg.layout || "minimal"));
    });
    document.querySelectorAll("#sspk button").forEach(function (b) { b.classList.toggle("on", b.dataset.v === speakerPref()); });
    document.querySelectorAll("#sfollow button").forEach(function (b) { b.classList.toggle("on", (b.dataset.v === "on") === followPref()); });
    document.querySelectorAll("#sappu button").forEach(function (b) { b.classList.toggle("on", b.dataset.v === (cfg.appUpdate || "auto")); });
    var any = !!(lastS && lastS.anywhere);
    document.querySelectorAll("#sany button").forEach(function (b) { b.classList.toggle("on", (b.dataset.v === "1") === any); });
    document.getElementById("sanytxt").textContent = any
      ? "The panel opens anywhere, also on mobile data, through Tailscale (needed on the PC and on the phone). Use the Anywhere code. Whoever has the code can use it."
      : "The panel opens only on your home Wi‑Fi. Away from home, EchoPad Control still works.";
    var off = !!(lastS && lastS.offline);
    document.querySelectorAll("#soff button").forEach(function (b) { b.classList.toggle("on", (b.dataset.v === "1") === off); });
    document.getElementById("sofftxt").textContent = off
      ? "On: EchoPad and Echo don't contact any service on the internet. No weather, no lyrics, no ping. Everything else works."
      : "Off: weather, lyrics and the other features listed below can use the internet. Turn it on and nothing leaves your network.";
    renderAppUpdate();
    renderLock();
    if (window.EchoPadApp && window.EchoPadApp.isHome) {
      var home = window.EchoPadApp.isHome();
      document.querySelectorAll("#sapph button").forEach(function (b) { b.classList.toggle("on", (b.dataset.v === "1") === home); });
    }
    // una modalita' accesa copre il colore del tema: lo dico, se no sembra che il tema non funzioni
    var MODE_NAMES = { private: "Private mode", night: "Night mode", quiet: "Quiet mode", dnd: "Do not disturb",
                       micoff: "Mic off" };
    setText("sthint", cfg.modeColors && MODE_NAMES[jWanted] ?
            "⚠ " + MODE_NAMES[jWanted] + " is on: its colour covers the theme. Turn Mode colours off to see the theme anyway." : "");
    // ordine delle schede
    var ob = document.getElementById("sorder");
    ob.innerHTML = "";
    var nl = Math.ceil(TABS.filter(tabAvail).length / 2), cols = ["", ""].map(function () {
      var col = document.createElement("div");
      col.className = "sordcol";
      ob.appendChild(col);
      return col;
    });
    var vi = 0;
    TABS.forEach(function (t, i) {
      if (!tabAvail(t)) return;
      var row = document.createElement("div"), on = hubVisible(t);
      // in che pagina dell'hub finisce (le nascoste non contano; le spente si', grigie); ⏻ accende/spegne
      var isOff = t.id === "assistant" ? !assistantOn() : t.id === "security" ? secOff() : mods[t.id] === false;
      var where = on ? "P" + (Math.floor(vi / HUB_PER_PAGE) + 1) : "hid";
      if (on) vi++;
      row.className = "sord" + (on ? "" : " hidtab") + (isOff ? " off" : "");
      row.innerHTML = '<span class="n">' + where + '</span><span class="ic"></span><span class="lb"></span>';
      row.querySelector(".ic").innerHTML = tabIcon(t);
      row.querySelector(".lb").textContent = t.label;
      [[-1, "▲"], [1, "▼"]].forEach(function (mv) {
        var b = sBtn("", mv[1], false, function () {
          var o = TABS.map(function (x) { return x.id; }), k = i + mv[0];
          while (TABS[k] && !tabAvail(TABS[k])) k += mv[0];          // salta le schede che non ci sono
          o[i] = o[k]; o[k] = t.id;
          saveUi({ order: o });
        });
        b.disabled = i + mv[0] < 0 || i + mv[0] >= TABS.length;
        row.appendChild(b);
      });
      var hid = tabHidden(t);
      row.appendChild(sBtn("eye" + (hid ? " hid" : ""), hid ? EYE_OFF : EYE_ON, false, function () {
        var h = hiddenTabs.filter(function (x) { return x !== t.id; });
        if (!hid) h.push(t.id);
        hiddenTabs = h;
        arrangePages(true);
        renderSettings();
        saveUi({ hidden: h });
        toast(t.label + (hid ? " is back in the hub" : " is hidden from the hub. It keeps working"), true);
      }));
      if (t.id !== "assistant") {
        var pw = sBtn("pw", "⏻", false, function () { togglePower(t); setTimeout(renderSettings, 900); });
        row.appendChild(pw);
      }
      cols[i < nl ? 0 : 1].appendChild(row);
    });
    updatePreview();
    // reattore
    [["srbig", R_BIG, "reactorBig"], ["srsmall", R_SMALL, "reactorSmall"]].forEach(function (g) {
      var box = document.getElementById(g[0]);
      box.innerHTML = "";
      g[1].forEach(function (o) {
        box.appendChild(sBtn("", esc(o[1]), cfg[g[2]] === o[0], function () {
          var p = {}; p[g[2]] = o[0]; saveUi(p);
        }));
      });
    });
  }
  document.querySelectorAll("#snav > button").forEach(function (b) {
    b.addEventListener("click", function () { clearSearch(); sPane = b.dataset.s; renderSettings(); });
  });

  // --- Ricerca nelle impostazioni (19/12/2026): cerca nei titoli, nelle spiegazioni e nei pulsanti di ogni sezione
  var S_WORDS = {
    theme: "color dark look style appearance animation speed layout minimal detailed reactive cobalt sky",
    reactor: "centre halo reactor clock time text preview core",
    ring: "visualizer visualiser equalizer bars beat bpm pulse music spin bass prism blob dots twist line",
    tabs: "order hide show pages hub eye",
    apps: "buttons shortcuts programs launcher",
    weather: "city location forecast temperature",
    voice: "speak speech speed piper effect echo voice test",
    pair: "qr code phone iphone android connect device tailscale vpn mobile data outside away",
    app: "android apk home screen launcher update",
    lock: "password pin code lock security",
    night: "brightness dim sleep dark clock night",
    privacy: "offline internet data sends tracking telemetry",
    update: "version upgrade new release download"
  };
  function sNorm(t) {
    return (t || "").toLowerCase().replace(/colour/g, "color").replace(/centre/g, "center")
      .replace(/[^a-z0-9à-ù]+/g, " ").trim();
  }
  function sVisible(el, pane) {
    for (var n = el; n && n !== pane; n = n.parentElement) {
      if (n.classList.contains("hidden")) return false;
      if (!HAS_J && n.classList.contains("needj")) return false;
    }
    return true;
  }
  function settingsIndex() {
    var out = [], group = "";
    document.querySelectorAll("#snav > *").forEach(function (b) {
      if (b.classList.contains("sgrp")) { group = b.textContent.trim(); return; }
      if (b.tagName !== "BUTTON" || getComputedStyle(b).display === "none") return;
      var id = b.dataset.s, pane = document.getElementById("s-" + id), name = b.textContent.trim();
      if (!pane) return;
      out.push({ pane: id, el: null, title: name, where: group, hay: sNorm(name + " " + (S_WORDS[id] || "")), w: 3.2 });
      var cur = null, sec = "";
      Array.prototype.forEach.call(pane.querySelectorAll(".ssec, .slabel, .shint, button, .sseg, .stime, input"), function (el) {
        if (el.classList.contains("ssec")) { sec = el.textContent.trim(); cur = null; return; }
        if (el.classList.contains("slabel")) {
          var t = (el.firstChild && el.firstChild.nodeType === 3 ? el.firstChild.textContent : el.textContent).trim();
          if (!t || !sVisible(el, pane) || sNorm(t) === sNorm(name)) { cur = null; return; }
          cur = { pane: id, el: el, title: t, where: group + " › " + name + (sec ? " › " + sec : ""),
                  hay: sNorm(t + " " + el.textContent), w: 3, extra: "" };
          out.push(cur);
          return;
        }
        if (cur && sVisible(el, pane)) cur.extra += " " + (el.placeholder || el.textContent || "");
      });
    });
    out.forEach(function (it) { if (it.extra) it.hay += " " + sNorm(it.extra); });
    return out;
  }
  function searchSettings(q) {
    var words = sNorm(q).split(" ").filter(Boolean), box = document.getElementById("sres");
    document.getElementById("sqx").classList.toggle("hidden", !q);
    if (!words.length) { clearSearch(true); return; }
    document.querySelectorAll("#snav > button").forEach(function (b) { b.classList.remove("on"); });
    document.querySelectorAll(".spane").forEach(function (p) { p.classList.toggle("hidden", p.id !== "s-search"); });
    var hits = [];
    settingsIndex().forEach(function (it) {
      var hw = it.hay.split(" "), tw = sNorm(it.title).split(" "), score = 0;
      for (var i = 0; i < words.length; i++) {
        var w = words[i];
        if (tw.some(function (x) { return x.indexOf(w) === 0; })) score += 3;
        else if (hw.some(function (x) { return x.indexOf(w) === 0; })) score += 1;
        else if (w.length >= 4 && it.hay.indexOf(w) >= 0) score += 0.5;
        else return;
      }
      hits.push({ it: it, score: score * it.w });
    });
    hits.sort(function (a, b) { return b.score - a.score; });
    box.innerHTML = "";
    if (!hits.length) { box.innerHTML = '<div class="snone">Nothing found for "' + esc(q) + '"</div>'; return; }
    hits.slice(0, 14).forEach(function (h) {
      var title = esc(h.it.title);
      words.forEach(function (w) {
        title = title.replace(new RegExp("(^|\\s)(" + w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "i"), "$1<mark>$2</mark>");
      });
      var b = sBtn("sresit", "<span>" + title + "</span><small>" + esc(h.it.where) + "</small>", false, function () { openFound(h.it); });
      box.appendChild(b);
    });
    document.getElementById("s-search").scrollTop = 0;
  }
  function openFound(it) {
    clearSearch();
    sPane = it.pane;
    renderSettings();
    var pane = document.getElementById("s-" + it.pane), nb = document.querySelector('#snav > button[data-s="' + it.pane + '"]');
    if (nb) {                                    // anche il menu a sinistra mostra la sezione aperta
      var nav = document.getElementById("snav");
      if (nb.offsetTop < nav.scrollTop || nb.offsetTop + nb.offsetHeight > nav.scrollTop + nav.clientHeight)
        nav.scrollTop = Math.max(0, nb.offsetTop - nav.clientHeight / 2);
    }
    if (!it.el) { pane.scrollTop = 0; return; }
    var el = it.el;
    pane.scrollTop = Math.max(0, el.offsetTop - pane.offsetTop - pane.clientHeight * 0.15);
    el.classList.remove("sflash"); void el.offsetWidth; el.classList.add("sflash");
    setTimeout(function () { el.classList.remove("sflash"); }, 1700);
  }
  function clearSearch(keepFocus) {
    var q = document.getElementById("sq");
    if (!keepFocus) { q.value = ""; q.blur(); }
    document.getElementById("sqx").classList.add("hidden");
    if (!document.getElementById("s-search").classList.contains("hidden")) renderSettings();
  }
  document.getElementById("sq").addEventListener("input", function (e) { searchSettings(e.target.value); });
  document.getElementById("sq").addEventListener("keydown", function (e) {
    if (e.key === "Enter") { var f = document.querySelector("#sres .sresit"); if (f) f.click(); }
    if (e.key === "Escape") clearSearch();
  });
  document.getElementById("sqx").addEventListener("click", function () { clearSearch(); });
  document.querySelectorAll("#sany button").forEach(function (b) {
    b.addEventListener("click", function () {
      api("/api/anywhere?on=" + b.dataset.v, "POST").then(function (j) {
        if (!j.ok) return;
        lastS.anywhere = j.anywhere; renderSettings();
        toast(j.anywhere ? "EchoPad now opens on mobile data too" : "EchoPad opens only on your home Wi‑Fi", true);
      }).catch(function () { toast("PC not reachable"); });
    });
  });
  document.querySelectorAll("#soff button").forEach(function (b) {
    b.addEventListener("click", function () {
      api("/api/privacy?offline=" + b.dataset.v, "POST").then(function (j) {
        if (!j.ok) return;
        lastS.offline = j.offline; renderSettings();
        toast(j.offline ? "Offline mode on: nothing leaves your network" : "Offline mode off", true);
        if (typeof loadWeather === "function") loadWeather(true);
      }).catch(function () { toast("PC not reachable"); });
    });
  });
  document.getElementById("sslow").addEventListener("click", function () {
    if (voiceCfg) saveVoice({ speed: Math.round(0.9 / Math.max(0.6, speedX() - 0.1) * 1000) / 1000 });
  });
  document.getElementById("sfast").addEventListener("click", function () {
    if (voiceCfg) saveVoice({ speed: Math.round(0.9 / Math.min(1.5, speedX() + 0.1) * 1000) / 1000 });
  });
  document.querySelectorAll("#seffect button").forEach(function (b) {
    b.addEventListener("click", function () { if (voiceCfg) saveVoice({ effect: parseFloat(b.dataset.v) }); });
  });
  document.querySelectorAll("#smodec button").forEach(function (b) {
    b.addEventListener("click", function () { saveUi({ modeColors: b.dataset.v === "1" }); });
  });
  document.querySelectorAll("#sreact button").forEach(function (b) {
    b.addEventListener("click", function () {
      if (b.dataset.v === "1" && (cfg.viz || "on") !== "intense") { toast("Set Center → Music ring to Intense first"); return; }
      saveUi({ themeReactive: b.dataset.v === "1" });
    });
  });
  document.querySelectorAll("#sanim button").forEach(function (b) {
    b.addEventListener("click", function () { setAnimSpeed(+b.dataset.v); saveUi({ animSpeed: +b.dataset.v }); });
  });
  document.querySelectorAll("#sstyle button").forEach(function (b) {
    b.addEventListener("click", function () { saveUi({ coreStyle: b.dataset.v }); });
  });
  document.querySelectorAll("#sviz button").forEach(function (b) {
    b.addEventListener("click", function () { saveUi({ viz: b.dataset.v }); });
  });
  document.querySelectorAll("#svizst button").forEach(function (b) {
    b.addEventListener("click", function () { saveUi({ vizStyle: b.dataset.v }); });
  });
  document.querySelectorAll("#svizcol button").forEach(function (b) {
    b.addEventListener("click", function () { saveUi({ vizColor: b.dataset.v }); });
  });
  document.querySelectorAll("#svizbass button").forEach(function (b) {
    b.addEventListener("click", function () { saveUi({ vizBass: b.dataset.v }); });
  });
  document.querySelectorAll("#svizspin button").forEach(function (b) {
    b.addEventListener("click", function () { saveUi({ vizSpin: b.dataset.v === "on" }); });
  });
  document.querySelectorAll("#smoment button").forEach(function (b) {
    b.addEventListener("click", function () { saveUi({ momentPage: b.dataset.v === "on" }); });
  });
  // battiti in anticipo (07/12/2026): quanto prima del battito previsto pulsa il centro, in ms
  function beatSyncShow(v) {
    var box = document.getElementById("sbeat");
    box.dataset.v = v;
    box.querySelector("b").textContent = v === 0 ? "on time" : Math.abs(v) + " ms " + (v > 0 ? "earlier" : "later");
  }
  document.querySelectorAll("#sbeat button").forEach(function (b) {
    b.addEventListener("click", function () {
      var v = Math.max(-300, Math.min(400, (+document.getElementById("sbeat").dataset.v || 0) + (+b.dataset.d)));
      beatSyncShow(v); saveUi({ beatSync: v });
    });
  });
  document.querySelectorAll("#slayout button").forEach(function (b) {
    b.addEventListener("click", function () { saveUi({ layout: b.dataset.v }); });
  });
  // dentro l'app Android (24/11/2026): "Forget this PC" torna alla schermata per collegarsi a un altro PC
  if (window.EchoPadApp) {
    document.getElementById("snavapp").classList.remove("hidden");
    document.querySelectorAll("#sappu button").forEach(function (b) {
      b.addEventListener("click", function () { saveUi({ appUpdate: b.dataset.v }); });
    });
    document.getElementById("sappgo").addEventListener("click", function () { startAppUpdate(true); });
    if (window.EchoPadApp.setHome) {                 // app 0.2.0+: schermata Home (Echo Show, tablet)
      document.querySelectorAll(".apph").forEach(function (x) { x.classList.remove("hidden"); });
      document.querySelectorAll("#sapph button").forEach(function (b) {
        b.addEventListener("click", function () {
          window.EchoPadApp.setHome(b.dataset.v === "1");
          setTimeout(renderSettings, 300);
          if (b.dataset.v === "1") toast("Choose EchoPad and \"Always\"", true);
        });
      });
    }
    document.getElementById("sforget").addEventListener("click", function () {
      var b = this;
      if (!b.classList.contains("armed")) {          // due tocchi, come "Clear all"
        b.classList.add("armed"); b.textContent = "Tap again to forget";
        setTimeout(function () { b.classList.remove("armed"); b.textContent = "Forget this PC"; }, 3000);
        return;
      }
      window.EchoPadApp.forget();
    });
  }
  // dentro l'app per iPhone (12/12/2026)
  if (window.EchoPadIOS) {
    document.getElementById("siosrow").classList.remove("hidden");
    document.getElementById("siosforget").addEventListener("click", function () { window.EchoPadIOS.forget(); });
  }
  if (IS_ECHO) navLoop();
  document.querySelectorAll("#sfollow button").forEach(function (b) {
    b.addEventListener("click", function () {
      try { localStorage.setItem("echopad.follow", b.dataset.v); } catch (e) {}
      renderSettings();
      toast(b.dataset.v === "on" ? "This screen follows the PC" : "This screen stays where you leave it", true);
    });
  });
  document.querySelectorAll("#sspk button").forEach(function (b) {
    b.addEventListener("click", function () {
      try { localStorage.setItem("echopad.speaker", b.dataset.v); } catch (e) {}
      setSpeaker(typeof lastStatus !== "undefined" && lastStatus ? lastStatus.speaker : false);
      renderSettings();
      toast(b.dataset.v === "off" ? "Echo won't speak on this device" : b.dataset.v === "on" ? "Echo speaks on this device" : "Automatic", true);
    });
  });
  document.getElementById("stest").addEventListener("click", function () {
    var btn = this;
    if (btn.classList.contains("busy")) return;
    if (!assistantOn()) { toast("Echo is off: turn it on from the hub"); return; }
    if (jData && jData.quiet) toast("Quiet mode is on: Echo won't speak", false);
    btn.classList.add("busy");
    function done() { btn.classList.remove("busy"); }
    api("/api/assistant/mode/voice_test", "POST").then(function (j) {
      if (!j.ok) { done(); toast(j.error || "Error"); return; }
      var tries = 0;
      (function wait() {
        api("/api/assistant/mode/result?id=" + j.id).then(function (r) {
          if (r.done) { done(); toast(r.text, r.ok); return; }
          if (++tries < 60) setTimeout(wait, 300);
          else { done(); toast("No answer from Echo"); }
        }).catch(function () { done(); toast("PC unreachable"); });
      })();
    }).catch(function () { done(); toast("PC unreachable"); });
  });
  document.getElementById("bset").addEventListener("click", function () {
    setMode(ui.mode === "settings" ? "hub" : "settings");
  });

