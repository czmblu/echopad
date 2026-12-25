// EchoPad (06/12/2026): pulsante accanto a "minimizza" sulla finestra attiva, che sposta l'app sul desktop
// dell'Echo: col secondo schermo vero (13/12/2026, "real" nel file qui sotto) ci va la finestra, e da li' torna;
// senza, EchoPad chiude l'app qui e la riapre la'. Lo installa e accende EchoPad (Desktop -> "Button on the
// PC's windows"); si vede solo se esiste ~/.cache/echopad/echodesk-button.
const St = imports.gi.St;
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;
const Meta = imports.gi.Meta;
const Main = imports.ui.main;
const Tooltips = imports.ui.tooltips;

const FLAG = GLib.get_home_dir() + "/.cache/echopad/echodesk-button";
// dov'e' il secondo schermo ("x y larghezza altezza"), scritto da EchoPad quando e' acceso
const SCREEN = GLib.get_home_dir() + "/.cache/echopad/echodesk-screen";
// c'e' solo mentre l'aggancio ai bordi e' sospeso: se Cinnamon si riavvia proprio li' lo si riaccende
const TILING = GLib.get_home_dir() + "/.cache/echopad/echodesk-tiling";
// c'e' solo mentre il mouse e' accelerato: se Cinnamon si riavvia proprio li' lo si rimette normale
const FASTER = GLib.get_home_dir() + "/.cache/echopad/echodesk-mouse";
const MATRIX = "Coordinate Transformation Matrix";
const ZONE = 220;         // px dal bordo verso l'Echo in cui non si aggancia
const PUSH = 20;          // px da spingere contro il bordo perche' il mouse scenda sull'Echo (non per sbaglio)
const SKIP = ["cinnamon", "nemo-desktop", "gnome-terminal", "hidamari", "steam_app_", "minecraft", "steam", "xephyr",
              "echopad", "obs", "gdlauncher", "prismlauncher", "lutris"];
const SKIP_REAL = ["cinnamon", "nemo-desktop", "hidamari"];
const BW = 32;            // larghezza dei pulsanti della barra del titolo (tema Mint-Y)

let ext = null;

function EchoDesk(meta) { this._init(meta); }

