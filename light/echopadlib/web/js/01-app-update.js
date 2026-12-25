  // ---- aggiornamento dell'app Android (28/11/2026) ----
  // Il PC dice qual e' l'ultima versione (app_latest); sul dispositivo dell'Echo con ADB la installa da solo
  // in pochi secondi. Se dopo un minuto l'app e' ancora vecchia (telefoni, niente ADB), "Automatic" la fa
  // scaricare all'app e Android chiede la conferma; "Ask" lo propone una volta; "Off" lascia solo il pulsante.
  var appUpd = { latest: null, since: 0, asked: "", started: "" };
  function appVersion() { try { return window.EchoPadApp.version(); } catch (e) { return ""; } }
  function verNewer(a, b) {
    a = String(a || "").split("."); b = String(b || "").split(".");
    for (var i = 0; i < 3; i++) { var x = +a[i] || 0, y = +b[i] || 0; if (x !== y) return x > y; }
    return false;
  }
  function appOutdated() { return !!(window.EchoPadApp && appUpd.latest && verNewer(appUpd.latest, appVersion())); }
  function renderAppUpdate() {
    var v = document.getElementById("sappv"), go = document.getElementById("sappgo");
    if (!v || !window.EchoPadApp) return;
    var mine = appVersion();
    v.textContent = "Version " + (mine || "?") + (appOutdated() ? " · version " + appUpd.latest + " is ready" : " · up to date");
    go.classList.toggle("hidden", !appOutdated() || !window.EchoPadApp.update);
    var h = document.getElementById("sapphint"), mode = cfg.appUpdate || "auto";
    h.textContent = mode === "auto" ? "New versions come from your PC and install by themselves (on other phones Android asks you to confirm)."
                  : mode === "ask" ? "A message tells you when a new version is ready: then tap Update now."
                  : "Nothing happens by itself: use Update now when you want.";
  }
  function startAppUpdate(byHand) {
    if (!appOutdated()) return;
    if (!window.EchoPadApp.update) { if (byHand) toast("This app is too old to update itself: install the new one from the PC"); return; }
    appUpd.started = appUpd.latest;
    var r = window.EchoPadApp.update(location.origin + "/app/echopad.apk?k=" + encodeURIComponent(TOKEN));
    toast(r === "permission" ? "Allow EchoPad to install apps, then tap Update now again" : "Downloading the new app…", r !== "permission");
  }
  function checkAppUpdate(s) {
    if (!window.EchoPadApp) return;
    if (s.app_latest !== appUpd.latest) { appUpd.latest = s.app_latest || null; appUpd.since = Date.now(); renderAppUpdate(); }
    if (!appOutdated()) return;
    var mode = cfg.appUpdate || "auto";
    if (mode === "auto" && appUpd.started !== appUpd.latest && Date.now() - appUpd.since > 60000) startAppUpdate(false);
    else if (mode === "ask" && appUpd.asked !== appUpd.latest) {
      appUpd.asked = appUpd.latest;
      toast("EchoPad app " + appUpd.latest + " is ready: Settings → Connect → Update now", true);
    }
  }

