  // ---- Scheda Info: tutti i parametri (21/11/2026) ----
  // Dati da /api/status (musica, OBS, temperature, schede), /api/assistant (modalita', timer, sveglie) e
  // /api/info (PC, GPU, audio, batterie, rete, Echo via ADB). Si aggiorna ogni 2 s solo mentre e' aperta.
  // Per aggiungere un parametro: una riga in INFO_PANELS e il suo valore in infoValues().
  var lastStatus = null, info = null, rtAutoSeen = null;
  var INFO_PANELS = [
    { t: "Music", ico: "music", rows: [["m_player", "Player"], ["m_status", "Status"], ["m_title", "Song"],
      ["m_artist", "Artist"], ["m_album", "Album"], ["m_pos", "Position"], ["m_vol", "Volume"], ["m_shuffle", "Shuffle"],
      ["m_repeat", "Repeat"], ["m_like", "Like"], ["m_script", "YTM link"]] },
    { t: "Echo", ico: "assistant", need: "needj", rows: [["j_service", "Service"], ["j_alive", "Responding"], ["j_mic", "Listening"],
      ["j_live", "Now"], ["j_private", "Private"], ["j_night", "Night"], ["j_quiet", "Quiet"], ["j_dnd", "Do not disturb"],
      ["j_voice", "Voice"], ["j_shutdown", "Shutdown"], ["j_timers", "Timers"], ["j_alarm", "Next alarm"],
      ["j_rem", "Reminders"]] },
    { t: "OBS", ico: "rec", rows: [["o_run", "OBS"], ["o_rec", "Recording"], ["o_replay", "Replay buffer"]] },
    { t: "PC", ico: "pc", rows: [["p_os", "System"], ["p_kernel", "Kernel"], ["p_up", "Uptime"], ["p_cpu", "CPU"],
      ["p_load", "Load"], ["p_gpu", "GPU"], ["p_vram", "VRAM"], ["p_gpow", "GPU power"], ["p_ram", "RAM"],
      ["p_swap", "Swap"], ["p_disk", "Disk"], ["p_alerts", "Alerts"]] },
    { t: "Audio", ico: "audio", rows: [["a_out", "Output"], ["a_vol", "PC volume"], ["a_mic", "Default mic"],
      ["a_call", "Discord call"], ["a_hp", "Headphones"], ["a_mouse", "Mouse"]] },
    { t: "Network", ico: "net", rows: [["n_ip", "PC address"], ["n_ping", "Internet"]] },
    { t: "Device", ico: "echo", need: "needadb", rows: [["e_ip", "Address"], ["e_seen", "Page"], ["e_adb", "ADB"], ["e_bri", "Brightness"],
      ["e_vol", "Media volume"], ["e_up", "Uptime"], ["e_audio", "Audio"]] },
    { t: "EchoPad", ico: "pad", rows: [["x_build", "Build"], ["x_up", "Server up"], ["x_tabs", "Tabs off"],
      ["x_theme", "Theme"], ["x_notif", "Notifications"], ["x_weather", "Weather"]] }
  ];
  // icone in piu' per i riquadri (stesso stile delle schede)
  TAB_ICONS.audio = '<path d="M4 15.4v-3.6a8 8 0 0 1 16 0v3.6"/><rect x="2.8" y="13.2" width="4.4" height="7" rx="1.6"/>' +
                    '<rect x="16.8" y="13.2" width="4.4" height="7" rx="1.6"/>';
  TAB_ICONS.net = '<path d="M2.6 9.2a13.4 13.4 0 0 1 18.8 0M5.8 12.6a8.8 8.8 0 0 1 12.4 0M9 16a4.2 4.2 0 0 1 6 0"/>' +
                  '<circle class="f" cx="12" cy="19.2" r="1.3"/>';
  TAB_ICONS.echo = '<rect x="2.6" y="4.4" width="18.8" height="12.6" rx="2.4"/><path d="M6 20h12"/><circle cx="12" cy="10.7" r="2.6"/>';
  function buildInfo() {
    var g = document.getElementById("infogrid");
    INFO_PANELS.forEach(function (p) {
      var d = document.createElement("div");
      d.className = "ipan " + (p.need || "");
      d.innerHTML = '<div class="jlabel">' + tabIcon({ ico: p.ico }) + '<span></span></div>';
      d.querySelector(".jlabel span").textContent = p.t.toUpperCase();
      p.rows.forEach(function (r) {
        var row = document.createElement("div");
        row.className = "irow";
        row.innerHTML = '<span></span><b id="i_' + r[0] + '" class="na">—</b>';
        row.querySelector("span").textContent = r[1];
        d.appendChild(row);
      });
      g.appendChild(d);
    });
  }
  buildInfo();
  function loadInfo() {
    if (mods.info === false) return;
    api("/api/info").then(function (j) { info = j; renderInfo(); }).catch(function () { renderInfo(); });
    pollAssistant();
  }
  setInterval(function () { if (ui.mode === "info") loadInfo(); }, 2000);
  // nell'hub la scheda dice la cosa piu' importante: registrazione, allarmi di temperatura, Echo spento
  setInterval(function () {
    if (ui.mode !== "hub" || mods.info === false || !lastStatus) return;
    var t = lastStatus.temps || {};
    cardSub("info", lastStatus.obs ? "● Recording" : (t.alerts || []).length ? "⚠ " + t.alerts[0] :
                    HAS_J && !assistantOn() ? "Echo off" : "All OK");
  }, 2000);
  function gb(b) { return (b / 1073741824).toFixed(b >= 10737418240 ? 0 : 1) + " GB"; }
  function agoSec(sec) {
    if (sec == null) return null;
    sec = Math.max(0, Math.round(sec));
    if (sec < 60) return sec + " s";
    if (sec < 3600) return Math.floor(sec / 60) + " min";
    if (sec < 86400) return Math.floor(sec / 3600) + " h " + Math.floor(sec % 3600 / 60) + " min";
    return Math.floor(sec / 86400) + " d " + Math.floor(sec % 86400 / 3600) + " h";
  }
  function onOff(v, onText, offText) { return v == null ? null : [v ? (onText || "On") : (offText || "Off"), v ? "on" : "off"]; }
  function infoValues() {
    var s = lastStatus || {}, m = s.media || {}, j = jData || {}, I = info || {}, now = clockNow();
    var pc = I.pc || {}, sl = I.slow || {}, au = I.audio || {}, ob = I.obs || {}, ec = I.echo || {}, ji = I.assistant || {};
    var t = s.temps || {}, g = sl.gpu || {}, v = {};
    var pcDown = Date.now() - lastStatusOk > 12000;
    // musica
    var src = m.source || "";
    v.m_player = m.status === "missing" ? null : /music\.youtube/.test(src) ? "YouTube Music" :
                 (src.match(/id=(?:app|site):([^&]+)/) || [])[1] || (m.title ? "Other" : null);
    v.m_status = m.status ? [{ playing: "Playing", paused: "Paused", stopped: "Stopped" }[m.status] || m.status,
                             m.status === "playing" ? "on" : "off"] : null;
    v.m_title = m.title || null;
    v.m_artist = m.artist || null;
    v.m_album = m.album || null;
    v.m_pos = m.length ? fmtLeft(m.position || 0) + " / " + fmtLeft(m.length) : null;
    v.m_vol = s.volume == null ? null : s.muted ? ["Muted (" + s.volume + "%)", "warn"] : s.volume + "%";
    v.m_shuffle = onOff(m.shuffle);
    v.m_repeat = m.repeat ? [{ ALL: "All", ONE: "One", NONE: "Off" }[m.repeat] || m.repeat, m.repeat === "NONE" ? "off" : "on"] : null;
    v.m_like = m.like ? { LIKE: "👍 Liked", DISLIKE: "👎 Disliked", INDIFFERENT: "—" }[m.like] || m.like : null;
    v.m_script = I.ytm ? (I.ytm.ago < 10 ? ["Connected · v" + (I.ytm.ver || "?"), I.ytm.ver === I.ytm_version ? "on" : "warn"] :
                          ["Last seen " + agoSec(I.ytm.ago) + " ago", "off"]) : info ? ["Not connected", "off"] : null;
    // Echo
    var svc = (s.modules || {}).assistant || ji.service;
    v.j_service = svc ? [svc === "active" ? "Active" + (sl.assistant_since ? " · " + agoSec(Date.now() / 1000 - sl.assistant_since) : "") :
                         svc.charAt(0).toUpperCase() + svc.slice(1), svc === "active" ? "on" : svc === "failed" ? "bad" : "off"] : null;
    v.j_alive = j.alive ? [agoSec(now - j.alive) + " ago", assistantAlive() ? "on" : "bad"] : null;
    v.j_mic = j.mic_off == null ? null : onOff(!j.mic_off, "Mic on", "Mic off");
    v.j_live = ji.live ? ji.live.charAt(0).toUpperCase() + ji.live.slice(1) : null;
    v.j_private = onOff(j.private); v.j_night = onOff(j.night); v.j_quiet = onOff(j.quiet); v.j_dnd = onOff(j.dnd);
    var vc = ji.voice;
    v.j_voice = vc ? (vc.label || vc.voice) + " · " + (+vc.speed || 1).toFixed(1) + "× · " +
                     ({ 0: "no effect", 0.5: "light", 1: "full" }[vc.effect] || "effect " + vc.effect) : null;
    v.j_shutdown = j.shutdown ? ["in " + fmtLeft(j.shutdown.end - now), "warn"] : jData ? ["None", "off"] : null;
    var tms = (j.timers || []).filter(function (x) { return x.end > now; });
    v.j_timers = jData ? (tms.length ? tms.length + " · next " + fmtLeft(tms[0].end - now) : "None") : null;
    var al = (j.alarms || [])[0];
    v.j_alarm = jData ? (al ? hhmm(al.at) + " " + dayWord(al.at).toLowerCase() + (al.priority ? " · priority" : "") : "None") : null;
    v.j_rem = jData ? String((j.reminders || []).length) : null;
    // OBS
    v.o_run = info ? onOff(ob.rec != null, "Running", "Closed") : null;
    v.o_rec = ob.rec == null ? null : ob.rec ? ["Yes" + (ob.since ? " · " + fmtLeft(Date.now() / 1000 - ob.since) : ""), "bad"] : ["No", "off"];
    v.o_replay = ob.rec == null ? null : onOff(ob.replay);
    // PC
    v.p_os = pc.os || null;
    v.p_kernel = pc.kernel || null;
    v.p_up = pc.uptime != null ? agoSec(pc.uptime) : null;
    v.p_cpu = t.cpu != null ? [t.cpu + "°C · " + (t.use != null ? t.use + "%" : "?"), t.cpu >= 85 ? "bad" : t.cpu >= 75 ? "warn" : ""]
      : t.hint ? [(t.use != null ? t.use + "% · " : "") + "temp: " + t.hint, ""] : null;   // Windows senza sensori
    v.p_load = pc.load != null ? pc.load.toFixed(2) + " / " + pc.cpus : null;
    v.p_gpu = t.gpu != null ? [t.gpu + "°C" + (g.use != null ? " · " + g.use + "%" : "") + (g.fan != null ? " · fan " + g.fan + "%" : ""),
                                t.gpu >= 83 ? "bad" : t.gpu >= 75 ? "warn" : ""] : null;
    v.p_vram = g.vram != null ? (g.vram / 1024).toFixed(1) + " / " + Math.round(g.vram_total / 1024) + " GB" : null;
    v.p_gpow = g.power != null ? g.power + " W" : null;
    v.p_ram = pc.ram_total ? gb(pc.ram) + " / " + gb(pc.ram_total) : null;
    v.p_swap = pc.swap != null ? (pc.swap ? gb(pc.swap) : "Unused") : null;
    v.p_disk = pc.disk_total ? [gb(pc.disk) + " / " + gb(pc.disk_total), pc.disk / pc.disk_total > 0.9 ? "warn" : ""] : null;
    v.p_alerts = t.alerts ? (t.alerts.length ? [t.alerts.join(", "), "bad"] : ["None", "on"]) : null;
    // audio
    v.a_out = au.output ? au.output + (au.bluetooth ? " · BT" : "") : null;
    v.a_vol = au.volume != null ? (au.muted ? ["Muted", "warn"] : au.volume + "%") : null;
    v.a_mic = au.mic ? [au.mic, au.mic_muted ? "warn" : ""] : null;
    v.a_call = s.call == null ? null : onOff(s.call, "In call", "No");
    v.a_hp = sl.headphones ? [sl.headphones.name + " · " + sl.headphones.level + "%", sl.headphones.level <= 20 ? "warn" : "on"] :
             info && sl.ping !== undefined ? ["Not connected", "off"] : null;
    v.a_mouse = sl.mouse != null ? [sl.mouse + "%", sl.mouse <= 20 ? "warn" : "on"] : null;
    // rete
    v.n_ip = pc.ip || null;
    v.n_ping = sl.ping !== undefined ? (sl.ping != null ? ["Online · " + sl.ping + " ms", "on"] : ["Offline", "bad"]) : null;
    // Echo
    v.e_ip = ec.ip || null;
    v.e_seen = ec.seen != null ? [ec.seen < 10 ? "Connected" : "Last seen " + agoSec(ec.seen) + " ago", ec.seen < 10 ? "on" : "warn"] : null;
    v.e_adb = ec.adb == null ? null : onOff(ec.adb, ec.link === "usb" ? "Connected (USB)" : "Connected", "Unreachable");
    v.e_bri = ec.brightness != null ? ec.brightness + "%" : null;
    v.e_vol = ec.volume != null ? ec.volume + "%" : null;
    v.e_up = ec.uptime != null ? agoSec(ec.uptime) : null;
    v.e_audio = SPEAKER ? onOff(!!audioCtx && audioCtx.state === "running", "Unlocked", "Locked") : "Not on this device";
    // EchoPad
    var xe = I.echopad || {};
    v.x_build = s.build || xe.build || null;
    v.x_up = xe.uptime != null ? agoSec(xe.uptime) : null;
    var off = TABS.filter(function (x) { return x.id === "assistant" ? !assistantOn() : mods[x.id] === false; })
                  .map(function (x) { return x.label; });
    v.x_tabs = lastStatus ? (off.length ? [off.join(", "), "warn"] : ["None", "on"]) : null;
    var ui2 = (s.settings || {}).ui || {};
    v.x_theme = ui2.theme ? (THEMES.filter(function (t) { return t.id === ui2.theme; })[0] || { label: ui2.theme }).label + (ui2.modeColors === false ? " · fixed" : " · mode colours") : null;
    v.x_notif = s.notif ? s.notif.unread + " new · " + s.notif.count + " saved" : null;
    var wc = weather && weather.current;
    v.x_weather = wc ? Math.round(wc.temperature_2m) + "° · " + wmo(wc.weather_code, wc.is_day).text : null;
    if (pcDown) Object.keys(v).forEach(function (k) { if (k !== "e_audio") v[k] = v[k] && [[].concat(v[k])[0], "na"]; });
    return v;
  }
  function renderInfo() {
    var v = infoValues();
    if (ui.mode !== "info") return;
    Object.keys(v).forEach(function (k) {
      var el = document.getElementById("i_" + k);
      if (!el) return;
      var x = v[k], text = x == null ? "—" : [].concat(x)[0], cls = x == null ? "na" : [].concat(x)[1] || "";
      if (el.textContent !== text) { el.textContent = text; el.title = text; }
      if (el.className !== cls) el.className = cls;
    });
  }

