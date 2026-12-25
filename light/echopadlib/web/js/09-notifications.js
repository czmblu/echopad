  // ---- Notifiche (Thunderbird, Discord, WhatsApp, Steam) ----
  // Le nuove restano evidenziate finche' sei nella scheda o nel riquadro, anche se il PC le segna gia' lette.
  var notif = { items: [], apps: {}, key: "", filter: "all", fresh: {} };
  function notifStatus(n) {
    if (!n) return;
    var off = mods.notif === false;
    setText("bbadge", off || !n.unread ? "" : (n.unread > 99 ? "99+" : String(n.unread)));
    if (!off) cardSub("notif", n.unread ? n.unread + " new" : "");
    var key = n.last + ":" + n.count + ":" + n.unread;
    if (key !== notif.key) { notif.key = key; loadNotif(); }
  }
  function loadNotif() {
    api("/api/notifications").then(function (d) {
      notif.items = d.items || [];
      notif.apps = d.apps || {};
      notif.blocked = d.access === false;     // Windows: permesso negato nelle impostazioni della privacy
      renderNotif();
    }).catch(function () {});
  }
  function markSeen() {
    var unseen = notif.items.filter(function (i) { return !i.seen; });
    if (!unseen.length) { renderNotif(); return; }
    unseen.forEach(function (i) { notif.fresh[i.id] = true; i.seen = true; });
    setText("bbadge", "");
    cardSub("notif", "");
    renderNotif();
    api("/api/notifications/seen", "POST").catch(function () {});
  }
  function forgetFresh() { notif.fresh = {}; renderNotif(); }
  function ago(t) {
    var s = Math.max(0, Date.now() / 1000 + jOffset - t);
    if (s < 60) return "now";
    if (s < 3600) return Math.floor(s / 60) + " min";
    if (s < 86400) return Math.floor(s / 3600) + " h";
    var d = new Date(t * 1000);
    return s < 6 * 86400 ? DAYS[d.getDay()] : d.getDate() + " " + MONTHS[d.getMonth()];
  }
  // icona: quella della singola app (Sistema / Altro) se c'e', altrimenti quella della categoria
  function itemIcon(i, box) {
    var src = i.img || (notif.apps[i.app] || {}).img;
    box.textContent = "🔔";
    if (!src) return;
    var img = document.createElement("img");
    img.alt = "";
    img.onload = function () { box.textContent = ""; box.appendChild(img); };
    img.src = src + "&k=" + encodeURIComponent(TOKEN);
  }
  function itemApp(i) { return i.name || (notif.apps[i.app] || {}).label || ""; }
  function isNew(i) { return !i.seen || notif.fresh[i.id]; }
  function openNotif(i) {
    var label = itemApp(i) || "the app";
    api("/api/notifications/open?id=" + i.id, "POST").then(function (j) {
      toast(j.ok ? "Opening " + label + " on the PC" : (j.error || "Error"));
    }).catch(function () { toast("PC unreachable"); });
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function renderNotif() {
    var items = notif.items, off = mods.notif === false;
    // filtri per app, con il numero di notifiche di ognuna (solo le app che ne hanno)
    var chips = document.getElementById("nchips");
    var chipsScroll = chips.scrollLeft;
    chips.innerHTML = "";
    if (notif.filter !== "all" && !items.some(function (i) { return i.app === notif.filter; })) notif.filter = "all";
    [["all", "All"]].concat(Object.keys(notif.apps).map(function (k) { return [k, notif.apps[k].label]; }))
      .forEach(function (c) {
        var n = c[0] === "all" ? items.length : items.filter(function (i) { return i.app === c[0]; }).length;
        if (!n && c[0] !== "all") return;
        var b = el("button", "nchip" + (notif.filter === c[0] ? " on" : "") + (n ? "" : " zero"));
        if (c[0] !== "all" && notif.apps[c[0]].img) {
          var img = el("img"); img.alt = ""; img.src = notif.apps[c[0]].img + "&k=" + encodeURIComponent(TOKEN);
          b.appendChild(img);
        }
        b.appendChild(el("span", "", c[1]));
        if (n) b.appendChild(el("b", "", String(n)));
        b.addEventListener("click", function () { notif.filter = c[0]; renderNotif(); });
        chips.appendChild(b);
      });
    chips.scrollLeft = chipsScroll;
    // elenco della scheda
    var list = document.getElementById("nlist");
    list.innerHTML = "";
    var shown = items.filter(function (i) { return notif.filter === "all" || i.app === notif.filter; });
    shown.forEach(function (i) {
      var row = el("div", "nitem" + (isNew(i) ? " new" : ""));
      var ico = el("div", "nico"); itemIcon(i, ico); row.appendChild(ico);
      var txt = el("div", "ntxt");
      txt.appendChild(el("div", "nt", i.title || itemApp(i)));
      txt.appendChild(el("div", "nmeta", itemApp(i) + "  ·  " + ago(i.t)));
      if (i.body) txt.appendChild(el("div", "nb", i.body));
      row.appendChild(txt);
      var x = el("button", "nx", "✕");
      x.addEventListener("click", function (e) {
        e.stopPropagation();
        notif.items = notif.items.filter(function (o) { return o.id !== i.id; });
        renderNotif();
        api("/api/notifications/clear?id=" + i.id, "POST").catch(function () {});
      });
      row.appendChild(x);
      row.addEventListener("click", function () { openNotif(i); });
      list.appendChild(row);
    });
    if (!shown.length) {
      list.appendChild(el("div", "nempty", notif.blocked
        ? "Windows is blocking EchoPad: Settings → Privacy & security → Notifications → allow access"
        : "No notifications"));
    }
    // riquadro del campanello: le ultime 5
    var pl = document.getElementById("nplist");
    pl.innerHTML = "";
    if (off) pl.appendChild(el("div", "nempty", "Notifications are off"));
    else if (!items.length) pl.appendChild(el("div", "nempty", "No notifications"));
    items.slice(0, off ? 0 : 5).forEach(function (i) {
      var row = el("div", "npi" + (isNew(i) ? " new" : ""));
      var ico = el("div", "nico"); itemIcon(i, ico); row.appendChild(ico);
      var txt = el("div", "ntxt");
      txt.appendChild(el("div", "nt", i.title || itemApp(i)));
      if (i.body) txt.appendChild(el("div", "nb1", i.body));
      row.appendChild(txt);
      row.appendChild(el("div", "nago", ago(i.t)));
      row.addEventListener("click", function () { openNotif(i); });
      pl.appendChild(row);
    });
  }
