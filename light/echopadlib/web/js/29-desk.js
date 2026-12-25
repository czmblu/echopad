  // ---- Desktop dell'Echo (06/12/2026, solo Linux): un secondo desktop del PC, separato, usato col touch ----
  // L'immagine arriva come MJPEG da /api/echodesk/stream; i tocchi vanno a /api/echodesk/pointer:
  // tocco = clic, trascinare = scorrere, tenere premuto = clic destro, tenere premuto e trascinare = trascinare.
  // Dal 13/12/2026, con "real" nello stato, e' un secondo monitor vero del PC: si accende e si spegne, e le finestre
  // ci si spostano senza chiudersi.
  var desk = { st: null, live: false, gen: 0, ctl: null, blob: null, show: null, homeOpen: false, set: false, q: Promise.resolve(), pendMove: null,
               armed: null, armTimer: 0 };
  function deskPost(path) {
    return fetch(path, { method: "POST", headers: { "X-Token": TOKEN } }).then(function (r) { return r.json(); });
  }
  function deskSend(path) {                       // in fila: giu', movimenti e su arrivano nell'ordine giusto
    desk.q = desk.q.then(function () { return deskPost(path).catch(function () {}); });
    return desk.q;
  }
  function loadDesk() {
    if (mods.desk === false) return;
    api("/api/echodesk").then(function (d) { desk.st = d; renderDesk(); }).catch(function () {});
  }
  setInterval(function () { if (ui.mode === "desk") loadDesk(); }, 1500);
  function deskWatch(s) {                         // a ogni /api/status: un'app spostata qui apre la scheda
    var d = s.desk;
    if (!d) return;
    if (desk.show !== null && d.show !== desk.show && mods.desk !== false && ui.mode !== "settings") {
      if (ui.mode !== "desk") toast("App moved to the Echo desktop", true);
      setMode("desk");
      desk.homeOpen = desk.set = false;
      loadDesk();
    }
    desk.show = d.show;
  }
  function deskActive() {
    var w = desk.st && desk.st.windows || [];
    for (var i = 0; i < w.length; i++) if (w[i].active && !w[i].iconic) return w[i];
    return null;
  }
  function deskEnter() {
    desk.homeOpen = desk.set = false;
    deskBar(true);                                 // la si vede un attimo: si capisce che c'e'
    loadDesk();
  }
  function deskLeave() { deskStream(false); }
  // Lo stream (multipart MJPEG) si legge con fetch e ogni JPEG va nell'<img> come blob: un <img> con lo stream
  // diretto non viene disegnato da tutti i browser (06/12/2026: il pannello del PC restava nero)
  function deskStream(on) {
    if (on && !desk.live) {
      desk.live = true;
      deskPull(++desk.gen);
    } else if (!on && desk.live) {
      desk.live = false;
      desk.gen++;
      if (desk.vend) { desk.vend(false); desk.vend = null; }
      if (desk.ctl) { try { desk.ctl.abort(); } catch (e) {} desk.ctl = null; }   // il PC smette di catturare
    }
  }
  function deskRetry(gen, ms) {
    if (gen !== desk.gen || !desk.live) return;
    desk.live = false;
    setTimeout(function () { if (ui.mode === "desk") loadDesk(); }, ms || 2000);
  }
  // Video vero a 60 fotogrammi al secondo (13/12/2026), decodificato in hardware: H.264 in un <video> con le Media
  // Source Extensions (deskvideo.py sul PC). Se il dispositivo o il PC non ce la fa restano le immagini qui sotto.
  var DESK_TYPE = 'video/mp4; codecs="avc1.42c01f"';
  function deskVideo(gen) {
    var v = document.getElementById("dkvid"), el = document.getElementById("desk"), ms = new MediaSource(), sb = null, q = [], size = 0;
    var ctl = new AbortController(), url = URL.createObjectURL(ms), shown = false, kept = 0, over = false, fast = false;
    desk.ctl = ctl;
    function end(broken) {
      if (over) return;
      over = true;
      try { ctl.abort(); } catch (e) {}
      v.onerror = null;
      v.removeAttribute("src"); v.load();
      URL.revokeObjectURL(url);
      if (broken && !shown) desk.noVideo = true;   // mai partito: su questo dispositivo si torna alle immagini
      if (gen === desk.gen && desk.live) deskRetry(gen, 300);
    }
    desk.vend = end;
    function pump() {
      if (over || !sb || sb.updating) return;
      try {
        var b = sb.buffered, n = b.length;
        if (n) {
          var lag = b.end(n - 1) - v.currentTime;
          if (lag > 2) return end(false);              // pagina rimasta indietro (schermo spento): si riparte da adesso
          fast = lag > (fast ? 0.12 : 0.15);          // un filo piu' veloce finche' non recupera
          var rate = lag > 0.4 ? 1.5 : fast ? 1.05 : 1;
          if (v.playbackRate !== rate) v.playbackRate = rate;
          if (v.currentTime - kept > 25) { kept = v.currentTime; sb.remove(0, kept - 12); return; }
        }
        if (!q.length) return;
        var all = q[0];
        if (q.length > 1) { all = new Uint8Array(size); for (var i = 0, o = 0; i < q.length; o += q[i++].length) all.set(q[i], o); }
        q = []; size = 0;
        sb.appendBuffer(all);
      } catch (e) { end(true); }
    }
    v.onerror = function () { end(true); };
    v.onplaying = function () { shown = true; el.classList.add("video"); };
    ms.addEventListener("sourceopen", function () {
      fetch("/api/echodesk/video?k=" + encodeURIComponent(TOKEN) + "&t=" + Date.now(), {signal: ctl.signal, cache: "no-store"}).then(function (r) {
        if (!r.ok || !r.body) { if (r.status === 501) desk.noVideo = true; throw new Error("video " + r.status); }
        sb = ms.addSourceBuffer(r.headers.get("X-Video") || DESK_TYPE);
        sb.addEventListener("updateend", pump);
        var p = v.play();
        if (p && p.catch) p.catch(function () {});
        var rd = r.body.getReader();
        return rd.read().then(function step(x) {
          if (over) { try { rd.cancel(); } catch (e) {} return; }
          if (x.done) return end(false);
          q.push(x.value); size += x.value.length;
          pump();
          return rd.read().then(step);
        });
      }).catch(function (e) { end(e && e.name === "NotSupportedError"); });
    }, {once: true});
    v.src = url;
  }
  // Nell'app Android (0.3.7) il video lo disegna l'app sotto la pagina, che qui diventa trasparente: 60 fotogrammi pieni
  // e meno ritardo. La pagina resta sopra per i tocchi e la barra.
  function deskApp(gen) {
    // offset* e non getBoundingClientRect: qui la scheda sta ancora scivolando dentro e il video finirebbe fuori schermo
    var r = document.getElementById("dkview"), k = window.devicePixelRatio || 1, s = desk.st.size || [2, 1];
    var w = Math.min(r.offsetWidth, r.offsetHeight * s[0] / s[1]), h = w * s[1] / s[0], el = document.documentElement;
    var over = false;
    function end() {
      if (over) return;
      over = true;
      el.classList.remove("deskapp");
      window.deskNative = null;
      EchoPadApp.deskVideoStop();
    }
    desk.vend = end;
    window.deskNative = function (what, why) {
      if (over) return;
      if (what === "on") { el.classList.add("deskapp"); return; }
      if (!el.classList.contains("deskapp") && (why || "").indexOf("HTTP") !== 0) desk.noApp = true;   // il decoder non parte
      end();
      if (gen === desk.gen && desk.live) deskRetry(gen, 300);
    };
    EchoPadApp.deskVideo("/api/echodesk/video?raw=1&k=" + encodeURIComponent(TOKEN), Math.round((r.offsetLeft + (r.offsetWidth - w) / 2) * k),
      Math.round((r.offsetTop + (r.offsetHeight - h) / 2) * k), Math.round(w * k), Math.round(h * k));
  }
  function deskPull(gen) {
    if (window.EchoPadApp && EchoPadApp.deskVideo && desk.st && desk.st.video && !desk.noApp) return deskApp(gen);
    if (!desk.noVideo && desk.st && desk.st.video && window.MediaSource && window.AbortController && MediaSource.isTypeSupported(DESK_TYPE))
      return deskVideo(gen);
    document.getElementById("desk").classList.remove("video");
    var img = document.getElementById("dkimg"), ctl = window.AbortController ? new AbortController() : null;
    desk.ctl = ctl;
    var buf = new Uint8Array(0), need = -1, head = 0;
    function find(seq, from) {                     // posizione di una sequenza di byte in buf
      outer: for (var i = from; i <= buf.length - seq.length; i++) {
        for (var j = 0; j < seq.length; j++) if (buf[i + j] !== seq[j]) continue outer;
        return i;
      }
      return -1;
    }
    var CRLF2 = [13, 10, 13, 10];
    // un fotogramma alla volta: se l'Echo sta ancora disegnando il precedente si tiene solo il piu' recente
    // (prima si accodavano tutti e l'immagine restava indietro)
    var busy = false, next = null;
    function show(bytes) {
      if (busy) { next = bytes; return; }
      busy = true;
      var url = URL.createObjectURL(new Blob([bytes], {type: "image/jpeg"})), old = desk.blob;
      desk.blob = url;
      img.onload = img.onerror = function () {
        if (old) URL.revokeObjectURL(old);
        busy = false;
        if (next && gen === desk.gen) { var b = next; next = null; show(b); }
      };
      img.src = url;
    }
    fetch("/api/echodesk/stream?k=" + encodeURIComponent(TOKEN) + "&t=" + Date.now(),
          ctl ? {signal: ctl.signal, cache: "no-store"} : {cache: "no-store"}).then(function (r) {
      if (!r.ok || !r.body) throw new Error("stream " + r.status);
      var rd = r.body.getReader();
      function step(x) {
        if (gen !== desk.gen) { try { rd.cancel(); } catch (e) {} return; }
        if (x.done) throw new Error("stream closed");
        var nb = new Uint8Array(buf.length + x.value.length);
        nb.set(buf); nb.set(x.value, buf.length); buf = nb;
        for (;;) {
          if (need < 0) {                          // intestazione della parte: serve Content-Length
            var e = find(CRLF2, 0);
            if (e < 0) break;
            var h = new TextDecoder().decode(buf.subarray(0, e)), m = /Content-Length:\s*(\d+)/i.exec(h);
            buf = buf.subarray(e + 4);
            need = m ? +m[1] : -1;
            if (need < 0) continue;
          }
          if (buf.length < need) break;
          show(buf.slice(0, need));
          buf = buf.subarray(need);
          need = -1;
        }
        return rd.read().then(step);
      }
      return rd.read().then(step);
    }).catch(function () { deskRetry(gen); });
  }
  function deskHome() {                           // si vede il menu invece dello schermo?
    var d = desk.st || {};
    // secondo monitor vero: acceso senza finestre si vede lo stesso (ci si puo' trascinare sopra qualcosa)
    return !d.available || desk.homeOpen || desk.set || (d.real ? !d.running : !deskActive());
  }
  function deskPick(sel, key, val) {
    [].forEach.call(document.querySelectorAll(sel + " button"), function (b) { b.classList.toggle("on", b.dataset[key] === val); });
  }
  function deskSwitch(id, on) {
    var b = document.getElementById(id);
    b.classList.toggle("on", !!on);
    b.setAttribute("aria-checked", on ? "true" : "false");
  }
  function deskIcon(a, cls) {
    return a.img ? '<img src="' + a.img + '&k=' + encodeURIComponent(TOKEN) + '" alt="">' : cls;
  }
  function renderDesk() {
    var d = desk.st || {}, el = document.getElementById("desk"), act = deskActive();
    function $(id) { return document.getElementById(id); }
    var real = !!d.real, wins = d.windows || [], home = deskHome(), below = d.side === "below";
    el.classList.toggle("home", home);
    el.classList.toggle("set", desk.set && !!d.available);
    el.classList.toggle("none", !d.available);
    deskStream(ui.mode === "desk" && !!d.running && (!!act || real) && !(real && home));
    $("dktitle").textContent = !home ? (act ? act.title || act.app : "Echo screen") : desk.set ? "Desktop settings" : "Desktop";
    ["dkmin", "dkclose", "dkkbd"].forEach(function (id) { $(id).disabled = !act; });
    $("dktopc").disabled = !act || act.movable === false;
    $("dktopc").title = real ? "Move this window to the PC" : "Move this app to the PC";
    $("dkoff").style.display = real && d.running ? "" : "none";
    $("dkmsg").textContent = d.available === false ? d.why || "" : "";
    // a sinistra: le finestre che ci sono, altrimenti lo schermo com'e' messo
    $("dkopen").style.display = wins.length ? "" : "none";
    $("dkstate").style.display = wins.length ? "none" : "";
    $("dkpic").className = (d.running || !real ? "on" : "") + (!real ? " alone" : below ? "" : " right");
    $("dkst").textContent = !real ? "Nothing open yet" : d.running ? "The Echo is on" : d.game ? "Off while you play" : "Second screen";
    $("dkhint").textContent = !real ? "Open an app here, or send one from the PC with the button next to minimize." :
      d.running ? "Drag a window past the " + (below ? "bottom" : "right") + " edge of the monitor, or open an app." :
      d.game ? "It comes back when you close the game." : "The Echo becomes a monitor of the PC. The other one goes black for a moment.";
    $("dkon").style.display = real ? "" : "none";
    $("dkon").textContent = d.running ? "Show the screen" : "Turn on";
    var wl = $("dkwins"), key = JSON.stringify([wins, real]);
    if (wl.dataset.key !== key) {
      wl.dataset.key = key;
      wl.innerHTML = "";
      wins.forEach(function (w) {
        var row = document.createElement("div"), go = document.createElement("button"), name = w.title || w.app || "Window";
        row.className = "dkwin" + (w.active && !w.iconic ? " cur" : "");
        go.className = "go";
        go.innerHTML = deskIcon(w, "<em></em>") + "<span></span>";
        if (!w.img) go.firstChild.textContent = (w.app || name).charAt(0).toUpperCase();
        go.lastChild.textContent = name.replace(/ [—–-] (Mozilla Firefox|Google Chrome|Chromium)$/, "");   // lo dice gia' l'icona
        go.onclick = function () {
          desk.homeOpen = false;
          deskPost("/api/echodesk/win/activate?id=" + w.id).then(loadDesk);
        };
        row.appendChild(go);
        if (real) {                                 // sul monitor vero la finestra ci va e basta, senza chiudersi
          var pc = document.createElement("button");
          pc.className = "pc";
          pc.textContent = "To PC";
          pc.onclick = function () {
            pc.classList.add("busy");
            deskPost("/api/echodesk/to_pc?id=" + w.id).then(function () { setTimeout(loadDesk, 500); });
          };
          row.appendChild(pc);
        }
        wl.appendChild(row);
      });
    }
    var g = $("dkgrid");
    key = JSON.stringify(d.apps || []);
    if (g.dataset.key !== key) {
      g.dataset.key = key;
      g.innerHTML = "";
      (d.apps || []).forEach(function (a) {
        var b = document.createElement("button");
        b.className = "dkapp";
        b.innerHTML = deskIcon(a, '<span class="e">' + a.icon + '</span>') + "<span></span>";
        b.lastChild.textContent = a.label;
        b.onclick = function () {
          b.classList.add("busy");
          deskPost("/api/echodesk/launch?app=" + a.id).then(function (j) {
            b.classList.remove("busy");
            toast(j.ok ? j.text : j.error, j.ok);
            if (j.ok) { desk.homeOpen = false; setTimeout(loadDesk, desk.st && desk.st.real ? 300 : 1500); }
          }).catch(function () { b.classList.remove("busy"); });
        };
        g.appendChild(b);
      });
    }
    // impostazioni
    $("dkside").style.display = $("dkgame").style.display = real ? "" : "none";
    $("dkmouse").style.display = real && d.mouse ? "" : "none";
    $("dkopt").style.display = d.cinnamon ? "" : "none";
    deskPick("#dkside", "v", d.side);
    deskPick("#dksize", "s", d.scale || "medium");
    $("dkmousev").textContent = (d.mouse || 1).toFixed(1) + "×";
    $("dksides").textContent = "Where the mouse crosses over" + (d.running ? ". The monitor goes black for a moment" : "");
    $("dksizet").textContent = real ? "Text size" : "App size";
    $("dksizes").textContent = !real ? "For the apps you open from now on" : d.running ? "The monitor goes black for a moment" : "Small leaves more room for apps";
    $("dkbtnt").textContent = real ? "Next to minimize: sends that window here" : "Next to minimize: reopens that app here";
    deskSwitch("dkbtn", d.button);
    deskSwitch("dkgameb", d.games_off);
  }
  [].forEach.call(document.querySelectorAll("#dksize button"), function (b) {
    b.onclick = function () {
      deskPost("/api/echodesk/scale?v=" + b.dataset.s).then(function (j) {
        if (!j.ok) { toast(j.error); return; }
        toast(desk.st && desk.st.real ? "Text size changed" : j.reopen ? "New size for apps opened from now on: close and reopen the open ones"
                       : "New size for the apps you open here", true);
        loadDesk();
      });
    };
  });
  // barra sopra l'immagine (06/12/2026): nascosta, compare dalla linguetta in alto e sparisce dopo qualche secondo
  function deskBar(on) {
    var el = document.getElementById("desk");
    clearTimeout(desk.barTimer);
    el.classList.toggle("bar", !!on);
    if (on) desk.barTimer = setTimeout(function () { el.classList.remove("bar"); }, 4500);
  }
  var pull = document.getElementById("dkpull");
  pull.addEventListener("pointerdown", function (e) { e.stopPropagation(); e.preventDefault(); deskBar(true); });
  document.getElementById("dkbar").addEventListener("pointerdown", function () { deskBar(true); });
  document.getElementById("dkbtn").onclick = function () {
    var on = !(desk.st && desk.st.button);
    deskPost("/api/echodesk/button?on=" + (on ? 1 : 0)).then(function (j) {
      if (!j.ok) toast(j.error);
      else toast(on ? "Button added next to minimize on the PC's windows" : "Button removed", true);
      loadDesk();
    });
  };
  // indietro, un passo alla volta: impostazioni, menu, schermo (se e' acceso), hub
  document.getElementById("dkhub").onclick = function () {
    if (desk.set) desk.set = false;
    else if (desk.homeOpen) {
      desk.homeOpen = false;
      if (deskHome()) return setMode("hub");
    } else return setMode("hub");
    renderDesk();
  };
  document.getElementById("dkgear").onclick = function () {
    desk.set = true;
    document.getElementById("dkset").scrollTop = 0;
    renderDesk();
  };
  function deskShow() {                           // dal menu allo schermo acceso
    if (!desk.st || !desk.st.running) return false;
    desk.homeOpen = false;
    renderDesk();
    return true;
  }
  document.getElementById("dkpic").onclick = deskShow;
  document.getElementById("dkon").onclick = function () {
    var b = this;
    if (deskShow()) return;
    b.classList.add("busy");
    deskPost("/api/echodesk/start").then(function (j) {
      b.classList.remove("busy");
      if (!j.ok) toast(j.error);
      desk.homeOpen = false;
      loadDesk();
    }).catch(function () { b.classList.remove("busy"); });
  };
  document.getElementById("dkoff").onclick = function () {
    var b = this;
    deskArm(b, "Tap again: windows go back to the PC, and its monitor goes black for a moment", function () {
      b.classList.add("busy");
      deskPost("/api/echodesk/stop").then(function (j) {
        b.classList.remove("busy");
        if (!j.ok) toast(j.error);
        desk.homeOpen = false;
        loadDesk();
      }).catch(function () { b.classList.remove("busy"); });
    });
  };
  [].forEach.call(document.querySelectorAll("#dkside button"), function (b) {
    b.onclick = function () {
      b.classList.add("busy");
      deskPost("/api/echodesk/side?v=" + b.dataset.v).then(function (j) {
        b.classList.remove("busy");
        if (!j.ok) toast(j.error);
        loadDesk();
      }).catch(function () { b.classList.remove("busy"); });
    };
  });
  [].forEach.call(document.querySelectorAll("#dkmouse button"), function (b) {
    b.onclick = function () {
      deskPost("/api/echodesk/mouse?step=" + b.dataset.v).then(function (j) { if (!j.ok) toast(j.error); loadDesk(); });
    };
  });
  document.getElementById("dkgameb").onclick = function () {
    deskPost("/api/echodesk/games?on=" + (desk.st && desk.st.games_off ? 0 : 1)).then(loadDesk);
  };
  document.getElementById("dkapps").onclick = function () { desk.homeOpen = true; renderDesk(); };
  // pulsanti che chiudono un'app: secondo tocco entro 3 s
  function deskArm(btn, label, go) {
    if (desk.armed === btn) {
      clearTimeout(desk.armTimer);
      desk.armed = null;
      btn.classList.remove("armed");
      go();
      return;
    }
    if (desk.armed) desk.armed.classList.remove("armed");
    desk.armed = btn;
    btn.classList.add("armed");
    toast(label);
    desk.armTimer = setTimeout(function () { btn.classList.remove("armed"); desk.armed = null; }, 3000);
  }
  document.getElementById("dkmin").onclick = function () {
    var a = deskActive();
    if (a) deskPost("/api/echodesk/win/minimize?id=" + a.id).then(loadDesk);
  };
  document.getElementById("dkclose").onclick = function () {
    var a = deskActive();
    if (a) deskArm(this, "Tap ✕ again to close " + (a.title || a.app), function () {
      deskPost("/api/echodesk/win/close?id=" + a.id).then(function () { setTimeout(loadDesk, 600); });
    });
  };
  document.getElementById("dktopc").onclick = function () {
    var a = deskActive(), btn = this;
    if (!a) return;
    if (desk.st && desk.st.real) {                  // la finestra ci va e basta: niente conferma
      deskPost("/api/echodesk/to_pc?id=" + a.id).then(function () { setTimeout(loadDesk, 700); });
      return;
    }
    deskArm(btn, "Tap again: " + (a.app || "the app") + " closes here and reopens on the PC", function () {
      btn.classList.add("busy");
      deskPost("/api/echodesk/to_pc?id=" + a.id).then(function (j) {
        if (!j.ok) { btn.classList.remove("busy"); toast(j.error); return; }
        (function poll(n) {
          api("/api/echodesk/job?id=" + j.id).then(function (r) {
            if (!r.done && n < 60) { setTimeout(function () { poll(n + 1); }, 700); return; }
            btn.classList.remove("busy");
            if (r.done) toast(r.done.ok ? r.done.text : r.done.error, r.done.ok);
            loadDesk();
          }).catch(function () { btn.classList.remove("busy"); });
        })(0);
      }).catch(function () { btn.classList.remove("busy"); });
    });
  };

  // --- tocchi ---
  var view = document.getElementById("dkview"), ring = document.getElementById("dkring");
  var tp = null;                                   // tocco in corso
  function deskXY(e) {
    var s = desk.st && desk.st.size || [960, 480], r = view.getBoundingClientRect();
    var k = Math.min(r.width / s[0], r.height / s[1]);
    return { x: Math.round((e.clientX - r.left - (r.width - s[0] * k) / 2) / k),
             y: Math.round((e.clientY - r.top - (r.height - s[1] * k) / 2) / k), k: k, cx: e.clientX, cy: e.clientY };
  }
  function ptr(t, p, extra) {
    return deskSend("/api/echodesk/pointer?t=" + t + "&x=" + p.x + "&y=" + p.y + (extra || ""));
  }
  view.addEventListener("pointerdown", function (e) {
    if (document.getElementById("desk").classList.contains("home") || e.button > 0) return;
    if (document.getElementById("desk").classList.contains("bar")) deskBar(false);
    e.preventDefault();
    try { view.setPointerCapture(e.pointerId); } catch (er) {}
    var p = deskXY(e);
    tp = { id: e.pointerId, start: p, last: p, moved: false, long: false, drag: false, acc: 0, accx: 0, t: Date.now() };
    tp.timer = setTimeout(function () {
      if (!tp || tp.moved) return;
      tp.long = true;                              // tenuto premuto: anello come segnale
      ring.style.left = p.cx - view.getBoundingClientRect().left + "px";
      ring.style.top = p.cy - view.getBoundingClientRect().top + "px";
      ring.classList.remove("go"); void ring.offsetWidth; ring.classList.add("go");
    }, 520);
  });
  view.addEventListener("pointermove", function (e) {
    if (!tp || e.pointerId !== tp.id) return;
    var p = deskXY(e), dx = p.cx - tp.start.cx, dy = p.cy - tp.start.cy;
    if (!tp.moved && dx * dx + dy * dy > 144) {
      tp.moved = true;
      clearTimeout(tp.timer);
      if (tp.long) { tp.drag = true; ptr("down", tp.start); }
    }
    if (!tp.moved) return;
    if (tp.drag) {                                 // trascinare col "mouse": un movimento alla volta (il piu' recente)
      tp.lastP = p;
      deskMove(tp);
      return;
    }
    // scorrere: una "tacca" della rotella ogni 34 pixel dell'Echo (il dito in su fa scendere la pagina)
    tp.acc += (tp.last.cy - p.cy) / tp.start.k;
    tp.accx += (tp.last.cx - p.cx) / tp.start.k;
    tp.last = p;
    var n = (tp.acc / 34) | 0, m = (tp.accx / 34) | 0;
    if (n || m) {
      tp.acc -= n * 34; tp.accx -= m * 34;
      deskScroll(tp.start, n, m);
    }
  });
  // movimenti e scorrimenti uniti: mentre una richiesta e' in viaggio (Wi-Fi dell'Echo, ~20-30 ms) i successivi si
  // sommano in una sola, cosi' non si forma una coda che resta indietro rispetto al dito
  var sc = { dy: 0, dx: 0, busy: false, p: null };
  function deskScroll(p, n, m) {
    sc.dy += n; sc.dx += m; sc.p = p;
    if (sc.busy || !(sc.dy || sc.dx)) return;
    var dy = sc.dy, dx = sc.dx;
    sc.dy = sc.dx = 0; sc.busy = true;
    ptr("scroll", sc.p, "&dy=" + dy + "&dx=" + dx).then(function () { sc.busy = false; deskScroll(sc.p, 0, 0); });
  }
  var mv = { busy: false, again: false };
  function deskMove(t) {
    if (mv.busy) { mv.again = true; return; }
    mv.busy = true; mv.again = false;
    ptr("move", t.lastP).then(function () {
      mv.busy = false;
      if (mv.again && tp === t) deskMove(t);
    });
  }
  function deskUp(e) {
    if (!tp || e.pointerId !== tp.id) return;
    clearTimeout(tp.timer);
    var t = tp;
    tp = null;
    if (t.drag) ptr("up", t.lastP || t.start);
    else if (!t.moved && t.long) ptr("rclick", t.start);
    else if (!t.moved && e.type === "pointerup") ptr("click", t.start);
  }
  view.addEventListener("pointerup", deskUp);
  view.addEventListener("pointercancel", deskUp);
  view.addEventListener("contextmenu", function (e) { e.preventDefault(); });
  view.addEventListener("wheel", function (e) {    // dal PC, con la rotella del mouse
    if (document.getElementById("desk").classList.contains("home")) return;
    e.preventDefault();
    deskScroll(deskXY(e), e.deltaY > 0 ? 1 : e.deltaY < 0 ? -1 : 0, e.deltaX > 0 ? 1 : e.deltaX < 0 ? -1 : 0);
  }, { passive: false });

  // --- tastiera: un campo invisibile apre quella del dispositivo; quello che si scrive va all'app ---
  var kin = document.getElementById("dkinput"), composing = false;
  function kreset() { kin.value = " "; try { kin.setSelectionRange(1, 1); } catch (e) {} }
  function deskType(body) {
    desk.q = desk.q.then(function () {
      return fetch("/api/echodesk/type", { method: "POST", headers: { "X-Token": TOKEN }, body: JSON.stringify(body) })
        .catch(function () {});
    });
  }
  document.getElementById("dkkbd").onclick = function () {
    if (document.activeElement === kin) { kin.blur(); return; }
    kreset();
    kin.focus();
  };
  kin.addEventListener("compositionstart", function () { composing = true; });
  kin.addEventListener("compositionend", function () { composing = false; kflush(); });
  kin.addEventListener("input", function () { if (!composing) kflush(); });
  function kflush() {
    var v = kin.value;
    if (v === "") deskType({ key: "Backspace" });                     // ha cancellato lo spazio sentinella
    else if (v.length > 1) deskType({ text: v.charAt(0) === " " ? v.slice(1) : v });
    kreset();
  }
  var KEYS = ["Enter", "Tab", "Escape", "Delete", "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End",
              "PageUp", "PageDown", "F5"];
  kin.addEventListener("keydown", function (e) {
    if (KEYS.indexOf(e.key) >= 0) { e.preventDefault(); deskType({ key: e.key }); }
    else if (e.ctrlKey && "acvzltw".indexOf(e.key) >= 0 && e.key.length === 1) {
      e.preventDefault(); deskType({ key: "ctrl+" + e.key });
    } else if (e.key === "Backspace" && kin.value === " ") { e.preventDefault(); deskType({ key: "Backspace" }); }
  });
