// ==UserScript==
// @name         EchoPad · YouTube Music
// @namespace    echopad.local
// @version      __VERSION__
// @description  Collega YouTube Music a EchoPad: stato vero (posizione, play/pausa) e comandi dall'Echo.
// @match        https://music.youtube.com/*
// @grant        GM_xmlhttpRequest
// @connect      127.0.0.1
// @inject-into  content
// @run-at       document-idle
// @noframes
// @downloadURL  __BASE__/ytm/__TOKEN__/echopad-ytm.user.js
// @updateURL    __BASE__/ytm/__TOKEN__/echopad-ytm.user.js
// ==/UserScript==

(function () {
  "use strict";
  var BASE = "__BASE__", TOKEN = "__TOKEN__", VERSION = "__VERSION__";
  var TID = Math.random().toString(36).slice(2);          // questa scheda

  function req(method, path, body, timeout) {
    return new Promise(function (resolve) {
      GM_xmlhttpRequest({
        method: method, url: BASE + path, timeout: timeout || 5000,
        headers: { "X-Token": TOKEN, "Content-Type": "application/json" },
        data: body ? JSON.stringify(body) : undefined,
        onload: function (r) { try { resolve(JSON.parse(r.responseText)); } catch (e) { resolve(null); } },
        onerror: function () { resolve(null); },
        ontimeout: function () { resolve(null); }
      });
    });
  }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function q(sel, root) { try { return (root || document).querySelector(sel); } catch (e) { return null; } }
  function txt(el) { return el ? (el.textContent || "").trim() : ""; }
  function bar() { return q("ytmusic-player-bar"); }
  function video() {
    var vs = document.querySelectorAll("video");
    for (var i = 0; i < vs.length; i++) if (vs[i].currentSrc || vs[i].src) return vs[i];
    return vs[0] || null;
  }

  // ---- volume di YouTube Music (il cursore della pagina) ----
  // Si prova prima il cursore vero (#volume-slider): cosi' la pagina mostra e ricorda il valore.
  // Se non risponde, il player di YouTube (#movie_player), e come ultima cosa il <video>.
  function page(el) { return el ? (el.wrappedJSObject || el) : null; }
  function slider() { return q("#volume-slider", bar()) || q("#volume-slider"); }
  function ytPlayer() { var p = page(q("#movie_player")); return p && typeof p.getVolume === "function" ? p : null; }
  function getVol() {
    var sl = page(slider()), p = ytPlayer(), v = video();
    var vol = null, muted = v ? v.muted : false;
    try { if (sl && sl.value != null) vol = Number(sl.value); } catch (e) {}
    try { if (vol == null && p) vol = p.getVolume(); if (p) muted = p.isMuted(); } catch (e) {}
    if (vol == null && v) vol = Math.round(v.volume * 100);
    return { vol: vol == null ? null : Math.round(vol), muted: !!muted };
  }
  // Il cursore va da 0 a 100 e YouTube Music lo converte con una sua curva (cursore 55 = player 24):
  // quindi si muove SOLO il cursore e la conversione la fa la pagina. Il player diretto solo se manca.
  function setVol(n) {
    n = Math.max(0, Math.min(100, Math.round(n)));
    var sl = slider(), p = ytPlayer();
    if (sl) {
      try {
        page(sl).value = n;
        sl.dispatchEvent(new Event("immediate-value-change", { bubbles: true }));
        sl.dispatchEvent(new Event("change", { bubbles: true }));
        if (n > 0 && p && p.isMuted()) p.unMute();
      } catch (e) {}
      return;
    }
    try { if (p) { p.setVolume(n); if (n > 0 && p.isMuted()) p.unMute(); return; } } catch (e) {}
    var v = video(); if (v) { v.volume = n / 100; v.muted = false; }
  }
  function toggleMute() {
    var p = ytPlayer();
    try { if (p) { if (p.isMuted()) p.unMute(); else p.mute(); return; } } catch (e) {}
    var v = video(); if (v) v.muted = !v.muted;
  }

  // ---- posizione nel brano ----
  // Il <video> NON si azzera al cambio di canzone (YouTube Music le accoda sullo stesso flusso).
  // Posizione: dal player di YouTube (precisa, dall'inizio del brano). Durata: dalla barra della pagina
  // (getDuration del player, dopo un cambio, da' solo la parte gia' caricata). Il <video> come ultima cosa.
  function times() {
    var p = ytPlayer(), v = video(), pos = null, dur = null, src = [];
    try {
      if (p && typeof p.getCurrentTime === "function") {
        var t = Number(p.getCurrentTime());
        if (isFinite(t) && t >= 0) { pos = t; src.push("player"); }
      }
    } catch (e) {}
    try {
      var pb = page(q("#progress-bar", bar()));
      if (pb && Number(pb.max) > 0) {
        dur = Number(pb.max);
        if (pos == null) pos = Number(pb.value);
        src.push("bar");
      }
    } catch (e) {}
    if (pos == null && v) { pos = v.currentTime; src.push("video"); }
    if (dur == null) {
      try { var d = p && Number(p.getDuration()); if (d > 0) dur = d; } catch (e) {}
    }
    if (dur == null && v && isFinite(v.duration) && v.duration > 0) dur = v.duration;
    if (dur != null && pos != null) pos = Math.min(pos, dur);
    return { pos: pos, dur: dur, src: src.join("+") };
  }
  function seekTo(pos) {
    var p = ytPlayer(), v = video();
    try { if (p && typeof p.seekTo === "function") { p.seekTo(pos, true); return; } } catch (e) {}
    if (v) {                       // ultima risorsa: il <video>, corretto dello scarto col brano
      var tm = times();
      v.currentTime = Math.max(0, v.currentTime + (pos - (tm.src.indexOf("player") < 0 ? v.currentTime : tm.pos)));
    }
  }

  // ---- stato vero della pagina ----
  function state() {
    var v = video(), b = bar(), md = null;
    try { md = navigator.mediaSession && navigator.mediaSession.metadata; } catch (e) {}
    var title = (md && md.title) || txt(q(".title", b));
    var artist = (md && md.artist) || "";
    if (!artist && b) artist = txt(q(".byline", b)).split("•")[0].trim();
    var art = "";
    try { var aw = md && md.artwork; if (aw && aw.length) art = aw[aw.length - 1].src; } catch (e) {}
    if (!art && b) { var img = q("img.image", b) || q("img", b); if (img) art = img.src || ""; }
    var lr = b && q("ytmusic-like-button-renderer", b);
    var vid = "", tm = times();
    var list = "";
    try { var u = new URL(location.href); vid = u.searchParams.get("v") || ""; list = u.searchParams.get("list") || ""; } catch (e) {}
    return {
      tid: TID, ver: VERSION, title: title, artist: artist, album: (md && md.album) || "", art: art,
      pos: tm.pos, dur: tm.dur, tsrc: tm.src,
      playing: !!(v && !v.paused && !v.ended),
      has_track: !!(title && v),
      like: lr ? (lr.getAttribute("like-status") || "") : "",
      repeat: b ? (b.getAttribute("repeat-mode") || "") : "",
      shuffle: b ? b.hasAttribute("shuffle-on") : null,      // la barra ha shuffle-on quando il casuale e' acceso
      guard: guard.youThere + "/" + guard.skips + " " + guard.lastEvent,
      vol: getVol().vol, muted: getVol().muted,
      vid: vid, list: list
    };
  }

  var busy = false;
  async function push() {
    if (busy) return;
    busy = true;
    try {
      var r = await req("POST", "/api/ytm/state", state(), 4000);
      // il server dice cosa gli manca (es. dopo un suo riavvio): coda e playlist si rimandano subito
      var need = (r && r.need) || [];
      if (need.indexOf("queue") >= 0) { lastQueue = ""; pushQueue(true); }
      if (need.indexOf("lists") >= 0) { lastLists = ""; pushPlaylists(); }
    } finally { busy = false; }
  }
  setInterval(push, 1000);
  // gli eventi del video non risalgono, ma in fase di cattura arrivano anche al documento
  ["play", "pause", "seeked", "loadedmetadata", "ended", "volumechange"].forEach(function (ev) {
    document.addEventListener(ev, function () { setTimeout(push, 50); }, true);
  });

  // ---- coda "A seguire" (mandata solo quando cambia) ----
  function queueItems() {
    var all = document.querySelectorAll("ytmusic-player-queue-item"), out = [];
    for (var i = 0; i < all.length && out.length < 80; i++) {
      var it = all[i];
      if (it.closest("#counterpart-renderer")) continue;        // la versione "video" doppia dello stesso brano
      out.push(it);
    }
    return out;
  }
  function readQueue() {
    return queueItems().map(function (it, i) {
      var img = q("img", it);
      return {
        i: i, title: txt(q(".song-title", it)), artist: txt(q(".byline", it)), dur: txt(q(".duration", it)),
        thumb: img ? (img.src || "") : "",
        sel: it.hasAttribute("selected") || /playing|paused/.test(it.getAttribute("play-button-state") || "")
      };
    }).filter(function (x) { return x.title; });
  }
  var lastQueue = "";
  function pushQueue(force) {
    var qd = readQueue(), key = JSON.stringify(qd);
    if (!force && key === lastQueue) return;
    lastQueue = key;
    req("POST", "/api/ytm/queue", { tid: TID, items: qd });
  }
  setInterval(pushQueue, 3000);
  function playQueue(i) {
    var it = queueItems()[i];
    if (!it) return;
    var btn = q("ytmusic-play-button-renderer", it);
    (q("#play-button", btn) || btn || q(".song-title", it) || it).click();
  }

  // ---- playlist della libreria (barra laterale della pagina), mandate quando cambiano ----
  // le voci della barra laterale non sono link veri: l'id della playlist sta nei dati interni della voce
  // (navigationEndpoint.browseEndpoint.browseId = "VL" + id); come riserva, un eventuale href con list=
  function entryList(e) {
    try {
      var d = page(e).data, ep = d && d.navigationEndpoint, be = ep && ep.browseEndpoint;
      var bid = be && be.browseId;
      if (bid && /^VL[\w-]+$/.test(bid)) return bid.slice(2);
      var we = ep && ep.watchPlaylistEndpoint;
      if (we && we.playlistId) return we.playlistId;
    } catch (err) {}
    var a = q("a[href*='list=']", e), m = a && /[?&]list=([\w-]+)/.exec(a.getAttribute("href") || "");
    return m ? m[1] : "";
  }
  function entryName(e) {
    try {
      var d = page(e).data, ft = d && d.formattedTitle;
      if (ft && ft.runs && ft.runs[0]) return ft.runs.map(function (r) { return r.text; }).join("");
    } catch (err) {}
    return (txt(q(".title", e)) || txt(e)).split("\n")[0].trim();
  }
  function readPlaylists() {
    var out = [], seen = {};
    Array.prototype.forEach.call(document.querySelectorAll("ytmusic-guide-entry-renderer"), function (e) {
      var lid = entryList(e), name = entryName(e);
      if (!lid || !name || seen[lid]) return;
      seen[lid] = 1;
      out.push({ name: name, list: lid });
    });
    return out;
  }
  var lastLists = "";
  function pushPlaylists() {
    var pl = readPlaylists(), key = JSON.stringify(pl);
    if (key === lastLists) return;
    lastLists = key;
    req("POST", "/api/ytm/playlists", { tid: TID, items: pl });
  }
  setInterval(pushPlaylists, 10000);
  setTimeout(pushPlaylists, 3000);

  // ---- testo di YouTube Music (solo se LRCLIB non ce l'ha): apre un attimo la scheda "Testo" ----
  async function ytLyrics(vid) {
    var tabs = Array.prototype.slice.call(document.querySelectorAll("tp-yt-paper-tab"));
    var lt = tabs.filter(function (t) { return /^(testo|lyrics)$/i.test(txt(t)); })[0];
    var prev = tabs.filter(function (t) { return t.getAttribute("aria-selected") === "true"; })[0];
    var out = { vid: vid, text: "", source: "" };
    if (lt && lt.getAttribute("aria-disabled") !== "true") {
      lt.click();
      for (var k = 0; k < 20; k++) {
        await sleep(250);
        var d = q("ytmusic-tab-renderer ytmusic-description-shelf-renderer .description") ||
                q("ytmusic-description-shelf-renderer .description");
        if (d && txt(d)) {
          out.text = d.innerText || txt(d);
          out.source = txt(q("ytmusic-description-shelf-renderer .footer"));
          break;
        }
      }
      if (prev && prev !== lt) prev.click();
    }
    req("POST", "/api/ytm/lyrics", out);
  }

  // ---- "Video in pausa. Vuoi continuare?" e canzoni bloccate ----
  // Se la pagina non viene toccata per un po' (la si comanda dall'Echo), YouTube Music a fine brano si ferma
  // e chiede se ci sei ancora: lo script risponde da solo. Se invece il tempo resta fermo sull'ultimo
  // secondo mentre "suona", dopo 4 s preme Avanti.
  var guard = { youThere: 0, skips: 0, lastPos: null, stuckSince: 0, lastEvent: "" };
  function youThereBox() {
    var d = q("ytmusic-you-there-renderer");
    if (!d) return null;
    var dlg = d.closest("tp-yt-paper-dialog");
    var visible = d.offsetParent !== null || (dlg && dlg.getAttribute("aria-hidden") !== "true" && dlg.style.display !== "none");
    return visible ? d : null;
  }
  function checkGuard() {
    var box = youThereBox(), v = video();
    if (box) {
      var btn = q("#main-action-button button", box) || q("yt-button-renderer button", box) || q("button", box);
      if (btn) btn.click();
      guard.youThere++;
      guard.lastEvent = "you-there " + new Date().toLocaleTimeString();
      setTimeout(function () { var vv = video(); if (vv && vv.paused) vv.play(); push(); }, 800);
      return;
    }
    var tm = times();
    var playing = v && !v.paused && !v.ended;
    if (playing && tm.dur && tm.pos != null && tm.pos >= tm.dur - 1.5 && tm.pos === guard.lastPos) {
      if (!guard.stuckSince) guard.stuckSince = Date.now();
      if (Date.now() - guard.stuckSince > 4000) {
        guard.stuckSince = 0;
        guard.skips++;
        guard.lastEvent = "stuck-skip " + new Date().toLocaleTimeString();
        click(".next-button");
        setTimeout(push, 800);
      }
    } else {
      guard.stuckSince = 0;
    }
    guard.lastPos = tm.pos;
  }
  setInterval(checkGuard, 1000);

  // ---- comandi dall'Echo: si premono i pulsanti veri della pagina ----
  // i pulsanti della barra sono <yt-icon-button> con dentro il <button> vero: si preme quello
  function click(sel) {
    var host = q(sel, bar()) || q(sel);
    if (!host) return false;
    (q("button", host) || host).click();
    return true;
  }
  function likeBtn(i) {
    var lr = q("ytmusic-like-button-renderer", bar());
    var bs = lr ? lr.querySelectorAll("button") : [];
    if (bs[i]) { bs[i].click(); return true; }
    return false;
  }
  function run(c) {
    var v = video();
    switch (c.cmd) {
      // play e pausa direttamente sul <video>: YouTube Music se ne accorge da solo
      case "playpause": if (v) { if (v.paused) v.play(); else v.pause(); } break;
      case "play": if (v && v.paused) v.play(); break;
      case "pause": if (v && !v.paused) v.pause(); break;
      case "next": click(".next-button"); break;
      case "prev": click(".previous-button"); break;
      case "seek": if (isFinite(c.pos)) seekTo(Math.max(0, c.pos)); break;
      case "like": likeBtn(0); break;
      case "dislike": likeBtn(1); break;
      case "shuffle": click(".shuffle"); break;
      case "repeat": click(".repeat"); break;
      // apre la playlist nella stessa scheda: music.youtube.com ha il permesso di avvio automatico,
      // quindi parte da sola (niente tastiera simulata ne' finestre rubate)
      case "openlist": if (/^[\w-]{2,64}$/.test(c.list || "")) location.href = "https://music.youtube.com/watch?list=" + c.list; break;
      case "playqueue": playQueue(c.index); setTimeout(function () { pushQueue(true); }, 800); break;
      case "lyrics": ytLyrics(c.vid || ""); break;
      case "volume": var cur = getVol().vol; setVol(c.value != null ? c.value : (cur == null ? 50 : cur) + (c.delta || 0)); break;
      case "mute": toggleMute(); break;
      case "debug": sendDebug(); break;
    }
    setTimeout(push, 300);
  }
  async function cmdLoop() {
    for (;;) {
      var r = await req("GET", "/api/ytm/cmd?tid=" + TID + "&wait=20", null, 25000);
      if (r && r.cmds) r.cmds.forEach(function (c) { try { run(c); } catch (e) {} });
      else await sleep(2000);
    }
  }
  cmdLoop();

  // ---- rapporto per EchoPad: com'e' fatta davvero la pagina (pulsanti, attributi) ----
  function attrs(el) {
    return el ? Array.prototype.map.call(el.attributes, function (a) { return a.name + "=" + String(a.value).slice(0, 80); }) : null;
  }
  function sendDebug() {
    var b = bar(), v = video(), info = { url: location.href, ver: VERSION, bar: attrs(b) };
    if (b) {
      info.buttons = Array.prototype.slice.call(b.querySelectorAll("button, tp-yt-paper-icon-button, yt-icon-button"), 0, 60)
        .map(function (e) {
          return { tag: e.tagName.toLowerCase(), id: e.id, cls: typeof e.className === "string" ? e.className.slice(0, 120) : "",
                   label: e.getAttribute("aria-label") || e.getAttribute("title") || "", pressed: e.getAttribute("aria-pressed") };
        });
      info.like = attrs(q("ytmusic-like-button-renderer", b));
    }
    var sl = slider();
    info.slider = sl ? { attrs: attrs(sl), value: (function () { try { return page(sl).value; } catch (e) { return "?"; } })() } : null;
    info.ytplayer = !!ytPlayer();
    var yt = q("ytmusic-you-there-renderer");
    info.youThere = { exists: !!yt, visible: !!youThereBox(), text: yt ? txt(yt).slice(0, 200) : "" };
    info.guard = { youThere: guard.youThere, skips: guard.skips, last: guard.lastEvent };
    info.times = times();
    try { var pb0 = page(q("#progress-bar", bar())); info.progressbar = pb0 ? { value: pb0.value, max: pb0.max } : null; } catch (e) { info.progressbar = String(e); }
    try { var yp = ytPlayer(); info.ytvol = yp ? { vol: yp.getVolume(), muted: yp.isMuted() } : null; } catch (e) { info.ytvol = String(e); }
    if (v) info.video = { paused: v.paused, t: v.currentTime, d: v.duration, vol: v.volume, muted: v.muted, count: document.querySelectorAll("video").length };
    try { var md = navigator.mediaSession.metadata; info.md = md ? { title: md.title, artist: md.artist, album: md.album, art: (md.artwork || []).length } : null; } catch (e) { info.md = String(e); }
    info.tabs = Array.prototype.slice.call(document.querySelectorAll("tp-yt-paper-tab"), 0, 10).map(function (t) {
      return txt(t) + " sel=" + t.getAttribute("aria-selected") + " dis=" + t.getAttribute("aria-disabled");
    });
    info.playlists = readPlaylists().slice(0, 30);
    var ge = document.querySelectorAll("ytmusic-guide-entry-renderer");
    info.guide = { count: ge.length, sample: Array.prototype.slice.call(ge, 0, 12).map(function (e) {
      var be = "";
      try { var d = page(e).data; be = JSON.stringify(d && d.navigationEndpoint).slice(0, 160); } catch (err) { be = "err " + err; }
      return entryName(e) + " | " + be;
    }) };
    var qi = queueItems();
    info.queue = { count: qi.length, first: qi[0] ? attrs(qi[0]) : null,
                   firstHtml: qi[0] ? qi[0].innerHTML.replace(/\s+/g, " ").slice(0, 1500) : null,
                   sample: readQueue().slice(0, 3) };
    req("POST", "/api/ytm/debug", info);
  }
  setTimeout(sendDebug, 5000);
})();
