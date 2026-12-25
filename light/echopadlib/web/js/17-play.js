  // ---- Scheda di gioco (22/11/2026): quando parte un gioco si apre da sola (se "Opens by itself" e' On) e,
  // se l'aveva aperta lei, torna all'hub quando il gioco si chiude. Si esce sempre con la linguetta a sinistra.
  var playData = null, playAuto = false, playPrev;
  function loadPlay() {
    if (mods.play === false) return;
    api("/api/play").then(function (d) { playData = d; renderPlay(); }).catch(function () {});
  }
  setInterval(function () { if (ui.mode === "play") loadPlay(); }, 1000);
  function playWatch(s) {                         // chiamata a ogni /api/status
    var p = s.playing, id = p ? p.appid : null;
    if (playPrev === undefined) { playPrev = id; return; }
    if (id && id !== playPrev && cfg.playAuto !== false && mods.play !== false &&
        ["settings"].indexOf(ui.mode) < 0 && !document.querySelector(".tmsheet.open")) {
      setMode("play");
      playAuto = true;
      toast("▶ " + p.name, true);
    }
    if (!id && playPrev && ui.mode === "play" && playAuto) setMode("hub");
    playPrev = id;
    if (mods.play !== false) cardSub("play", p ? "▶ " + p.name : "");
  }
  function gauge(label, v, unit, max, warn, bad) {
    var cls = v == null ? "" : v >= bad ? " bad" : v >= warn ? " warn" : "";
    return '<div class="plgv' + cls + '"><small>' + label + '</small><b>' + (v == null ? "--" : v) + '<u>' + unit + '</u></b>' +
           '<i><em style="width:' + (v == null ? 0 : Math.min(100, v / max * 100)) + '%"></em></i></div>';
  }
  function renderPlay() {
    var d = playData || {}, p = d.playing, el = document.getElementById("play");
    el.classList.toggle("idle", !p);
    document.getElementById("plauto").textContent = cfg.playAuto !== false ? "On" : "Off";
    document.getElementById("plauto").classList.toggle("on", cfg.playAuto !== false);
    if (!p) return;
    var bg = document.getElementById("plbg"), url = d.hero ? 'url("/game-cover?kind=hero&id=' + p.appid + '&k=' + encodeURIComponent(TOKEN) + '")' : "";
    if (bg.dataset.u !== url) { bg.dataset.u = url; bg.style.backgroundImage = url; }
    setText("plname", p.name);
    setText("pltime", fmtLeft(d.now - p.since));
    setText("pltoday", "Today " + fmtPlay(d.today));
    document.getElementById("plg").innerHTML = gauge("CPU", d.cpu, "°C", 90, 80, 87) + gauge("GPU", d.gpu, "°C", 90, 78, 84) +
      gauge("CPU USE", d.cpu_use, "%", 100, 85, 95) + gauge("GPU USE", d.gpu_use, "%", 100, 97, 101);
    var o = d.obs || {}, rb = document.getElementById("plrec");
    rb.classList.toggle("on", !!o.rec);
    rb.querySelector("b").textContent = o.rec ? "■ " + fmtLeft(d.now - (o.since || d.now)) : "● REC";
    rb.querySelector("small").textContent = !o.connected ? "OBS closed" : o.rec ? "hold to stop" : "tap to start";
    ["plclip", "plclipl"].forEach(function (id) {
      document.getElementById(id).querySelector("small").textContent = !o.connected ? "OBS closed" : o.replay ? "save clip" : "starts replay";
    });
  }
  (function () {
    var rb = document.getElementById("plrec");
    holdable(rb, 800, function () {
      if ((playData || {}).obs && playData.obs.rec) obsCmd("rec_stop", rb, null, loadPlay);
      else obsCmd("rec_start", rb, null, loadPlay);
    }, function () {
      if ((playData || {}).obs && playData.obs.rec) toast("Hold to stop recording");
      else obsCmd("rec_start", rb, null, loadPlay);
    });
    document.getElementById("plclip").addEventListener("click", function () { obsCmd("clip", this); });
    document.getElementById("plclipl").addEventListener("click", function () { obsCmd("clip_long", this); });
    document.getElementById("plauto").addEventListener("click", function () { saveUi({ playAuto: cfg.playAuto === false }); renderPlay(); });
    document.getElementById("plgames").addEventListener("click", function () { setMode(mods.games === false ? "hub" : "games"); });
  })();

