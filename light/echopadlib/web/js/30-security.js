  // ---- Security (12/12/2026) ----
  // Telecamera, allarme e blocco di EchoPad. Fa tutto l'app Android del dispositivo (EchoPadApp, dalla 0.3.0), cosi' funziona
  // anche a PC spento: qui c'e' solo il comando per partire. Spegnere l'allarme e sbloccare si puo' solo con la password
  // (tastierino dell'app) o dal telefono, quindi la pagina non ha nessun modo per farlo.
  // La scheda c'e' solo dove l'app dice di poterlo fare (telecamera, EchoPad come schermata Home).
  var secOk, sec = null, secLook = false, secLast = -1;
  function secRead() {
    try { return window.EchoPadApp && EchoPadApp.security ? JSON.parse(EchoPadApp.security() || "null") : null; }
    catch (e) { return null; }
  }
  function secAvail() { if (secOk === undefined) secOk = !!secRead(); return secOk; }
  // spenta col ⏻ = c'e' una password ma il servizio non gira; mai usata = resta normale, pronta da provare
  function secOff() { return !!(sec && sec.off && sec.password); }
  // l'app copre lo schermo col tastierino: qui sotto non serve disegnare niente (scalda di meno), ma la pagina resta viva
  // per le sveglie
  function secLocked(on) {
    var h = document.documentElement;
    if (h.classList.contains("seclocked") === !!on) return;
    h.classList.toggle("seclocked", !!on);
    if (on) secStopLook();
    else window.dispatchEvent(new Event("resize"));
  }
  window.secLocked = secLocked;
  function secPoll() {
    var s = secRead(), ok = !!s;
    sec = s;
    if (ok !== secOk) { secOk = ok; arrangePages(true); }
    if (!ok) return;
    camLink(s);
    secLocked(s.locked);
    if (s.locked || ui.mode !== "security") secQrClose();
    var c = document.querySelector('.card[data-tab="security"]');
    if (c) c.classList.toggle("off", secOff());
    document.body.classList.toggle("sec-armed", !!s.armed && !secOff());   // anello rosso al centro (19/12/2026)
    cardSub("security", secOff() ? "off" : s.armed ? "● Alarm on" : s.recording ? "● Recording" : s.problem ? "⚠" : "");
    if (ui.mode === "security") secRender(s);
    if (ui.mode === "settings") renderLock();
  }
  // EchoPad Control -> Camera -> Connect: il PC chiede la chiave per guardare (solo guardare) la telecamera. Con l'allarme
  // acceso o lo schermo bloccato l'app non la da', quindi nemmeno la pagina.
  var camLinkAt = 0;
  function camLink(s) {
    if (!lastStatus || !lastStatus.cam_ask || Date.now() - camLinkAt < 5000) return;
    camLinkAt = Date.now();
    fetch("/api/camera/link", { method: "POST", headers: { "X-Token": TOKEN },
      body: JSON.stringify(s.view ? { view: s.view } : { error: s.view === undefined ? "old" : "locked" }) }).catch(function () {});
  }
  function secPower(t) {
    var on = secOff();
    if (!EchoPadApp.securityPower(on)) { toast("Turn the alarm off first"); return; }
    toast(t.label + (on ? " on" : " off"));
    setTimeout(secPoll, 400);
  }
  function secRender(s) {
    var $ = function (i) { return document.getElementById(i); };
    var set = function (i, v) { if ($(i).textContent !== v) $(i).textContent = v; };
    set("sestate", s.armed ? "Alarm on" : s.manual ? "Recording" : "Alarm off");
    set("sego1", s.armed ? "Lock EchoPad" : "Start the alarm");
    set("sego2", s.armed ? "the alarm stays on" : s.password ? "locks EchoPad and watches the room" : "first you choose a password");
    set("seinfo", s.problem || (s.clips ? s.clips + (s.clips === 1 ? " clip" : " clips") + " on this device" : ""));
    $("seinfo").classList.toggle("bad", !!s.problem);
    $("serec").classList.toggle("on", !!s.manual);
    set("serec", s.manual ? "■ Stop recording" : "● Record now");
    $("serec").disabled = !!s.off;
    set("sepw", s.password ? "Change password" : "Choose a password");
    $("seflip").hidden = !secLook || !EchoPadApp.securityFlip || s.mirror === undefined;
    document.querySelectorAll("#seflip button").forEach(function (b) { b.classList.toggle("on", s[b.dataset.k] === 1); });
    document.querySelectorAll("#seexit button").forEach(function (b) { b.classList.toggle("cur", +b.dataset.v === s.exit); });
    $("seexit").parentNode.hidden = !!s.off;
    var box = $("sephone"), key = JSON.stringify([s.off, s.urls, s.code]);
    if (box.dataset.key === key) return;
    box.dataset.key = key;
    if (s.off) { box.innerHTML = "<p>Then you can do everything from your phone too: look, record, start and stop the alarm, unlock EchoPad.</p>"; return; }
    // 100.64-127.x.x.x = Tailscale: va anche fuori casa
    box.innerHTML = (s.urls || []).map(function (u) {
      var out = /\/\/100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\./.test(u);
      return "<div><span>" + (out ? "anywhere" : "at home") + "</span><b>" + esc(u.replace("http://", "")) + "</b></div>";
    }).join("") + (s.code ? "<div><span>code</span><b>" + esc(s.code) + "</b><button id=\"seqrb\">QR code</button></div>" : "");
    secQrClose();
    var b = document.getElementById("seqrb");
    if (b) b.addEventListener("click", function () { secQr(s); });
  }
  // Blocco senza allarme (12/12/2026): tenendo premuto il centro o da Settings -> Lock. La password e' la stessa della
  // scheda; se non c'e' ancora, l'app la fa scegliere e poi blocca.
  function lockNow() {
    if (!secAvail()) { toast("The lock needs the EchoPad app, as the home screen of a device with a camera"); return; }
    if (!EchoPadApp.securityLock) { toast("Update the EchoPad app first (Settings → App)"); return; }
    secAsk(EchoPadApp.securityLock());
  }
  function renderLock() {
    document.getElementById("snavlock").classList.toggle("hidden", !secAvail());
    var has = !!(sec && sec.password);
    setText("slkst", has ? "Password chosen" : "No password yet");
    setText("slkpw", has ? "Change password" : "Choose a password");
  }
  document.getElementById("slkgo").addEventListener("click", lockNow);
  document.getElementById("slkpw").addEventListener("click", function () { secAsk(EchoPadApp.securityPassword()); });
  function secEnter() { secPoll(); if (sec) secRender(sec); }
  // QR per il telefono: indirizzo, codice e altri indirizzi. Davanti quello di Tailscale (va anche fuori casa), se c'e'.
  // Il codice sta dopo il #, cosi' il browser non lo manda nell'indirizzo.
  function secLink(s) {
    var u = (s.urls || []).map(function (x) { return x.replace("http://", ""); });
    u.sort(function (a, b) { return (/^100\./.test(b) ? 1 : 0) - (/^100\./.test(a) ? 1 : 0); });
    return "http://" + u[0] + "/#c=" + s.code + (u.length > 1 ? "&a=" + u.slice(1).join(",") : "");
  }
  function secQrClose() { document.getElementById("seqr").hidden = true; }
  function secQr(s) {
    fetch("/api/qr", { method: "POST", headers: { "X-Token": TOKEN }, body: secLink(s) })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        if (!j.svg) { toast("QR code not available: install python3-qrcode on the PC"); return; }
        document.getElementById("seqrc").innerHTML = j.svg;
        setText("seqrt", "Scan it with the phone's camera and open the page in the browser, then Share → Add to Home Screen. It includes the code: don't share it.");
        document.getElementById("seqr").hidden = false;
      }).catch(function () { toast("PC unreachable"); });
  }
  document.getElementById("seqr").addEventListener("click", secQrClose);
  function secAsk(r) { if (r !== "ok") toast(r); setTimeout(secPoll, 600); }
  // l'immagine serve a puntare la telecamera: si accende solo se la si chiede
  function secStopLook() {
    secLook = false;
    document.getElementById("seimg").hidden = true;
    document.getElementById("selook").textContent = "Show the camera";
    document.getElementById("seflip").hidden = true;
  }
  function secPeek() {
    if (!secLook) return;
    if (ui.mode !== "security" || document.hidden) { secStopLook(); return; }
    var r = "";
    try { r = EchoPadApp.securityPeek(String(secLast)); } catch (e) {}
    var i = r.indexOf(",");
    if (i > 0) {
      secLast = +r.slice(0, i);
      var im = document.getElementById("seimg");
      im.src = "data:image/jpeg;base64," + r.slice(i + 1);
      im.hidden = false;
      document.getElementById("selook").textContent = "";
    }
    setTimeout(secPeek, 250);
  }
  document.getElementById("seview").addEventListener("click", function () {
    if (!window.EchoPadApp || !EchoPadApp.securityPeek) return;
    if (secLook) { secStopLook(); return; }
    secLook = true; secLast = -1;
    document.getElementById("selook").textContent = "Turning on…";
    secPeek(); secPoll();
  });
  document.getElementById("sego").addEventListener("click", function () { secAsk(EchoPadApp.securityStart()); });
  document.getElementById("sepw").addEventListener("click", function () { secAsk(EchoPadApp.securityPassword()); });
  document.getElementById("serec").addEventListener("click", function () {
    if (!EchoPadApp.securityRecord(!(sec && sec.manual))) toast("It didn't work, try again");
    setTimeout(secPoll, 300);
  });
  document.querySelectorAll("#seflip button").forEach(function (b) {
    b.addEventListener("click", function () {
      if (!EchoPadApp.securityFlip(b.dataset.k, !(sec && sec[b.dataset.k] === 1))) toast("It didn't work, try again");
      secPoll();
    });
  });
  document.querySelectorAll("#seexit button").forEach(function (b) {
    b.addEventListener("click", function () { EchoPadApp.securityExit(+b.dataset.v); secPoll(); });
  });
  if (window.EchoPadApp && EchoPadApp.security) {
    secPoll();
    setInterval(function () { if (!document.hidden) secPoll(); }, 2000);
  }
