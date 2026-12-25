  // ---- Scheda Recordings (22/11/2026): griglia con anteprima; un tocco apre il pannello con le azioni ----
  var recsData = null, rcFilter = "all", rcCur = null;
  function fmtSize(b) { return b >= 1073741824 ? (b / 1073741824).toFixed(1) + " GB" : Math.max(1, Math.round(b / 1048576)) + " MB"; }
  function loadRecs() {
    if (mods.recs === false) return;
    api("/api/recs").then(function (d) { recsData = d; renderRecs(); }).catch(function () {});
  }
  setInterval(function () { if (ui.mode === "recs") loadRecs(); }, 15000);
  function recWhen(t) {
    var d = new Date(t * 1000);
    return d.getDate() + " " + R_MONTHS[d.getMonth()].charAt(0) + R_MONTHS[d.getMonth()].slice(1).toLowerCase() + " · " +
           pad2(d.getHours()) + ":" + pad2(d.getMinutes());
  }
  function renderRecs() {
    var d = recsData || {}, items = (d.items || []).filter(function (x) {
      return rcFilter === "all" || (rcFilter === "clips" ? x.clip : !x.clip); });
    var tot = (d.items || []).reduce(function (a, x) { return a + x.size; }, 0);
    setText("rcsum", (d.items || []).length + " files · " + fmtSize(tot) + (d.free != null ? " · " + fmtSize(d.free) + " free" : ""));
    chips("rcfilt", [["all", "All"], ["clips", "Clips"], ["recs", "Recordings"]], rcFilter, function (v) { rcFilter = v; renderRecs(); });
    var g = document.getElementById("rcgrid"), sig = JSON.stringify([rcFilter, items.map(function (x) { return x.name + x.mtime; })]);
    if (g.dataset.sig === sig) return;
    g.dataset.sig = sig;
    g.innerHTML = items.length ? "" : '<div class="shint">' + (d.error || "No recordings yet") + '</div>';
    items.forEach(function (x) {
      var t = document.createElement("div");
      t.className = "rct";
      t.innerHTML = '<div class="th"></div><b></b><small></small>';
      var th = t.querySelector(".th");
      th.style.backgroundImage = 'url("/rec-thumb?f=' + encodeURIComponent(x.name) + '&k=' + encodeURIComponent(TOKEN) + '")';
      if (x.dur) th.insertAdjacentHTML("beforeend", "<em>" + fmtLeft(x.dur) + "</em>");
      if (x.clip) th.insertAdjacentHTML("beforeend", "<i>CLIP</i>");
      t.querySelector("b").textContent = recWhen(x.mtime);
      t.querySelector("small").textContent = fmtSize(x.size);
      t.addEventListener("click", function () { openRec(x); });
      g.appendChild(t);
    });
  }
  var RC_ACTS = [
    ["play", "Play", '<path d="M8 5v14l11-7z"/>'],
    ["show", "In folder", '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'],
    ["kdenlive", "Kdenlive", '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M8 6v12M3 12h5M16 9l-4 3 4 3"/>'],
    ["audacity", "Audacity", '<path d="M3 12h2M7 8v8M11 5v14M15 9v6M19 11v2M21 12h0"/>'],
    ["trash", "Trash", '<path d="M4 7h16M9 7V4.8h6V7M6.5 7l1 12.5h9l1-12.5"/>']
  ];
  function openRec(x) {
    rcCur = x;
    setText("rcname", x.clip ? "CLIP" : "RECORDING");
    document.getElementById("rcbig").style.backgroundImage = 'url("/rec-thumb?f=' + encodeURIComponent(x.name) + '&k=' + encodeURIComponent(TOKEN) + '")';
    setText("rcinfo", recWhen(x.mtime) + " · " + (x.dur ? fmtLeft(x.dur) + " · " : "") + fmtSize(x.size) + " · " + x.name);
    var box = document.getElementById("rcacts"), ed = (recsData || {}).editors || {};
    box.innerHTML = "";
    RC_ACTS.forEach(function (a) {
      var b = document.createElement("button");
      b.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" ' +
                    'stroke-linejoin="round">' + a[2] + '</svg>' + a[1];
      if (a[0] in ed && !ed[a[0]]) { b.disabled = true; b.title = "Not installed"; }
      b.addEventListener("click", function () {
        function go() {
          b.classList.add("busy");
          api("/api/recs/" + a[0] + "?f=" + encodeURIComponent(x.name), "POST").then(function (j) {
            b.classList.remove("busy");
            toast(j.ok ? j.text : j.error, j.ok);
            if (j.ok && a[0] === "trash") { document.getElementById("rcsheet").classList.remove("open"); loadRecs(); }
          }).catch(function () { b.classList.remove("busy"); toast("PC unreachable"); });
        }
        if (a[0] !== "trash") { go(); return; }
        if (b.classList.contains("armed")) { clearTimeout(b._arm); b.classList.remove("armed"); go(); return; }
        b.classList.add("armed"); toast("Tap again to move it to the trash");
        b._arm = setTimeout(function () { b.classList.remove("armed"); }, 3000);
      });
      box.appendChild(b);
    });
    document.getElementById("rcsheet").classList.add("open");
  }
  document.getElementById("rcsheet").addEventListener("click", function (e) {
    if (e.target === this || e.target.closest(".tmclose")) this.classList.remove("open");
  });
  document.getElementById("rcfolder").addEventListener("click", function () {
    var b = this;
    api("/api/recs/folder_open", "POST").then(function (j) { toast(j.ok ? j.text : j.error, j.ok); }).catch(function () {});
  });

