  // ---- Scheda Giochi (21/11/2026): giochi Steam con copertina, ore totali, tempo di gioco di oggi e settimana ----
  var gamesData = null;
  function fmtPlay(sec) {
    sec = Math.round(sec || 0);
    if (sec < 60) return sec ? "<1 min" : "0 min";
    var h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60);
    return h ? h + " h " + (m ? m + " min" : "") : m + " min";
  }
  function loadGames() {
    if (mods.games === false) return;
    api("/api/games").then(function (g) { gamesData = g; renderGames(); }).catch(function () {});
  }
  setInterval(function () { if (ui.mode === "games") loadGames(); }, 30000);
  function renderGames() {
    var g = gamesData || {}, p = g.playing;
    if (mods.games !== false) cardSub("games", p ? "▶ " + p.name : g.today ? "Today " + fmtPlay(g.today) : "");
    if (ui.mode !== "games") return;
    var now = document.getElementById("gnow");
    now.innerHTML = p ? '<span class="live">▶ ' + esc(p.name) + '</span><small>' + fmtPlay(Date.now() / 1000 - p.since) + '</small>' :
      "Today " + fmtPlay(g.today) + "<small>· this week " + fmtPlay(g.week) + "</small>";
    var days = g.days || [], mx = Math.max.apply(null, days.map(function (d) { return d.sec; }).concat([1800]));
    document.getElementById("gweek").innerHTML = days.map(function (d, i) {
      var wd = ["S", "M", "T", "W", "T", "F", "S"][new Date(d.day + "T12:00").getDay()];
      return '<div class="' + (i === days.length - 1 ? "today" : "") + '"><i style="height:' + Math.round(d.sec / mx * 100) +
             '%"></i><small>' + wd + '</small></div>';
    }).join("");
    var box = document.getElementById("glist"), sig = JSON.stringify((g.games || []).map(function (x) {
      return [x.appid, x.today, p && p.appid === x.appid]; }));
    if (box.dataset.sig === sig) return;
    box.dataset.sig = sig;
    box.innerHTML = (g.games || []).length || !gamesData ? "" : '<div class="shint">No games found. EchoPad lists the games installed ' +
      'with Steam and the Minecraft instances of GDLauncher and Prism Launcher.</div>';      // prima: pagina vuota (19/12/2026)
    (g.games || []).forEach(function (x) {
      var c = document.createElement("div"), live = p && p.appid === x.appid;
      c.className = "gcard" + (live ? " live" : "");
      c.innerHTML = '<div class="gcov"></div><b></b><small></small>';
      var cov = c.querySelector(".gcov");
      if (x.cover) cov.style.backgroundImage = 'url("/game-cover?id=' + x.appid + '&k=' + encodeURIComponent(TOKEN) + '")';
      else cov.innerHTML = "<span></span>";
      if (!x.cover) cov.querySelector("span").textContent = x.name;
      if (x.kind === "mc") {
        cov.classList.add("mc");
        cov.querySelector("span").insertAdjacentHTML("beforeend", "<small>" + esc(x.sub || "Minecraft") + "</small>");
      }
      if (live) cov.insertAdjacentHTML("beforeend", "<em>PLAYING</em>");
      else if (x.today) cov.insertAdjacentHTML("beforeend", "<em>" + fmtPlay(x.today) + "</em>");
      c.querySelector(":scope > b").textContent = x.kind === "mc" ? "Minecraft · " + x.name : x.name;
      c.querySelector(":scope > small").textContent = (x.hours >= 100 ? Math.round(x.hours) : x.hours) + " h total";
      c.addEventListener("click", function () {
        if (live) { toast(x.name + " is already running"); return; }
        api("/api/games/launch?id=" + x.appid, "POST").then(function (j) { toast(j.ok ? j.text : j.error, j.ok); })
          .catch(function () { toast("PC unreachable"); });
      });
      box.appendChild(c);
    });
  }

  setTimeout(function () { loadGames(); loadRoutines(); }, 3000);
  setInterval(function () { if (ui.mode === "hub") loadGames(); }, 60000);

