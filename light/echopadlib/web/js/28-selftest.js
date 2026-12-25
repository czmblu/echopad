  // ---- Autoprova (30/11/2026): con ?selftest=1 la pagina passa da sola da tutte le schermate e scrive in
  // console "ECHOPAD_SELFTEST ok" oppure "ECHOPAD_SELFTEST fail N: ...". La usa tools/check_page.py prima di
  // ogni aggiornamento: una pagina rotta non deve mai arrivare all'Echo.
  if (/[?&]selftest=1(&|$)/.test(location.search)) (function () {
    var errs = [];
    window.addEventListener("error", function (e) { errs.push(String(e.message)); });
    window.addEventListener("unhandledrejection", function (e) {
      errs.push("promise: " + String(e.reason && e.reason.message || e.reason));
    });
    var steps = [function () { ignite(); }, function () {}];
    TABS.forEach(function (t) { if (tabAvail(t)) steps.push(function () { setMode(t.id); }); });
    // la scheda Security c'e' solo nell'app: qui si disegna con uno stato finto
    steps.push(function () { secRender({ off: true, password: false }); });
    steps.push(function () { secRender({ armed: true, password: true, exit: 30, clips: 2, problem: "", urls: ["http://192.0.2.1:8780"], code: "" }); });
    steps.push(function () { setMode("settings"); });
    document.querySelectorAll("#snav > button").forEach(function (b) {
      steps.push(function () { sPane = b.dataset.s; renderSettings(); });
    });
    steps.push(function () { document.getElementById("sq").value = "beat"; searchSettings("beat"); });
    steps.push(function () { var f = document.querySelector("#sres .sresit"); if (!f) throw new Error("search found nothing"); f.click(); });
    steps.push(function () { searchSettings("zzzz"); clearSearch(); });
    steps.push(function () { openCredits(); });
    steps.push(function () { setMode("hub"); });
    steps.push(function () { powerDown(); });
    var i = 0;
    function next() {
      if (i < steps.length) {
        try { steps[i](); } catch (e) { errs.push("step " + i + ": " + e.message); }
        i++;
        setTimeout(next, i === 1 ? 2500 : 350);
        return;
      }
      setTimeout(function () {
        console.log("ECHOPAD_SELFTEST " + (errs.length ? "fail " + errs.length + ": " + errs.join(" | ") : "ok") +
                    " (" + steps.length + " steps)");
      }, 1500);
    }
    setTimeout(next, 1500);
  })();
