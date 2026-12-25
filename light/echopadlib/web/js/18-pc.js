  // ---- Scheda PC (21/11/2026) ----
  var pcData = null;
  function loadPc() {
    if (mods.pc === false) return;
    api("/api/pc").then(function (d) { pcData = d; renderPc(); }).catch(function () {});
    pollAssistant();
  }
  setInterval(function () { if (ui.mode === "pc") loadPc(); }, 5000);
  setInterval(function () { if (ui.mode === "pc") renderPcShutdown(); }, 1000);
  function pcCmd(path, btn) {
    if (btn) btn.classList.add("busy");
    api(path, "POST").then(function (j) {
      if (btn) btn.classList.remove("busy");
      toast(j.ok ? j.text : (j.error || "Error"), j.ok);
      loadPc();
    }).catch(function () { if (btn) btn.classList.remove("busy"); toast("PC unreachable"); });
  }
  function renderPcShutdown() {
    var sd = (jData || {}).shutdown, now = clockNow(), el = document.getElementById("pcsdinfo");
    var on = sd && sd.end > now;
    el.innerHTML = on ? 'Shutting down in <b>' + fmtLeft(sd.end - now) + '</b><button id="pcsdx">Cancel</button>' :
                        "No shutdown scheduled";
    if (on) document.getElementById("pcsdx").onclick = function () { pcCmd("/api/pc/shutdown_cancel", this); };
  }
  function renderPc() {
    var d = pcData || {};
    renderPcShutdown();
    var sk = document.getElementById("pcsinks"), sig = JSON.stringify(d.sinks);
    if (sk.dataset.sig !== sig) {
      sk.dataset.sig = sig;
      sk.innerHTML = "";
      (d.sinks || []).forEach(function (x) {
        var b = document.createElement("button");
        b.textContent = (x.bt ? "🎧 " : "🔊 ") + x.desc;
        if (x.default) b.className = "cur";
        b.addEventListener("click", function () { if (!x.default) pcCmd("/api/pc/sink?name=" + encodeURIComponent(x.name), b); });
        sk.appendChild(b);
      });
    }
    setText("pcup", d.uptime != null ? "PC on for " + fmtPlay(d.uptime) : "");
    // grafico: CPU e GPU (°C, scala 30-90) e uso della CPU (%, in grigio)
    var h = d.hist || [], svg = document.querySelector("#pcgraph svg");
    if (h.length > 1) {
      var t0 = h[0][0], t1 = h[h.length - 1][0], span = Math.max(60, t1 - t0);
      function line(i, lo, hi, col, w) {
        var pts = h.filter(function (p) { return p[i] != null; }).map(function (p) {
          var v = Math.max(lo, Math.min(hi, p[i]));
          return ((p[0] - t0) / span * 100).toFixed(2) + "," + (40 - (v - lo) / (hi - lo) * 36 - 2).toFixed(2);
        });
        return '<polyline fill="none" stroke="' + col + '" stroke-width="' + w + '" vector-effect="non-scaling-stroke" ' +
               'stroke-linejoin="round" points="' + pts.join(" ") + '"/>';
      }
      svg.innerHTML = line(3, 0, 100, "rgba(138,169,184,.45)", 1.2) + line(1, 30, 90, "#4f9dff", 2) + line(2, 30, 90, "#3ddc84", 2);
      var last = h[h.length - 1];
      document.getElementById("pcleg").innerHTML = '<span class="c">CPU ' + (last[1] != null ? last[1] + "°" : "--") +
        '</span><span class="g">GPU ' + (last[2] != null ? last[2] + "°" : "--") + '</span><span class="u">use ' +
        (last[3] != null ? last[3] + "%" : "--") + '</span>';
    } else {
      document.getElementById("pcleg").textContent = "Collecting data…";
    }
  }
  (function () {
    var sd = document.getElementById("pcsd");
    [15, 30, 60, 90, 120].forEach(function (m) {
      var b = document.createElement("button");
      b.textContent = m < 60 ? m + "m" : m / 60 + "h";
      b.addEventListener("click", function () { pcCmd("/api/pc/shutdown_in?sec=" + m * 60, b); });
      sd.appendChild(b);
    });
    var POW = [
      ["lock", "Lock", "tap", '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/>'],
      ["suspend", "Sleep", "hold", '<path d="M19.5 14.6A8 8 0 0 1 9.4 4.5a8 8 0 1 0 10.1 10.1z"/>'],
      ["reboot", "Restart", "hold", '<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4.5V11h-6.5"/>'],
      ["poweroff", "Shut down", "hold", '<path d="M12 3.5v8"/><path d="M7.1 6.6a7 7 0 1 0 9.8 0"/>']
    ];
    var box = document.getElementById("pcpow");
    POW.forEach(function (p) {
      var b = document.createElement("button");
      b.className = p[2] === "hold" ? "hold" + (p[0] !== "suspend" ? " danger" : "") : "";
      b.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" ' +
                    'stroke-linejoin="round">' + p[3] + '</svg>' + p[1] + (p[2] === "hold" ? "<small>hold</small>" : "");
      if (p[2] === "hold") holdable(b, 1000, function () { pcCmd("/api/pc/" + p[0], b); },
                                    function () { toast("Hold to " + p[1].toLowerCase()); });
      else b.addEventListener("click", function () { pcCmd("/api/pc/" + p[0], b); });
      box.appendChild(b);
    });
  })();

