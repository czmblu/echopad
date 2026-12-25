  // ---- Echo di notte (21/11/2026): nelle ore della notte, dopo qualche minuto senza tocchi, un orologio scuro.
  // Il primo tocco lo toglie e basta (non arriva alla pagina sotto). La luminosita' la abbassa il PC (watch_night).
  var lastTouch = Date.now();
  function nightNow() {
    var c = cfg || {};
    if (!c.nightOn || !c.nightFrom || !c.nightTo) return false;
    var d = new Date(), cur = d.getHours() * 60 + d.getMinutes();
    var a = +c.nightFrom.slice(0, 2) * 60 + +c.nightFrom.slice(3), b = +c.nightTo.slice(0, 2) * 60 + +c.nightTo.slice(3);
    return a < b ? (cur >= a && cur < b) : (cur >= a || cur < b);
  }
  var nc = document.getElementById("nightclock");
  document.addEventListener("pointerdown", function (e) {
    lastTouch = Date.now();
    if (nc.classList.contains("show")) { nc.classList.remove("show"); e.stopPropagation(); e.preventDefault(); }
  }, true);
  nc.addEventListener("click", function (e) { e.stopPropagation(); });
  setInterval(function () {
    var show = IS_ECHO && nightNow() && Date.now() - lastTouch > (cfg.nightIdle || 3) * 60000 &&
               !document.getElementById("alarmov").classList.contains("show");
    if (show && !nc.classList.contains("show")) { nc.classList.add("show"); if (ui.mode !== "rest") setMode("rest"); }
    if (!show && nc.classList.contains("show") && !nightNow()) nc.classList.remove("show");
    if (nc.classList.contains("show")) {
      var d = new Date();
      nc.querySelector("b").textContent = pad2(d.getHours()) + ":" + pad2(d.getMinutes());
      nc.querySelector("small").textContent = R_DAYS[d.getDay()].toUpperCase() + " " + d.getDate() + " " + R_MONTHS[d.getMonth()].toUpperCase();
    }
  }, 5000);
  function renderNight() {
    document.querySelectorAll("#snon button").forEach(function (b) { b.classList.toggle("on", (b.dataset.v === "1") === !!cfg.nightOn); });
    document.querySelectorAll("#s-night .stime").forEach(function (box) {
      var k = box.dataset.k, v = cfg[k];
      box.querySelector("b").textContent = k === "nightIdle" ? v + " min" : k === "nightBri" ? v + "%" : v;
    });
  }
  document.querySelectorAll("#snon button").forEach(function (b) {
    b.addEventListener("click", function () { saveUi({ nightOn: b.dataset.v === "1" }); });
  });
  document.querySelectorAll("#s-night .stime button").forEach(function (b) {
    b.addEventListener("click", function () {
      var k = b.parentNode.dataset.k, d = +b.dataset.d, v = cfg[k], p = {};
      if (k === "nightFrom" || k === "nightTo") {
        var x = (+v.slice(0, 2) * 60 + +v.slice(3) + d + 1440) % 1440;
        p[k] = pad2(Math.floor(x / 60)) + ":" + pad2(x % 60);
      } else if (k === "nightIdle") p[k] = Math.max(1, Math.min(60, v + d));
      else p[k] = Math.max(0, Math.min(100, v + d * (v >= 20 ? 5 : 1)));
      saveUi(p);
    });
  });

