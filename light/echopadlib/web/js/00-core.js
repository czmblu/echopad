
  // Velocita' delle transizioni (Impostazioni -> Theme -> Animations, 23/11/2026): 1x, 2x o 3x.
  // Le transizioni e le animazioni CSS che finiscono, e quelle fatte con element.animate, vengono accelerate
  // col loro playbackRate (che accorcia anche i ritardi); le animazioni continue (anelli che girano, respiro
  // del nucleo) restano come sono. Le attese in JS legate alle animazioni passano da aT(ms).
  var ANIM = { k: 1 };
  try { ANIM.k = +localStorage.getItem("echopad.animSpeed") || 1; } catch (e) {}
  function aT(ms) { return ms / ANIM.k; }
  function animFast(a) {
    try {
      if (ANIM.k !== 1 && a.playbackRate !== ANIM.k && a.effect && a.effect.getTiming().iterations !== Infinity)
        a.playbackRate = ANIM.k;
    } catch (e) {}
    return a;
  }
  (function () {
    var orig = Element.prototype.animate;
    Element.prototype.animate = function () { return animFast(orig.apply(this, arguments)); };
    function hook(e) {
      if (ANIM.k === 1 || !e.target.getAnimations) return;
      e.target.getAnimations().forEach(animFast);
    }
    document.addEventListener("transitionrun", hook, true);
    document.addEventListener("animationstart", hook, true);
  })();
  function setAnimSpeed(k) {
    k = k === 2 || k === 3 ? k : 1;
    if (k === ANIM.k) return;
    ANIM.k = k;
    try { localStorage.setItem("echopad.animSpeed", k); } catch (e) {}
    document.documentElement.style.setProperty("--ak", k);
  }
  var TOKEN = new URLSearchParams(location.search).get("k") || "";
  var toastTimer = null;

  function toast(msg, good) {
    var t = document.getElementById("toast");
    t.textContent = msg;
    t.classList.toggle("good", !!good);      // conferme col colore di Echo, errori in rosso
    t.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.classList.remove("show"); }, 2200);
  }

  // un tempo massimo: se il PC cambia indirizzo (cavo -> Wi-Fi) le richieste verso quello vecchio non
  // ricevono mai una risposta ne' un errore, e senza limite resterebbero appese per sempre
  function api(path, method) {
    var ctl = typeof AbortController === "function" ? new AbortController() : null;
    var t = ctl ? setTimeout(function () { ctl.abort(); }, 10000) : 0;
    return fetch(path, { method: method || "GET", headers: { "X-Token": TOKEN }, signal: ctl ? ctl.signal : undefined })
      .then(function (r) { clearTimeout(t); return r.json(); }, function (e) { clearTimeout(t); throw e; });
  }
  // dentro l'app: se il PC non risponde da 20 s, l'app lo cerca sulla rete di casa (forse ha un indirizzo
  // nuovo) e ci si sposta solo se lo trova; altrimenti la pagina resta qui (le sveglie suonano anche a PC spento)
  setInterval(function () {
    if (Date.now() - lastStatusOk < 20000) return;
    try { if (window.EchoPadApp && EchoPadApp.lost) EchoPadApp.lost(); } catch (e) {}
  }, 5000);