EchoDesk.prototype = {
    _init: function(meta) {
        this.dir = meta.path;
        this.win = null;
        this.winIds = [];
        this.busy = false;
        this.barriers = [];
        this._readFlag();
        this.wmPrefs = new Gio.Settings({ schema_id: "org.cinnamon.desktop.wm.preferences" });
    },

    _readFlag: function() {
        this.flagOn = GLib.file_test(FLAG, GLib.FileTest.EXISTS);
        this.real = false;
        try {
            this.real = imports.byteArray.toString(GLib.file_get_contents(FLAG)[1]).trim() === "real";
        } catch (e) {}
    },

    enable: function() {
        let icon = new St.Icon({ gicon: Gio.FileIcon.new(Gio.File.new_for_path(this.dir + "/move.svg")),
                                 icon_size: 16 });
        this.btn = new St.Button({ style_class: "echodesk-move", reactive: true, can_focus: false,
                                   track_hover: true, child: icon });
        this.tip = new Tooltips.Tooltip(this.btn, this.real ? "Move to Echo, or back to the PC" : "Move to the Echo desktop");
        this.btn.connect("clicked", () => this._click());
        Main.layoutManager.addChrome(this.btn, { visibleInFullscreen: false, affectsStruts: false,
                                                 affectsInputRegion: true });
        this.btn.hide();
        this.focusId = global.display.connect("notify::focus-window", () => this._track(global.display.focus_window));
        this.wsId = global.window_manager.connect("switch-workspace", () => this._update());
        let dir = Gio.File.new_for_path(GLib.get_home_dir() + "/.cache/echopad");
        try {
            this.mon = dir.monitor_directory(Gio.FileMonitorFlags.NONE, null);
            this.monId = this.mon.connect("changed", () => {
                this._readFlag();
                this._update();
                this._edges();
            });
        } catch (e) {
            this.mon = null;
        }
        this.layoutId = this.wmPrefs.connect("changed::button-layout", () => this._update());
        this.monsId = Main.layoutManager.connect("monitors-changed", () => this._edges());
        this.speed = 1;
        this.fast = this.was = 1;
        this.mice = [];
        this._mice(GLib.file_test(FASTER, GLib.FileTest.EXISTS), () => this._edges());
        this.muffin = new Gio.Settings({ schema_id: "org.cinnamon.muffin" });
        if (GLib.file_test(TILING, GLib.FileTest.EXISTS)) this._tiling(true);
        this.grabIds = [global.display.connect("grab-op-begin", (...a) => this._drag(a.includes(Meta.GrabOp.MOVING))),
                        global.display.connect("grab-op-end", () => this._drag(false))];
        this._track(global.display.focus_window);
    },

    // Trascinando una finestra verso l'Echo Cinnamon la prendeva per "mettila a mezzo schermo" appena toccava il bordo
    // (13/12/2026): vicino a quel bordo, e solo mentre si trascina, l'aggancio si sospende.
    _drag: function(on) {
        if (this.dragId) { GLib.source_remove(this.dragId); this.dragId = 0; }
        if (!on || !this.echo || !(this.muffin.get_boolean("edge-tiling") || this.paused)) { this._tiling(true); return; }
        this.dragId = GLib.timeout_add(GLib.PRIORITY_HIGH, 15, () => {
            let e = this.echo, [x, y] = global.get_pointer();
            if (!e) { this.dragId = 0; this._tiling(true); return false; }
            this._tiling(!(this.below ? y > e.y - ZONE : x > e.x - ZONE && y >= e.y && y < e.y + e.height));
            return true;
        });
    },

    _tiling: function(on) {
        if (on === !this.paused && !(on && GLib.file_test(TILING, GLib.FileTest.EXISTS))) return;
        try {
            if (!on) GLib.file_set_contents(TILING, "1");
            this.muffin.set_boolean("edge-tiling", on);
            if (on) GLib.unlink(TILING);
        } catch (e) {}
        this.paused = !on;
    },

    // L'Echo sotto al monitor e' piu' stretto: senza questo il mouse ci scende solo dal centro. Ai lati, spingendo
    // contro il bordo in basso, entra dal lato piu' vicino (13/12/2026).
    _edges: function() {
        let key = "", pieces = [], echo = null;
        try {
            let [x, y, w, h, k] = imports.byteArray.toString(GLib.file_get_contents(SCREEN)[1]).trim().split(" ").map(Number);
            this.speed = k > 1 && k < 6 ? k : 1;
            let mons = Main.layoutManager.monitors;
            echo = mons.find(m => m.x === x && m.y === y && m.width === w && m.height === h);
            let pc = echo && mons.find(m => m !== echo && m.y + m.height === y && m.x < x + w && m.x + m.width > x);
            if (pc) {
                if (pc.x < x) pieces.push([pc.x, x, x + 2]);
                if (pc.x + pc.width > x + w) pieces.push([x + w, pc.x + pc.width, x + w - 3]);
                key = [x, y, w, h, pc.x, pc.width].join(" ");
            }
            this.below = !!pc;
        } catch (e) {}                             // niente file: schermo spento
        this.echo = echo || null;
        this._follow();
        if (key === (this.edgesKey || "")) return;
        this.edgesKey = key;
        this._noEdges();
        for (let [x1, x2, to] of pieces) {
            let push = 0, last = 0;
            let b = new Meta.Barrier({ display: global.display, x1: x1, x2: x2, y1: echo.y, y2: echo.y,
                                       directions: Meta.BarrierDirection.NEGATIVE_Y });
            b.connect("hit", (bar, ev) => {
                push = ev.time - last > 200 ? ev.dy : push + ev.dy;
                last = ev.time;
                if (push < PUSH) return;
                push = 0;
                global.set_pointer(to, echo.y + 4);
            });
            this.barriers.push(b);
        }
    },

    // I mouse veri (non gli schermi tattili ne' le tavolette): quelli che libinput sa accelerare e che nessuno ha
    // gia' regolato a mano con la stessa matrice.
    _mice: function(stuck, then) {
        let cmd = "for i in $(xinput list --id-only); do echo \"#$i\"; xinput list-props \"$i\"; done 2>/dev/null";
        try {
            let proc = Gio.Subprocess.new(["sh", "-c", cmd], Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
            proc.communicate_utf8_async(null, null, (p, res) => {
                try {
                    let [, out] = p.communicate_utf8_finish(res), mice = [], left = false;
                    for (let dev of (out || "").split(/^#/m)) {
                        let m = dev.match(/Coordinate Transformation Matrix \(\d+\):\s*([-\d.]+), ([-\d.]+), ([-\d.]+), ([-\d.]+), ([-\d.]+)/);
                        if (!m || !/libinput Accel Speed \(/.test(dev)) continue;
                        let [a, b, c, d, e] = m.slice(1, 6).map(Number);
                        let ours = a === e && !b && !c && !d && (a === 1 || stuck || Math.abs(a - this.was) < 0.01);
                        if (ours) mice.push(parseInt(dev));
                        if (ours && a !== 1) left = true;
                    }
                    this.mice = mice;
                    if (left && this.fast === 1) this._mouse(1, true);
                } catch (e) {}
                if (then) then();
            });
        } catch (e) {
            if (then) then();                      // senza xinput il mouse resta com'e'
        }
    },

    _mouse: function(k, force) {
        if (k === this.fast && !force) return;
        this.fast = k;
        if (k !== 1) this.was = k;
        try {
            if (k !== 1) GLib.file_set_contents(FASTER, String(k));
            for (let id of this.mice)
                Gio.Subprocess.new(["xinput", "set-prop", String(id), MATRIX].concat([k, 0, 0, 0, k, 0, 0, 0, 1].map(String)),
                                   Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE);
            if (k === 1) GLib.unlink(FASTER);
        } catch (e) {}
    },

    // Sull'Echo i punti sono piu' fitti: finche' il mouse e' li' va piu' veloce (14/12/2026). Fuori si guarda dov'e'
    // 12 volte al secondo, dentro 40, cosi' all'uscita torna normale subito.
    _follow: function() {
        if (this.followId) { GLib.source_remove(this.followId); this.followId = 0; }
        let e = this.echo;
        if (!e || this.speed <= 1) { this._mouse(1); return; }
        let [x, y] = global.get_pointer();
        let inside = x >= e.x && x < e.x + e.width && y >= e.y && y < e.y + e.height;
        let out = !inside && this.fast !== 1;
        this._mouse(inside ? this.speed : 1);
        if (out) this._mice(false);                // un mouse collegato nel frattempo
        this.followId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, inside ? 25 : 80, () => {
            this.followId = 0;
            this._follow();
            return false;
        });
    },

    _noEdges: function() {
        for (let b of this.barriers) { try { b.destroy(); } catch (e) {} }
        this.barriers = [];
    },

    disable: function() {
        (this.grabIds || []).forEach(id => global.display.disconnect(id));
        this.grabIds = [];
        this._drag(false);
        if (this.monsId) Main.layoutManager.disconnect(this.monsId);
        this._noEdges();
        this.edgesKey = "";
        this.echo = null;
        this._follow();
        this._track(null);
        if (this.focusId) global.display.disconnect(this.focusId);
        if (this.wsId) global.window_manager.disconnect(this.wsId);
        if (this.mon) { this.mon.disconnect(this.monId); this.mon.cancel(); }
        if (this.layoutId) this.wmPrefs.disconnect(this.layoutId);
        if (this.tip) this.tip.destroy();
        if (this.btn) { Main.layoutManager.removeChrome(this.btn); this.btn.destroy(); }
        this.btn = null;
    },

    _track: function(win) {
        if (this.win) {
            for (let id of this.winIds) {
                try { this.win.disconnect(id); } catch (e) {}
            }
        }
        this.winIds = [];
        this.win = win;
        if (win) {
            for (let sig of ["position-changed", "size-changed", "notify::minimized", "notify::fullscreen",
                             "notify::maximized-horizontally", "notify::maximized-vertically", "workspace-changed"]) {
                try { this.winIds.push(win.connect(sig, () => this._update())); } catch (e) {}
            }
            this.winIds.push(win.connect("unmanaged", () => this._track(null)));
        }
        this._update();
    },

    _skip: function(w) {
        if (!w || w.window_type !== Meta.WindowType.NORMAL || w.minimized || w.is_fullscreen()) return true;
        if (w.get_workspace && w.get_workspace() !== global.workspace_manager.get_active_workspace() &&
            !w.is_on_all_workspaces()) return true;
        let cls = (w.get_wm_class() || "").toLowerCase(), inst = (w.get_wm_class_instance() || "").toLowerCase();
        return (this.real ? SKIP_REAL : SKIP).some(s => cls.startsWith(s) || inst.startsWith(s));
    },

    // quanti pulsanti ci sono a destra di "minimizza" compreso (":minimize,maximize,close" -> 3)
    _slots: function() {
        let layout = this.wmPrefs.get_string("button-layout") || ":minimize,maximize,close";
        let right = (layout.split(":")[1] || "").split(",").filter(s => s);
        let i = right.indexOf("minimize");
        return i >= 0 ? right.length - i : right.length;
    },

    _update: function() {
        if (!this.btn) return;
        let w = this.win;
        if (!this.flagOn || this._skip(w)) { this.btn.hide(); return; }
        let s = global.ui_scale || 1, r = w.get_frame_rect(), x, y, bw, bh;
        let th = 0;
        if (!w.is_client_decorated()) {
            try { th = w.frame_rect_to_client_rect(r).y - r.y; } catch (e) { th = 0; }
        }
        if (th >= 16 * s) {
            // barra del titolo di Cinnamon: subito a sinistra di "minimizza"
            bw = 28 * s; bh = Math.min(th - 6 * s, 24 * s);
            x = r.x + r.width - (this._slots() + 1) * BW * s + (BW * s - bw) / 2;
            y = r.y + (th - bh) / 2;
        } else {
            // finestra che disegna da se' i suoi pulsanti (Discord, Claude, app GTK con la headerbar):
            // linguetta sopra la finestra, all'altezza di "minimizza"; se sopra non c'e' posto, in alto al centro
            bw = 30 * s; bh = 20 * s;
            let area = w.get_work_area_current_monitor();
            x = r.x + r.width - 92 * s - bw / 2;
            y = r.y - bh;
            if (y < area.y) { x = r.x + (r.width - bw) / 2; y = r.y; }
        }
        this.btn.set_size(Math.round(bw), Math.round(bh));
        this.btn.set_position(Math.round(x), Math.round(y));
        this.btn.show();
    },

    _readToken: function() {
        try {
            let [ok, data] = GLib.file_get_contents(GLib.get_home_dir() + "/.config/echopad/token");
            let token = imports.byteArray.toString(data).trim();
            let port = 8765;
            try {
                let [ok2, cfg] = GLib.file_get_contents(GLib.get_home_dir() + "/.config/echopad/config.json");
                port = JSON.parse(imports.byteArray.toString(cfg)).port || 8765;
            } catch (e) {}
            return [token, port];
        } catch (e) {
            return [null, 8765];
        }
    },

    _click: function() {
        if (this.busy || !this.win) return;
        let [token, port] = this._readToken();
        if (!token) { Main.notify("EchoPad", "EchoPad isn't set up on this PC"); return; }
        let xid = this.win.get_xwindow();
        this.busy = true;
        this.btn.add_style_class_name("busy");
        let argv = ["curl", "-s", "-m", "60", "-X", "POST", "-H", "X-Token: " + token,
                    "http://127.0.0.1:" + port + "/api/echodesk/to_echo?wait=1&xid=" + xid];
        let done = (msg) => {
            this.busy = false;
            if (this.btn) this.btn.remove_style_class_name("busy");
            if (msg) Main.notify("EchoPad", msg);
        };
        try {
            let proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
            proc.communicate_utf8_async(null, null, (p, res) => {
                try {
                    let [, out] = p.communicate_utf8_finish(res);
                    let j = JSON.parse(out || "{}");
                    done(j.ok ? null : (j.error || "Couldn't move the app"));
                } catch (e) {
                    done("EchoPad isn't answering");
                }
            });
        } catch (e) {
            done("curl is missing");
        }
    }
};

function init(meta) { ext = new EchoDesk(meta); }
function enable() { ext.enable(); }
function disable() { ext.disable(); }
