// The virtual EchoPad (16/12/2026): the real page, but every answer of the PC is made up here, inside the browser. Control shows
// it when the PC is off or the phone is away from home: it needs nothing but this file. Nothing pressed here leaves the page.
(function () {
  "use strict";
  var T0 = Date.now() / 1000, now = function () { return Date.now() / 1000; };
  var SONGS = [["Neon Harbour", "The Quiet Engines", "Night Shift", 214], ["Paper Satellites", "Mira Vale", "Low Orbit", 188],
               ["Static Bloom", "Northwind Radio", "Static Bloom", 241], ["Copper Sky", "Lumen & Ash", "Field Notes", 199]];
  var LISTS = [["v-1", "Evening", "24 songs"], ["v-2", "Focus", "41 songs"], ["v-3", "On the road", "63 songs"]];
  var LINES = ["♪", "This is a made-up song", "on a made-up panel", "Nothing here is real", "but the buttons work", "♪", "Tap a line to jump there",
               "Swipe right to go back", "The real one is waiting", "on your home Wi-Fi", "♪"];
  var m = { song: 0, playing: true, pos: 37, at: now(), vol: 55, muted: false, shuffle: false, repeat: "NONE", list: "v-1" };
  function pos() {
    var p = m.pos + (m.playing ? now() - m.at : 0);
    if (p >= SONGS[m.song][3]) { if (m.repeat !== "ONE") m.song = (m.song + 1) % SONGS.length; m.pos = p = 0; m.at = now(); }
    return p;
  }
  function go(song) { m.song = (song + SONGS.length) % SONGS.length; m.pos = 0; m.at = now(); m.playing = true; }
  function play(on) { m.pos = pos(); m.at = now(); m.playing = on; }
  function vol(v) { m.vol = Math.max(0, Math.min(100, Math.round(v))); }

  var ids = ["pad", "notif", "music", "timers", "weather", "info", "obs", "games", "pc", "routines", "play", "recs", "agenda"], mods = { assistant: "active", desk: false };
  ids.forEach(function (i) { mods[i] = true; });
  var ui = { theme: "cobalt", modeColors: false, themeReactive: false, order: ["pad", "music", "assistant", "notif", "timers", "weather", "info", "obs", "games", "pc", "routines", "play", "recs", "agenda", "desk", "security"],
    reactorBig: "time", reactorSmall: "none", coreStyle: "halo", nightOn: false, nightFrom: "23:00", nightTo: "07:00", nightIdle: 3, nightBri: 3, playAuto: true, animSpeed: 1, hidden: [],
    viz: "on", vizStyle: "bars", vizColor: "theme", vizSpin: false, vizBass: "bottom", beatSync: 130, layout: "minimal", appUpdate: "auto", pcUpdate: "auto" };
  var rev = 1, voice = { voice: "demo", speaker: null, speed: 1, effect: .5 };
  try { var mine = /*UI*/{}; for (var k in mine) if (k !== "nightOn") ui[k] = mine[k]; } catch (e) {}     // looks like the real one

  var notes = [["discord", "Alex", "are we still playing tonight?", 300], ["telegram", "Weekend trip", "Sam: I booked the train tickets", 1500],
               ["steam", "Steam", "A game on your wishlist is on sale", 4200], ["thunderbird", "Your order has shipped", "It should arrive on Thursday.", 9000]]
    .map(function (n, i) { return { id: 4 - i, app: n[0], title: n[1], body: n[2], t: T0 - n[3], seen: i > 1 }; });
  var CAT = [["discord", "Discord", "💬"], ["firefox", "Firefox", "🦊"], ["ytmusic", "YT Music", "🎵"], ["files", "Files", "📁"], ["obs", "OBS", "🎥"], ["steam", "Steam", "🎮"],
             ["spotify", "Spotify", "🎧"], ["telegram", "Telegram", "✈️"], ["mail", "Mail", "✉️"], ["terminal", "Terminal", "⌨️"]]
    .map(function (a) { return { id: a[0], label: a[1], icon: a[2], img: null }; });
  var chosen = ["discord", "firefox", "ytmusic", "files", "obs", "steam"];
  function appsOn() { return chosen.map(function (i) { return CAT.filter(function (a) { return a.id === i; })[0]; }).filter(Boolean); }

  var rec = { on: false, since: 0, paused: false, replay: true, scene: "Desktop" };
  var off = null, mic = false, modes = { private: false, night: false, quiet: false, dnd: false }, next = 10, done = {};
  var timers = [];
  function at(h, mi, day) { var d = new Date(); d.setHours(h, mi, 0, 0); if (day) d.setDate(d.getDate() + day); else if (d < new Date()) d.setDate(d.getDate() + 1); return d / 1000; }
  var alarms = [{ id: 2, title: "alarm", at: at(7, 30), priority: false, repeat: [0, 1, 2, 3, 4] }];
  var reminders = [{ id: 3, title: "Water the plants", at: at(18, 0, 1) }], events = [{ id: 4, title: "Dinner with Alex", at: at(20, 30, 2), all_day: false }];
  var routines = [
    { id: "gaming", name: "Gaming", icon: "game", steps: [{ type: "app", app: "obs" }, { type: "obs", cmd: "replay_start" }, { type: "music", action: "pause" }, { type: "mode", intent: "dnd_on" }] },
    { id: "night", name: "Goodnight", icon: "moon", steps: [{ type: "music", action: "pause" }, { type: "mode", intent: "night_on" }, { type: "alarm", time: "07:30", priority: false }, { type: "shutdown", min: 30 }] },
    { id: "record", name: "Record", icon: "rec", steps: [{ type: "app", app: "obs" }, { type: "obs", cmd: "rec_start" }] }];

  function wave(a, b, s) { return Math.round(a + b * Math.sin(now() / s)); }
  function temps() { return { cpu: wave(48, 6, 40), gpu: wave(41, 4, 55), use: wave(16, 8, 25), alerts: [] }; }
  function day(i) { var d = new Date(); d.setDate(d.getDate() + i); return d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" + ("0" + d.getDate()).slice(-2); }
  function media() {
    var p = pos(), s = SONGS[m.song];
    return { seekable: true, status: m.playing ? "playing" : "paused", artist: s[1], title: s[0], album: s[2], art: "", position: Math.round(p * 10) / 10, length: s[3], source: null,
      platform: "demo", label: "Demo player", caps: ["seek", "shuffle", "repeat", "lyrics", "queue", "playlists"], key: "demo|" + s[0], shuffle: m.shuffle, repeat: m.repeat, qrev: "v" + m.song };
  }
  function settings() { return { ui: ui, rev: rev, voice: voice, voices: [] }; }
  function status() {
    var last = notes.reduce(function (a, n) { return Math.max(a, n.id); }, 0);
    return { media: media(), volume: m.vol, muted: m.muted, call: false, temps: temps(), obs: rec.on, obsx: { since: rec.since, replay: rec.replay, paused: rec.paused }, rtauto: null, playing: null,
      modules: mods, assistant_installed: true, discord_keys: [], echo_adb: false, offline: false, demo: true, notif: { unread: notes.filter(function (n) { return !n.seen; }).length, last: last, count: notes.length },
      pc_update: { installed: false, version: "0.1.0", latest: null, available: false, state: "", error: "", checked: 0 }, desk: { ver: 0, show: 0 }, cam_ask: false, ver: "virtual", build: "", version: "0.1.0",
      wayland: false, settings: settings(), speaker: false, away: false, app_latest: null };
  }
  function obs() { return { connected: true, rec: rec.on, since: rec.since, paused: rec.paused, replay: rec.replay, scene: rec.scene, scenes: ["Desktop", "Game", "Camera"], clip: null, now: now() }; }
  function weather() {
    var h = new Date().getHours(), H = { time: [], temperature_2m: [], weather_code: [], precipitation_probability: [], is_day: [] }, code = [1, 2, 3, 61, 2, 0, 1], mx = [17, 16, 14, 12, 15, 18, 18];
    for (var i = 0; i < 24; i++) {
      var x = (h + i) % 24;
      H.time.push(day(h + i >= 24 ? 1 : 0) + "T" + ("0" + x).slice(-2) + ":00"); H.temperature_2m.push(Math.round(12 + 5 * Math.sin((x - 9) / 24 * 2 * Math.PI)));
      H.weather_code.push(i < 8 ? 1 : i < 16 ? 3 : 2); H.precipitation_probability.push(i > 12 && i < 17 ? 35 : 5); H.is_day.push(x > 6 && x < 18 ? 1 : 0);
    }
    var days = [0, 1, 2, 3, 4, 5, 6];
    return { ok: true, city: "Demo city", age: 60, error: null, current: { time: H.time[0], temperature_2m: H.temperature_2m[0], apparent_temperature: H.temperature_2m[0] - 1, weather_code: 1, wind_speed_10m: 9,
      wind_direction_10m: 210, relative_humidity_2m: 58, is_day: H.is_day[0], precipitation: 0 }, hourly: H,
      daily: { time: days.map(day), weather_code: code, temperature_2m_max: mx, temperature_2m_min: mx.map(function (v) { return v - 8; }), precipitation_probability_max: [5, 10, 20, 75, 25, 0, 5],
        sunrise: days.map(function (d) { return day(d) + "T07:05"; }), sunset: days.map(function (d) { return day(d) + "T17:10"; }) } };
  }
  function games() {
    var week = [3600, 0, 5400, 7200, 1800, 0, 2700];
    return { games: [["Star Courier", 41.5, 1], ["Tiny Harbour", 12.2, 2], ["Gravity Lane", 88, 3], ["Moss & Stone", 5.4, 9], ["Last Signal", 23.1, 20]]
      .map(function (g, i) { return { appid: String(9000001 + i), name: g[0], hours: g[1], last: T0 - g[2] * 86400, cover: false, today: i ? 0 : 2700, week: i > 2 ? 0 : 6900 }; }),
      playing: null, days: week.map(function (s, i) { return { day: day(i - 6), sec: s }; }), today: 2700, week: week.reduce(function (a, b) { return a + b; }, 0) };
  }
  function pc() {
    var hist = [];
    for (var i = 119; i >= 0; i--) hist.push([Math.round(now() - i * 30), Math.round(50 + 7 * Math.sin(i / 9)), Math.round(42 + 5 * Math.sin(i / 13)), Math.round(18 + 12 * Math.abs(Math.sin(i / 7)))]);
    return { sinks: [{ name: "v-speakers", desc: "Speakers", "default": sink === "v-speakers", bt: false }, { name: "v-headphones", desc: "Headphones", "default": sink === "v-headphones", bt: true }],
      hist: hist, uptime: 5400 + now() - T0, now: now(), volume: m.vol, muted: m.muted };
  }
  var sink = "v-speakers", recs = [["Replay 2 (30s).mp4", 98e6, 3600, true, 30], ["Recording 1.mp4", 1.9e9, 90000, false, 1260], ["Replay 1.mp4", 310e6, 180000, true, 184]]
    .map(function (r) { return { name: r[0], size: r[1], mtime: T0 - r[2], clip: r[3], dur: r[4] }; });

  function get(p, q) {
    switch (p) {
      case "status": return status();
      case "config": return { apps: appsOn() };
      case "apps/catalog": return { apps: CAT, on: chosen };
      case "settings": return settings();
      case "notifications": return { items: notes };
      case "music/lyrics": return { status: "synced", key: "demo|" + SONGS[m.song][0], source: "made up", lines: LINES.map(function (l, i) { return [i * 18, l]; }) };
      case "music/queue": return { rev: "v" + m.song, items: SONGS.map(function (s, i) { return { i: i, title: s[0], artist: s[1], sel: i === m.song, dur: Math.floor(s[3] / 60) + ":" + ("0" + s[3] % 60).slice(-2), thumb: "" }; }) };
      case "music/playlists": return { current: m.list, items: LISTS.map(function (l) { return { list: l[0], name: l[1], src: l[2] }; }) };
      case "weather": return weather();
      case "weather/search": return { ok: true, results: [] };
      case "games": return games();
      case "recs": return { dir: "Videos", items: recs, free: 412e9, editors: { kdenlive: false, audacity: false } };
      case "obs": return obs();
      case "play": return { playing: null, today: 2700, cpu: temps().cpu, gpu: temps().gpu, cpu_use: temps().use, gpu_use: 12, hero: false, obs: obs(), now: now() };
      case "pc": return pc();
      case "routines": return { routines: routines, run: {}, apps: CAT };
      case "procs": return { total: 9, procs: [["Firefox", 3.1, 1240, 14], ["Discord", 1.4, 610, 7], ["Desktop", .9, 240, 1], ["Music player", .7, 180, 2], ["EchoPad", .3, 80, 1]].map(function (x) { return { name: x[0], cpu: x[1], mem: x[2], n: x[3] }; }) };
      case "info": return { pc: { host: "demo-pc", os: "Demo OS", kernel: "1.0", uptime: 5400 + now() - T0, load: .8, cpus: 8, ram: 6.1e9, ram_total: 17.2e9, swap: 0, disk: 310e9, disk_total: 1e12, ip: "192.0.2.10" }, slow: {},
        audio: { bluetooth: sink === "v-headphones", output: sink === "v-headphones" ? "Headphones" : "Speakers", volume: m.vol, muted: m.muted, mic: "Microphone", mic_muted: false }, obs: { rec: rec.on, since: rec.since, replay: rec.replay },
        echo: { ip: null, seen: null }, ytm: null, ytm_version: "", assistant: { service: mods.assistant, live: "idle", voice: null }, echopad: { uptime: now() - T0, build: "", ver: "virtual" }, now: now() };
      case "assistant": return { "private": modes["private"], night: modes.night, quiet: modes.quiet, dnd: modes.dnd, timers: timers.filter(function (t) { return t.end > now(); }), upcoming: null, alarms: alarms, reminders: reminders,
        events: events, shutdown: off, alive: now(), mic_off: mic, now: now(), temps: temps() };
      case "clock/result": case "assistant/mode/result": return done[q.get("id")] || { done: false };
      case "echodesk": return { available: false, why: "The Desktop tab needs the real PC.", running: false, windows: [], apps: [], ver: 0, show: 0 };
      case "clients": return { clients: [] };
      case "pair": return { url: "", svg: null, where: q.get("where"), page: q.get("page"), vpn: true };
    }
    return { ok: true, demo: true };
  }
  function result(text, ok) { var id = ++next; done[id] = { done: true, ok: ok !== false, text: text }; return { ok: true, id: id }; }
  function drop(list, id) { for (var i = 0; i < list.length; i++) if (String(list[i].id) === String(id)) { list.splice(i, 1); return; } }
  function clock(what, a) {
    var id = ++next, t = a.at || now() + 3600;
    if (what === "timer_add") timers.push({ id: id, start: now(), end: now() + (a.sec || 60) });
    else if (what === "timer_cancel") drop(timers, a.id || (timers[0] || {}).id);
    else if (what === "timer_cancel_all") timers = [];
    else if (what === "alarm_add") alarms.push({ id: id, title: "alarm", at: t, priority: !!a.priority, repeat: a.repeat || [] });
    else if (what === "reminder_add") reminders.push({ id: id, title: a.title || "Reminder", at: t });
    else if (what === "event_add") events.push({ id: id, title: a.title || "Appointment", at: t, all_day: !!a.all_day });
    else if (what === "alarm_cancel") drop(alarms, a.id);
    else if (what === "reminder_cancel") drop(reminders, a.id);
    else if (what === "event_cancel") drop(events, a.id);
    return result("Done (virtual)");
  }
  function post(p, q, b) {
    var n = p.split("/"), last = n[n.length - 1], x;
    if (n[0] === "module") {
      x = q.get("on");
      var was = mods[n[1]] === true || mods[n[1]] === "active", on = x === null ? !was : x === "1" || x === "true";
      mods[n[1]] = n[1] === "assistant" ? (on ? "active" : "inactive") : on;
      return { ok: true, modules: mods, on: on };
    }
    if (p === "settings") { for (x in b.ui || {}) ui[x] = b.ui[x]; for (x in b.voice || {}) voice[x] = b.voice[x]; rev++; return dict({ ok: true }, settings()); }
    if (p === "apps") { chosen = (b.apps || b || []).slice(0, 6); return { ok: true, apps: chosen }; }
    if (n[0] === "notifications") {
      if (last === "seen") notes.forEach(function (i) { i.seen = true; });
      if (last === "clear") { x = q.get("id"); notes = x ? notes.filter(function (i) { return String(i.id) !== x; }) : []; }
      return { ok: true };
    }
    if (n[0] === "action") {
      if (last === "play_pause") play(!m.playing); else if (last === "music_play" || last === "music_pause") play(last === "music_play");
      else if (last === "next") go(m.song + 1); else if (last === "prev") go(m.song - 1);
      else if (last === "vol_up" || last === "vol_down") vol(m.vol + (last === "vol_up" ? 5 : -5));
      else if (last === "mute") m.muted = !m.muted;
      else { x = CAT.filter(function (a) { return a.id === last; })[0]; return { ok: !x, error: x ? "Virtual: " + x.label + " would open on your PC" : null, status: status() }; }
      return { ok: true, error: null, status: status() };
    }
    if (p === "seek") { m.pos = +q.get("pos") || 0; m.at = now(); return { ok: true }; }
    if (p === "music/cmd") {
      x = q.get("cmd");
      if (x === "shuffle") m.shuffle = !m.shuffle; else if (x === "repeat") m.repeat = { NONE: "ALL", ALL: "ONE" }[m.repeat] || "NONE";
      else if (x === "volume") vol(+q.get("value")); else if (x === "mute") m.muted = !m.muted;
      else if (x === "playqueue") go(+q.get("index") || 0); else if (x === "openlist") { m.list = q.get("list"); go(m.song + 1); }
      return { ok: true };
    }
    if (n[0] === "obs") {
      if (last === "rec_start") { rec.on = true; rec.since = now(); rec.paused = false; } else if (last === "rec_stop") { rec.on = false; rec.since = 0; rec.paused = false; }
      else if (last === "rec_pause") rec.paused = !rec.paused; else if (last === "replay_start") rec.replay = true; else if (last === "replay_stop") rec.replay = false;
      else if (last === "scene") rec.scene = q.get("name");
      return { ok: true, text: "Virtual: nothing is recorded" };
    }
    if (n[0] === "pc") {
      if (last === "sink") sink = q.get("name"); else if (last === "volume") vol(+q.get("name"));
      else if (last === "shutdown_in") off = { start: now(), end: now() + (+q.get("sec") || 900) }; else if (last === "shutdown_cancel") off = null;
      return { ok: true, text: "Virtual: nothing happens on your PC" };
    }
    if (n[0] === "clock") return clock(last, b || {});
    if (p === "assistant/mic") { mic = !mic; return { ok: true, off: mic }; }
    if (n[0] === "assistant" && n[1] === "mode") {
      if (last === "normal_mode") modes = { private: false, night: false, quiet: false, dnd: false };
      x = last.match(/^(private|night|quiet|dnd)_(on|off)$/);
      if (x) modes[x[1]] = x[2] === "on";
      return result("Done (virtual)");
    }
    if (n[0] === "recs" && last === "trash") recs = recs.filter(function (r) { return r.name !== q.get("f"); });
    if (p === "routines/save") { if (b.length !== undefined) routines = b; return { ok: true, text: "Routines saved (virtual)" }; }
    return { ok: true, demo: true, text: "Virtual: nothing happens on your PC" };
  }
  function dict(a, b) { for (var k in b) a[k] = b[k]; return a; }

  window.VIRTUAL = true;
  window.fetch = function (url, o) {
    o = o || {};
    var u = new URL(typeof url === "string" ? url : url.url, location.href), p = u.pathname.replace(/^\/api\//, ""), body = {};
    if (u.pathname.indexOf("/api/") !== 0) return Promise.resolve(new Response("", { status: 404 }));
    if (p === "live" || p === "nav" || p === "speech") return new Promise(function () {});            // long waits: nothing will ever come
    try { if (typeof o.body === "string") body = JSON.parse(o.body); } catch (e) {}
    var r = (o.method || "GET").toUpperCase() === "POST" ? post(p, u.searchParams, body) : get(p, u.searchParams);
    return new Promise(function (ok) { setTimeout(function () { ok(new Response(JSON.stringify(r), { headers: { "Content-Type": "application/json" } })); }, 30); });
  };
  // the music ring: a made-up beat at 100 BPM
  window.EventSource = function () {
    var me = this, A = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_", beat = -1;
    me.close = function () { clearInterval(t); };
    var t = setInterval(function () {
      if (!me.onmessage || !m.playing || document.hidden) return;
      var s = now() / .6, ph = s % 1, hit = Math.floor(s) !== beat, d = "";
      beat = Math.floor(s);
      for (var i = 0; i < 48; i++) d += A.charAt(Math.max(0, Math.min(63, Math.round((i < 10 ? 52 * Math.exp(-3 * ph) : 18 + 14 * Math.sin(i * .7 + s * 2.3)) * (1 - i / 80) + 8 * Math.random()))));
      me.onmessage({ data: d + (hit ? 6 : 0) + "100" });
    }, 33);
  };
})();
