  // ---- Icone del meteo (21/11/2026): stesso stile a linee delle schede, cambiano col tempo di adesso.
  // Le usano la scheda Weather nell'hub e la barra in basso.
  var WX_CLOUD = '<path d="M8.3 20.4h9.2a3.9 3.9 0 0 0 .5-7.8 5.4 5.4 0 0 0-10.4 1.4 3.2 3.2 0 0 0 .7 6.4z"/>';
  var WX_CLOUD_UP = '<g transform="translate(0 -5)">' + WX_CLOUD + '</g>';
  var WX_ICONS = {
    sun: '<circle cx="12" cy="12" r="4.2"/><path d="M12 2.6v2.2M12 19.2v2.2M2.6 12h2.2M19.2 12h2.2M5.4 5.4l1.5 1.5' +
         'M17.1 17.1l1.5 1.5M5.4 18.6l1.5-1.5M17.1 6.9l1.5-1.5"/>',
    moon: '<path d="M19.5 14.6A8 8 0 0 1 9.4 4.5a8 8 0 1 0 10.1 10.1z"/>',
    partly: TAB_ICONS.weather,
    partlyn: '<path d="M11.6 8.2A3.8 3.8 0 0 1 6.4 3.4a4.8 4.8 0 1 0 5.2 4.8z"/>' + WX_CLOUD,
    cloud: '<g transform="translate(0 -2.5)">' + WX_CLOUD + '</g>',
    fog: WX_CLOUD_UP + '<path d="M4.6 18.6h14.8M7 21.6h10"/>',
    rain: WX_CLOUD_UP + '<path d="M9 18.3l-1.1 2.9M13 18.3l-1.1 2.9M17 18.3l-1.1 2.9"/>',
    snow: WX_CLOUD_UP + '<circle class="f" cx="8.6" cy="19.2" r="1.1"/><circle class="f" cx="12.4" cy="21.2" r="1.1"/>' +
          '<circle class="f" cx="16.2" cy="19.2" r="1.1"/>',
    storm: WX_CLOUD_UP + '<path d="M13.2 16.4l-2.8 3.6h3.2l-2.4 3.4"/>'
  };
  function wxKind(code, day) {
    if (code === 0) return day === 0 ? "moon" : "sun";
    if (code === 1 || code === 2) return day === 0 ? "partlyn" : "partly";
    if (code === 3) return "cloud";
    if (code === 45 || code === 48) return "fog";
    if (code >= 95) return "storm";
    if ((code >= 71 && code <= 77) || code === 85 || code === 86) return "snow";
    return "rain";
  }
  function wxIcon(code, day) { return tabIcon({ ico: "_wx" }).replace("</svg>", WX_ICONS[wxKind(code, day)] + "</svg>"); }
  function renderWxIcons() {
    var c = weather && weather.current;
    var card = document.querySelector('.card[data-tab="weather"] .cico'), bar = document.getElementById("bwx");
    if (!c || mods.weather === false) {
      if (card && card.dataset.wx) { card.innerHTML = tabIcon({ ico: "weather" }); card.dataset.wx = ""; }
      bar.innerHTML = "";
      return;
    }
    var k = wxKind(c.weather_code, c.is_day);
    if (card && card.dataset.wx !== k) { card.innerHTML = wxIcon(c.weather_code, c.is_day); card.dataset.wx = k; }
    bar.innerHTML = wxIcon(c.weather_code, c.is_day) + "<span>" + Math.round(c.temperature_2m) + "°</span>";
  }
  document.getElementById("bwx").addEventListener("click", function () {
    if (mods.weather !== false && ui.mode !== "rest") setMode("weather");
  });

