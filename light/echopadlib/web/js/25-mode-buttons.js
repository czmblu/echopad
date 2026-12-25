  // ---- Bottoni delle modalita' (schermata Echo) ----
  // Un tocco accende o spegne. Echo esegue senza parlare; la sua frase compare in un avviso.
  // Il primo e' l'ascolto di "Hey Echo": dice "Listening" o, acceso in rosso, "Mic off".
  var modeBusy = {};
  function renderModeButtons(st, alive) {
    var box = document.getElementById("jmodes");
    box.classList.toggle("dim", !(alive && assistantOn()));
    box.querySelectorAll("button").forEach(function (b) {
      if (!modeBusy[b.dataset.m]) b.classList.toggle("on", !!st[b.dataset.m]);
    });
    setText("jmict", st.mic ? "Mic off" : "Listening");
  }
  function modeSend(btn) {
    var m = btn.dataset.m;
    if (m === "mic") { setText("jmict", btn.classList.toggle("on") ? "Mic off" : "Listening"); toggleMic(); return; }
    if (!assistantOn()) { toast("Echo is off: turn it on from the hub"); return; }
    if (modeBusy[m]) return;
    var on = !btn.classList.contains("on");
    modeBusy[m] = true;
    btn.classList.toggle("on", on);            // subito, senza aspettare il PC
    btn.classList.add("busy");
    function done() { modeBusy[m] = false; btn.classList.remove("busy"); pollAssistant(); }
    api("/api/assistant/mode/" + m + (on ? "_on" : "_off"), "POST").then(function (j) {
      if (!j.ok) { btn.classList.toggle("on", !on); done(); toast(j.error || "Error"); return; }
      var tries = 0;
      (function wait() {
        api("/api/assistant/mode/result?id=" + j.id).then(function (r) {
          if (r.done) { done(); toast(r.text, r.ok); return; }
          if (++tries < 40) setTimeout(wait, 300);
          else { btn.classList.toggle("on", !on); done(); toast("No answer from Echo"); }
        }).catch(function () { done(); toast("PC unreachable"); });
      })();
    }).catch(function () { btn.classList.toggle("on", !on); done(); toast("PC unreachable"); });
  }
  document.querySelectorAll("#jmodes button").forEach(function (b) {
    b.addEventListener("click", function () { modeSend(b); });
  });

