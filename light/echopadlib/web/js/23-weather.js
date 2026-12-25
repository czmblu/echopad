  // ---- Scheda Weather: Open-Meteo per la citta' scelta (il PC lo chiede al massimo ogni 10 minuti) ----
  var WMO = {
    0: ["Clear", "☀️", "🌙"], 1: ["Mostly clear", "🌤️", "🌙"], 2: ["Partly cloudy", "⛅", "☁️"], 3: ["Overcast", "☁️", "☁️"],
    45: ["Fog", "🌫️"], 48: ["Freezing fog", "🌫️"], 51: ["Light drizzle", "🌦️", "🌧️"], 53: ["Drizzle", "🌦️", "🌧️"],
    55: ["Heavy drizzle", "🌧️"], 56: ["Freezing drizzle", "🌧️"], 57: ["Freezing drizzle", "🌧️"],
    61: ["Light rain", "🌦️", "🌧️"], 63: ["Rain", "🌧️"], 65: ["Heavy rain", "🌧️"], 66: ["Freezing rain", "🌧️"],
    67: ["Freezing rain", "🌧️"], 71: ["Light snow", "🌨️"], 73: ["Snow", "🌨️"], 75: ["Heavy snow", "❄️"], 77: ["Snow grains", "🌨️"],
    80: ["Showers", "🌦️", "🌧️"], 81: ["Showers", "🌧️"], 82: ["Heavy showers", "⛈️"], 85: ["Snow showers", "🌨️"],
    86: ["Snow showers", "❄️"], 95: ["Thunderstorm", "⛈️"], 96: ["Thunderstorm, hail", "⛈️"], 99: ["Thunderstorm, hail", "⛈️"]
  };
  function wmo(code, day) {
    var w = WMO[code] || ["Mixed", "🌡️"];
    return { text: w[0], ico: day === 0 && w[2] ? w[2] : w[1] };
  }
  var weather = null;
  function windDir(deg) { return ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][Math.round(deg / 45) % 8]; }
  function loadWeather(force) {
    if (mods.weather === false) return;
    api("/api/weather" + (force ? "?force=1" : "")).then(function (w) {
      if (!w.ok) {
        if (w.offline) { weather = null; renderWxIcons(); cardSub("weather", "Offline"); }   // modalita' offline
        if (w.nocity) cardSub("weather", "Choose a city");
        document.getElementById("weather").classList.add("wxnone");      // solo il messaggio, al centro (19/12/2026)
        if (ui.mode === "weather") setText("wdesc", w.offline ? "Offline mode is on (Settings → Privacy)" : w.nocity ? "Choose your city in Settings → Weather" : w.error ? "No connection" : "—");
        return;
      }
      weather = w;
      renderWeather();
    }).catch(function () {});
  }
  function renderWeather() {
    var w = weather;
    if (!w || !w.current) return;
    var c = w.current, now = wmo(c.weather_code, c.is_day);
    cardSub("weather", Math.round(c.temperature_2m) + "° · " + now.text);
    renderWxIcons();
    if (ui.mode !== "weather") return;
    document.getElementById("weather").classList.remove("wxnone");
    setText("wcity", w.city.toUpperCase());
    setText("wico", now.ico);
    setText("wtemp", Math.round(c.temperature_2m) + "°");
    setText("wdesc", now.text);
    var d = w.daily || {};
    document.getElementById("whilo").innerHTML = d.temperature_2m_max ?
      "High <b>" + Math.round(d.temperature_2m_max[0]) + "°</b> &nbsp;·&nbsp; Low <b>" + Math.round(d.temperature_2m_min[0]) + "°</b>" : "";
    // quattro riquadri: etichetta piccola sopra, valore grande sotto. La freccia del vento indica dove va.
    var rain = d.precipitation_probability_max ? d.precipitation_probability_max[0] : null;
    var arrow = '<svg class="warr" viewBox="0 0 24 24" style="transform:rotate(' + Math.round((c.wind_direction_10m + 180) % 360) +
                'deg)" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">' +
                '<path d="M12 20V4M5.5 10.5L12 4l6.5 6.5"/></svg>';
    document.getElementById("wfacts").innerHTML =
      '<div class="wf"><small>FEELS LIKE</small><b>' + Math.round(c.apparent_temperature) + '°</b></div>' +
      '<div class="wf"><small>HUMIDITY</small><b>' + c.relative_humidity_2m + '%</b></div>' +
      '<div class="wf"><small>WIND</small><b>' + arrow + Math.round(c.wind_speed_10m) + '<u>km/h</u></b></div>' +
      '<div class="wf rain"><small>RAIN TODAY</small><b>' + (rain == null ? "—" : rain + "%") + '</b></div>';
    var SUN = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round">' +
              '<path d="M3 18h18M6.5 18a5.5 5.5 0 0 1 11 0M12 6.5V9M5.2 9.7l1.6 1.6M18.8 9.7l-1.6 1.6"/>';
    document.getElementById("wsun").innerHTML = d.sunrise ?
      '<span>' + SUN + '<path d="M9.6 4.4L12 2l2.4 2.4"/></svg>' + d.sunrise[0].slice(11) + '</span>' +
      '<span>' + SUN + '<path d="M9.6 2.8L12 5.2l2.4-2.4"/></svg>' + d.sunset[0].slice(11) + '</span>' : "";
    setText("wupd", "Updated " + (w.age < 90 ? "just now" : Math.round(w.age / 60) + " min ago") + " · Open-Meteo");
    // prossime ore (dall'ora in corso)
    var h = w.hourly || {}, box = document.getElementById("whours"), nowH = c.time ? c.time.slice(0, 13) : "";
    box.innerHTML = "";
    (h.time || []).forEach(function (t, i) {
      if (t.slice(0, 13) < nowH) return;
      var el = document.createElement("div"), x = wmo(h.weather_code[i], h.is_day[i]), p = h.precipitation_probability[i];
      el.className = "wh" + (t.slice(0, 13) === nowH ? " now" : "");
      el.innerHTML = "<small></small><i></i><b></b><em></em>";
      el.querySelector("small").textContent = t.slice(0, 13) === nowH ? "Now" : t.slice(11, 13);
      el.querySelector("i").textContent = x.ico;
      el.querySelector("b").textContent = Math.round(h.temperature_2m[i]) + "°";
      el.querySelector("em").textContent = p >= 20 ? "💧" + p + "%" : "";
      box.appendChild(el);
    });
    // 7 giorni, con la barra della minima e massima sulla scala di tutta la settimana
    var days = document.getElementById("wdays"), lo = Math.min.apply(null, d.temperature_2m_min || [0]),
        hi = Math.max.apply(null, d.temperature_2m_max || [1]), span = Math.max(1, hi - lo);
    days.innerHTML = "";
    (d.time || []).forEach(function (t, i) {
      var el = document.createElement("div"), x = wmo(d.weather_code[i], 1), p = d.precipitation_probability_max[i];
      var a = d.temperature_2m_min[i], b = d.temperature_2m_max[i];
      el.className = "wd" + (i === 0 ? " today" : "");
      el.innerHTML = '<span class="n"></span><i></i><em></em><span class="lo"></span><span class="rg"><i></i></span><span class="hi"></span>';
      el.querySelector(".n").textContent = i === 0 ? "Today" : new Date(t + "T12:00").toLocaleDateString("en-GB", { weekday: "short" });
      el.querySelector("i").textContent = x.ico;
      el.querySelector("em").textContent = p >= 20 ? "💧" + p + "%" : "";
      el.querySelector(".lo").textContent = Math.round(a) + "°";
      el.querySelector(".hi").textContent = Math.round(b) + "°";
      var bar = el.querySelector(".rg i");
      bar.style.left = ((a - lo) / span * 100).toFixed(1) + "%";
      bar.style.right = ((hi - b) / span * 100).toFixed(1) + "%";
      days.appendChild(el);
    });
  }
  document.getElementById("wupd").addEventListener("click", function () { loadWeather(true); });
  loadWeather();
  setInterval(loadWeather, 10 * 60 * 1000);

  function renderAssistant(j) {
    var now = j.now || Date.now() / 1000;
    document.getElementById("jdot").classList.toggle("on", !!j.alive && now - j.alive < 30);

    var priv = !!j.private, quiet = !!j.quiet, night = !!j.night, dnd = !!j.dnd;
    var mode = document.getElementById("jmode");
    var micOff = !!j.mic_off;
    mode.textContent = (priv ? "🔒 PRIVATE" : "PUBLIC") + (night ? " · 🌙 NIGHT" : "") +
      (dnd ? " · 🔕 DND" : "") + (quiet ? " · 🔇 QUIET" : "") + (micOff ? " · 🎙️ MIC OFF" : "");
    document.body.classList.toggle("micoff", micOff);
    renderModeButtons({ private: priv, night: night, quiet: quiet, dnd: dnd, mic: micOff },
                      !!j.alive && now - j.alive < 30);
    var shutdown = !!(j.shutdown && j.shutdown.end > now);
    setTheme(shutdown ? "shutdown" : dnd ? "dnd" : micOff ? "micoff" : quiet ? "quiet" : night ? "night" :
             priv ? "private" : "");

    jData = j;
    jOffset = now - Date.now() / 1000;
    renderClock();
    var alive = !!j.alive && now - j.alive < 30;
    document.body.classList.toggle("jnight", night);
    document.body.classList.toggle("offline", HAS_J && !alive);   // senza Echo il tema resta acceso
    if (assistantAlive() && assistantOn())
      cardSub("assistant", (micOff ? "🎙️ off · " : "") + (priv ? "private" : "public") +
              (night ? " · night" : "") + (dnd ? " · dnd" : "") + (quiet ? " · quiet" : ""));
    renderModules(mods);

    var box = document.getElementById("jlog");
    box.innerHTML = "";
    (j.history || []).slice(-6).reverse().forEach(function (h) {
      var d = document.createElement("div");
      d.className = "jmsg" + (h.dnd ? " m-dnd" : h.quiet ? " m-quiet" : h.night ? " m-night" :
                              h.private ? " m-private" : "");
      if (h.heard) {
        var y = document.createElement("div");
        y.className = "you";
        y.textContent = "You: " + h.heard;
        d.appendChild(y);
      }
      if (h.reply) {
        var v = document.createElement("div");
        v.className = "jv";
        v.innerHTML = "<b>" + (h.dnd ? "🔕 " : h.quiet ? "🔇 " : h.night ? "🌙 " : h.private ? "🔒 " : "") +
                      "Echo:</b> ";
        v.appendChild(document.createTextNode(h.reply));
        d.appendChild(v);
      }
      box.appendChild(d);
    });
    if (!box.children.length) box.innerHTML = '<div class="jmsg you">Say "Hey Echo"…</div>';
  }

  var jTheme = "", jWanted = "";
  function setTheme(t) {
    if (t !== jWanted && ui.mode === "settings") setTimeout(renderSettings, 0);
    jWanted = t;
    if (cfg && !cfg.modeColors && t !== "shutdown") t = "";     // impostazioni: colori delle modalita' spenti
    if (t === jTheme) return;
    if (jTheme) document.body.classList.remove("t-" + jTheme);
    if (t) document.body.classList.add("t-" + t);
    jTheme = t;
  }

  // Sull'Echo (WebView 146) i pezzi del centro che stanno su un loro livello della GPU (anello dei secondi,
  // scia di Halo, segmenti del reattore) non si ridisegnavano quando cambiava il colore del tema o della
  // modalita': il valore calcolato era giusto ma restava dipinto quello di prima (23/11/2026, anello cobalto
  // col tema Sky). Rimedio: a ogni cambio di colore riscrivo il colore gia' risolto direttamente sull'elemento.
  var CORE_PAINT = [["#jring circle", ["stroke", "fill"]], ["#jring stop", ["stopColor"]],
                    ["#rhcomet, #rwave, #rpulse", ["backgroundImage"]], ["#rhglow", ["boxShadow"]]];
  var corePaintKey = "", corePaintT = 0;
  function repaintCore() {
    CORE_PAINT.forEach(function (g) {
      document.querySelectorAll(g[0]).forEach(function (el) {
        g[1].forEach(function (pr) { el.style[pr] = ""; });
        var cs = getComputedStyle(el), v = g[1].map(function (pr) { return cs[pr]; });
        g[1].forEach(function (pr, i) { el.style[pr] = v[i]; });
      });
    });
  }
  new MutationObserver(function () {
    var key = document.body.className.split(/\s+/).filter(function (c) { return /^(th-|t-|offline$|core-prism$)/.test(c); }).sort().join(" ");
    if (key === corePaintKey) return;
    corePaintKey = key;
    clearTimeout(corePaintT);
    corePaintT = setTimeout(repaintCore, 30);   // non requestAnimationFrame: a pagina nascosta si ferma
  }).observe(document.body, { attributes: true, attributeFilter: ["class"] });

  function toggleMic() {
    var off = !document.body.classList.contains("micoff");
    document.body.classList.toggle("micoff", off);   // subito, senza aspettare il PC
    if (off && jTheme !== "shutdown" && jTheme !== "dnd") setTheme("micoff");
    fetch("/api/assistant/mic", { method: "POST", headers: { "X-Token": TOKEN } })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        toast(j.off ? "🎙️ Echo is not listening" : "🎙️ Echo is listening", true);
        pollAssistant();
      })
      .catch(function () { toast("PC unreachable"); pollAssistant(); });
  }

  function pollAssistant() {
    api("/api/assistant").then(renderAssistant).catch(function () {});
  }

