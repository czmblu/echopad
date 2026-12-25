package io.github.czmblu.echopad;

import android.app.Activity;
import android.content.ComponentName;
import android.content.pm.PackageManager;
import android.provider.Settings;
import org.json.JSONObject;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.net.URL;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/**
 * EchoPad for Android: the EchoPad panel served by your PC, full screen, with the screen kept on.
 * All the logic is in EchoPad on the PC, except the Security tab (SecurityService), which must also work with the PC off.
 *
 * Connecting: scan the QR code shown by EchoPad with the phone camera and pick "EchoPad",
 * or type the address on the first screen. The address (with its code) is kept on this device only.
 */
public class MainActivity extends Activity {
    static final String VERSION = "0.4.2";
    private static final String SETUP = "file:///android_asset/setup.html";
    static final String OFFLINE = "file:///android_asset/offline.html";

    private WebView web;
    private android.widget.FrameLayout root;
    private android.view.SurfaceView deskView;
    private DeskVideo desk;
    private SharedPreferences prefs;
    // una sola pagina viva: aperta come Home e dall'icona sarebbero due (e la voce di Echo si sentirebbe due volte)
    private static MainActivity current;
    static volatile boolean front;          // on screen now (SecurityService brings it back while locked)

    /** The lock screen came or went: the page stops drawing behind it (less heat), but stays alive for the alarms. */
    static void locked(boolean on) {
        MainActivity a = current;
        if (a != null && a.web != null) a.web.evaluateJavascript("window.secLocked && secLocked(" + on + ")", null);
    }

    /** 19/12/2026: con una WebView piu' vecchia della 90 il pannello si vede male (layout e animazioni moderni):
     *  lo dice una volta per versione, con il nome del pacchetto da aggiornare. */
    private void oldWebViewWarning() {
        if (Build.VERSION.SDK_INT < 26) return;           // getCurrentWebViewPackage arriva con Android 8
        try {
            android.content.pm.PackageInfo p = WebView.getCurrentWebViewPackage();
            if (p == null || p.versionName == null) return;
            int major = Integer.parseInt(p.versionName.split("\\.")[0]);
            String key = "webview_warned_" + p.versionName;
            if (major >= 90 || prefs.getBoolean(key, false)) return;
            prefs.edit().putBoolean(key, true).apply();
            new android.app.AlertDialog.Builder(this)
                .setTitle("Old WebView (" + major + ")")
                .setMessage("EchoPad needs Android System WebView 90 or newer, so parts of the panel may look wrong. "
                        + "Update \"" + p.packageName + "\" from the app store, or install a newer WebView.")
                .setPositiveButton("OK", null)
                .show();
        } catch (RuntimeException e) {
            // numero di versione strano: niente avviso
        }
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        if (current != null && current != this) current.finish();
        current = this;
        Window w = getWindow();
        w.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (Build.VERSION.SDK_INT >= 28) {
            WindowManager.LayoutParams lp = w.getAttributes();
            lp.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            w.setAttributes(lp);
        }
        prefs = getSharedPreferences("echopad", MODE_PRIVATE);

        web = new WebView(this);
        web.setBackgroundColor(0xFF0F1115);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);      // Echo's voice and alarms play without a first tap
        s.setUserAgentString(s.getUserAgentString() + " EchoPadApp/" + VERSION);
        web.addJavascriptInterface(new Bridge(), "EchoPadApp");
        oldWebViewWarning();
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame() && !req.getUrl().toString().startsWith("file:")) {
                    // maybe the PC just has a new address (Wi-Fi instead of cable...): look for it meanwhile
                    view.loadUrl(findPc() ? OFFLINE + "#search" : OFFLINE);
                }
            }

            @Override
            public void onReceivedHttpError(WebView view, WebResourceRequest req, WebResourceResponse res) {
                // wrong or old code: the PC answers 403. Back to the first screen with the address to fix,
                // instead of staying stuck on "Access denied".
                if (req.isForMainFrame() && res.getStatusCode() == 403) {
                    String saved = prefs.getString("url", "");
                    prefs.edit().putString("last", saved).remove("url").apply();
                    view.loadUrl(SETUP + "#denied");
                }
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                Uri u = req.getUrl();
                String saved = prefs.getString("url", "");
                if ("file".equals(u.getScheme())) return false;
                if (!saved.isEmpty() && u.getHost() != null && u.getHost().equals(Uri.parse(saved).getHost())) {
                    return false;                                // the PC's own pages stay here
                }
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, u)); // anything else in the browser
                } catch (Exception ignored) {
                }
                return true;
            }
        });
        root = new android.widget.FrameLayout(this);          // the second screen's video goes under the page (DeskVideo)
        root.addView(web, new android.widget.FrameLayout.LayoutParams(-1, -1));
        setContentView(root);
        handle(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handle(intent);
    }

    private void handle(Intent intent) {
        Uri u = intent != null ? intent.getData() : null;
        if (u != null && valid(u.toString())) {
            boolean control = "/control".equals(u.getPath());           // the QR code of "Control for phones"
            if (control && u.getPort() == Hub.PORT) {                   // Control served by the Echo Show: it opens even with the PC off
                prefs.edit().putString("control", u.toString()).apply();
                startActivity(new Intent(this, ControlActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                if (web.getUrl() == null) finish();                     // the panel wasn't open
                return;
            }
            prefs.edit().putString("url", control ? u.buildUpon().path("/").build().toString() : u.toString()).apply();
            if (control) startActivity(new Intent(this, ControlActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        }
        load();
    }

    private void load() {
        String url = prefs.getString("url", "");
        web.loadUrl(url.isEmpty() ? SETUP : url);
    }

    /** An EchoPad address: http(s)://host[:port]/?k=code */
    static boolean valid(String s) {
        try {
            Uri u = Uri.parse(s.trim());
            String scheme = u.getScheme();
            return ("http".equals(scheme) || "https".equals(scheme)) && u.getHost() != null
                    && !u.getHost().isEmpty() && u.getQueryParameter("k") != null
                    && !u.getQueryParameter("k").isEmpty();
        } catch (Exception e) {
            return false;
        }
    }

    // ---- The PC changed address (01/12/2026) ----
    // A PC on Wi-Fi instead of a cable, or a router that hands out a new address, and the saved address points
    // nowhere. While the PC isn't answering, look on the local network (the old address's /24 and this device's)
    // for an EchoPad that accepts our code, and move there. Another EchoPad, with another code, answers 403.
    private volatile boolean scanning = false;
    private volatile long lastScan = 0;

    /** Starts a search in the background; true if one is running (the offline page then says so). */
    private boolean findPc() {
        String saved = prefs.getString("url", "");
        if (scanning) return true;
        if (saved.isEmpty() || System.currentTimeMillis() - lastScan < 20000) return false;
        Uri su = Uri.parse(saved);
        String token = su.getQueryParameter("k"), host = su.getHost();
        int port = su.getPort() > 0 ? su.getPort() : 80;
        if (token == null || host == null) return false;
        scanning = true;
        lastScan = System.currentTimeMillis();
        new Thread(() -> {
            String found = null;
            try {
                Set<String> prefixes = new LinkedHashSet<>();
                if (host.matches("\\d+\\.\\d+\\.\\d+\\.\\d+")) prefixes.add(host.substring(0, host.lastIndexOf('.') + 1));
                for (NetworkInterface ni : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                    for (InetAddress a : Collections.list(ni.getInetAddresses())) {
                        if (a instanceof Inet4Address && a.isSiteLocalAddress() && !a.isLoopbackAddress()) {
                            String ip = a.getHostAddress();
                            prefixes.add(ip.substring(0, ip.lastIndexOf('.') + 1));
                        }
                    }
                }
                ExecutorService pool = Executors.newFixedThreadPool(32);
                AtomicReference<String> hit = new AtomicReference<>();
                for (String p : prefixes) {
                    for (int i = 1; i < 255; i++) {
                        String ip = p + i;
                        if (ip.equals(host)) continue;
                        pool.execute(() -> {
                            if (hit.get() == null && isEchoPad(ip, port, token)) hit.compareAndSet(null, ip);
                        });
                    }
                }
                pool.shutdown();
                pool.awaitTermination(40, TimeUnit.SECONDS);
                found = hit.get();
            } catch (Exception ignored) {
            } finally {
                scanning = false;
            }
            if (found != null) {
                prefs.edit().putString("url", "http://" + found + ":" + port + "/?k=" + token).apply();
                runOnUiThread(this::load);
            }
        }).start();
        return true;
    }

    private static boolean isEchoPad(String ip, int port, String token) {
        try {
            HttpURLConnection c = (HttpURLConnection) new URL("http://" + ip + ":" + port
                    + "/manifest.webmanifest?k=" + Uri.encode(token)).openConnection();
            c.setConnectTimeout(600);
            c.setReadTimeout(2000);
            int code = c.getResponseCode();
            c.disconnect();
            return code == 200;
        } catch (Exception e) {
            return false;
        }
    }

    private ComponentName homeAlias() {
        return new ComponentName(this, getPackageName() + ".Home");
    }

    @Override
    public void onWindowFocusChanged(boolean focus) {
        super.onWindowFocusChanged(focus);
        if (focus) fullScreen();
    }

    @SuppressWarnings("deprecation")
    private void fullScreen() {
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            WindowInsetsController c = getWindow().getInsetsController();
            if (c != null) {
                c.hide(WindowInsets.Type.systemBars());
                c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            }
        } else {
            getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                    | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                    | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                    | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
        }
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        moveTaskToBack(true);       // the panel has its own navigation: Back just leaves the app
    }

    /** Second screen of the PC: url of the stream and where it goes, in pixels. The page hears about it in deskNative(). */
    private void deskStart(String url, int x, int y, int w, int h) {
        deskStop();
        web.setBackgroundColor(0);
        deskView = new android.view.SurfaceView(this);
        android.widget.FrameLayout.LayoutParams lp = new android.widget.FrameLayout.LayoutParams(w, h);
        lp.leftMargin = x;
        lp.topMargin = y;
        deskView.getHolder().addCallback(new android.view.SurfaceHolder.Callback() {
            @Override public void surfaceCreated(android.view.SurfaceHolder holder) {
                desk = new DeskVideo(url, holder.getSurface(), new DeskVideo.Events() {
                    @Override public void first() { tellDesk("on", ""); }
                    @Override public void ended(String why) { tellDesk("ended", why); }
                });
            }
            @Override public void surfaceChanged(android.view.SurfaceHolder holder, int f, int w, int h) { }
            @Override public void surfaceDestroyed(android.view.SurfaceHolder holder) {
                if (desk != null) { desk.stop(); desk = null; }
            }
        });
        root.addView(deskView, 0, lp);
    }

    private void deskStop() {
        if (deskView == null) return;
        if (desk != null) { desk.stop(); desk = null; }
        root.removeView(deskView);
        deskView = null;
        web.setBackgroundColor(0xFF0F1115);
    }

    private void tellDesk(String what, String why) {
        web.evaluateJavascript("window.deskNative && deskNative('" + what + "'," + JSONObject.quote(why) + ")", null);
    }

    @Override
    protected void onDestroy() {
        deskStop();
        if (current == this) current = null;
        if (web != null) web.destroy();
        super.onDestroy();
    }

    @Override
    protected void onPause() {
        super.onPause();
        front = false;
        web.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        front = true;
        web.onResume();
        if (SecurityService.enabled(this) && SecurityService.self == null) SecurityService.start(this);
        HubHost.start(this);
    }

    /** Called by the setup and offline pages, and by EchoPad (Settings -> Connect -> Forget this PC). */
    class Bridge {
        @JavascriptInterface
        public boolean connect(String url) {
            if (!valid(url)) return false;
            url = url.trim();
            if ("/control".equals(Uri.parse(url).getPath())) url = Uri.parse(url).buildUpon().path("/").build().toString();
            prefs.edit().putString("url", url).apply();
            runOnUiThread(MainActivity.this::load);
            return true;
        }

        /**
         * EchoPad's page calls this while the PC hasn't answered for a while (01/12/2026): the page itself loaded
         * fine, so onReceivedError never fires, but the PC may have moved (cable back, Wi-Fi...). Look for it on
         * the network; move only if it answers somewhere else, otherwise the page stays (alarms keep working).
         */
        @JavascriptInterface
        public void lost() {
            findPc();
        }

        @JavascriptInterface
        public void retry() {
            runOnUiThread(MainActivity.this::load);
        }

        @JavascriptInterface
        public void forget() {
            prefs.edit().remove("url").apply();
            runOnUiThread(MainActivity.this::load);
        }

        /** Draws the PC's second screen under the page; only from the PC this app is connected to. */
        @JavascriptInterface
        public boolean deskVideo(String path, int x, int y, int w, int h) {
            String saved = prefs.getString("url", "");
            if (saved.isEmpty() || !path.startsWith("/api/") || w < 1 || h < 1) return false;
            Uri u = Uri.parse(saved);
            runOnUiThread(() -> deskStart(u.getScheme() + "://" + u.getEncodedAuthority() + path, x, y, w, h));
            return true;
        }

        @JavascriptInterface
        public void deskVideoStop() {
            runOnUiThread(MainActivity.this::deskStop);
        }

        @JavascriptInterface
        public String deskVideoStats() {
            DeskVideo d = desk;
            return d == null ? "" : d.stats();
        }

        /** The last address that was refused, to show it again on the first screen. */
        @JavascriptInterface
        public String last() {
            return prefs.getString("last", "");
        }

        /**
         * Update the app from the PC (28/11/2026): downloads the APK served by EchoPad and opens Android's
         * installer. Returns "ok", "permission" (the user must allow installs first: the settings page opens)
         * or "error". Only addresses on the PC this app is connected to are accepted.
         */
        @JavascriptInterface
        public String update(String url) {
            String saved = prefs.getString("url", "");
            Uri u = Uri.parse(url == null ? "" : url);
            if (saved.isEmpty() || u.getHost() == null || !u.getHost().equals(Uri.parse(saved).getHost())) {
                return "error";
            }
            if (Build.VERSION.SDK_INT >= 26 && !getPackageManager().canRequestPackageInstalls()) {
                runOnUiThread(() -> {
                    try {
                        startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                                Uri.parse("package:" + getPackageName())));
                    } catch (Exception ignored) {
                    }
                });
                return "permission";
            }
            new Thread(() -> {
                try {
                    File f = new File(getCacheDir(), ApkProvider.FILE);
                    HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
                    c.setConnectTimeout(8000);
                    c.setReadTimeout(30000);
                    if (c.getResponseCode() != 200) throw new IOException("HTTP " + c.getResponseCode());
                    try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(f)) {
                        byte[] b = new byte[65536];
                        int n;
                        while ((n = in.read(b)) > 0) out.write(b, 0, n);
                    }
                    if (Build.VERSION.SDK_INT >= 31 && silent(f)) return;
                    Intent i = new Intent(Intent.ACTION_VIEW)
                            .setDataAndType(ApkProvider.uri(MainActivity.this), "application/vnd.android.package-archive")
                            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(i);
                } catch (Exception e) {
                    String js = "typeof toast === 'function' && toast(" + JSONObject.quote("App update failed: " + e.getMessage()) + ")";
                    runOnUiThread(() -> web.evaluateJavascript(js, null));
                }
            }).start();
            return "ok";
        }

        /**
         * Android 12+ lets an app update itself without asking (same signature, installs already allowed). It may still ask
         * the first time: then Installed shows Android's question. False = not possible, use the installer.
         */
        private boolean silent(File apk) {
            android.content.pm.PackageInstaller pi = getPackageManager().getPackageInstaller();
            int id = -1;
            try {
                android.content.pm.PackageInstaller.SessionParams p = new android.content.pm.PackageInstaller.SessionParams(
                        android.content.pm.PackageInstaller.SessionParams.MODE_FULL_INSTALL);
                p.setAppPackageName(getPackageName());
                p.setRequireUserAction(android.content.pm.PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
                id = pi.createSession(p);
                try (android.content.pm.PackageInstaller.Session s = pi.openSession(id)) {
                    try (InputStream in = new java.io.FileInputStream(apk); OutputStream out = s.openWrite("app", 0, apk.length())) {
                        byte[] b = new byte[65536];
                        for (int n; (n = in.read(b)) > 0; ) out.write(b, 0, n);
                        s.fsync(out);
                    }
                    s.commit(android.app.PendingIntent.getBroadcast(MainActivity.this, id, new Intent(MainActivity.this, Installed.class),
                            android.app.PendingIntent.FLAG_UPDATE_CURRENT | android.app.PendingIntent.FLAG_MUTABLE).getIntentSender());
                }
                return true;
            } catch (Exception e) {
                if (id >= 0) try { pi.abandonSession(id); } catch (Exception ignored) {}
                return false;
            }
        }

        /** "Use as home screen": the app opens when the device starts and on the Home button (Echo Show, tablets). */
        @JavascriptInterface
        public boolean isHome() {
            return getPackageManager().getComponentEnabledSetting(homeAlias())
                    == PackageManager.COMPONENT_ENABLED_STATE_ENABLED;
        }

        @JavascriptInterface
        public void setHome(boolean on) {
            getPackageManager().setComponentEnabledSetting(homeAlias(), on
                    ? PackageManager.COMPONENT_ENABLED_STATE_ENABLED
                    : PackageManager.COMPONENT_ENABLED_STATE_DEFAULT, PackageManager.DONT_KILL_APP);
            if (on) {                       // Android asks which home app to use: pick EchoPad, "Always"
                runOnUiThread(() -> {
                    try {
                        startActivity(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)
                                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                    } catch (Exception ignored) {
                    }
                });
            }
        }

        // ---- Security tab (12/12/2026). The page can look and turn the alarm on; turning it off and unlocking take the
        // password on the keypad or the phone, so there is nothing here for that.

        /** "" if this device can't (no camera, old Android, or EchoPad isn't its home screen), otherwise the state (JSON). */
        @JavascriptInterface
        public String security() {
            if (Build.VERSION.SDK_INT < 28 || !isHome()
                    || !getPackageManager().hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY)) return "";
            SecurityService s = SecurityService.self;
            SharedPreferences p = SecurityService.prefs(MainActivity.this);
            if (s == null) return "{\"off\":true,\"password\":" + p.contains("password") + "}";
            String a = s.state();
            // the code opens the phone page, which can turn everything off: never shown while the alarm or the lock is on
            return a.substring(0, a.length() - 1) + ",\"code\":" + JSONObject.quote(s.armed() || s.locked() ? "" : s.code())
                    + ",\"view\":" + JSONObject.quote(s.armed() || s.locked() ? "" : s.view())       // for the PC: only looking
                    + ",\"urls\":" + new org.json.JSONArray(SecurityService.addresses()) + "}";
        }

        /** Turns the alarm on (choosing the password first, if there is none). "ok" or what is missing. */
        @JavascriptInterface
        public String securityStart() { return security("arm"); }

        @JavascriptInterface
        public String securityPassword() { return security("password"); }

        /** Locks EchoPad without the alarm (hold the centre); chooses the password first, if there is none. "ok" or what is missing. */
        @JavascriptInterface
        public String securityLock() { return security("lock"); }

        /** Camera picture for aiming the device: "number,base64" or "". */
        @JavascriptInterface
        public String securityPeek(String after) {
            SecurityService s = SecurityService.self;
            if (s == null) { security("look"); return ""; }
            try { return s.peek(Long.parseLong(after)); } catch (NumberFormatException e) { return ""; }
        }

        @JavascriptInterface
        public boolean securityExit(int seconds) {
            SecurityService s = SecurityService.self;
            return s != null && !s.locked() && s.set("exit", String.valueOf(seconds));
        }

        /** Flip the picture: "mirror" = left-right, "upside" = top-bottom. */
        @JavascriptInterface
        public boolean securityFlip(String what, boolean on) {
            SecurityService s = SecurityService.self;
            return s != null && !s.locked() && (what.equals("mirror") || what.equals("upside")) && s.set(what, on ? "1" : "0");
        }

        /** Record by hand, without the alarm. */
        @JavascriptInterface
        public boolean securityRecord(boolean on) {
            SecurityService s = SecurityService.self;
            return s != null && !s.locked() && s.set("manual", on ? "1" : "0");
        }

        /** The power button of the tab. Off = nothing left running; refused while the alarm or the lock is on. */
        @JavascriptInterface
        public boolean securityPower(boolean on) {
            SecurityService s = SecurityService.self;
            return on ? security("on").equals("ok") : s == null || s.off();
        }

        private String security(String what) {
            // il microfono (citofono) si chiede una volta, insieme alla telecamera o da solo; senza, il resto va lo stesso
            SharedPreferences sp = SecurityService.prefs(MainActivity.this);
            boolean askMic = checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED
                    && !sp.getBoolean("micAsked", false);
            if (checkSelfPermission(android.Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
                sp.edit().putBoolean("micAsked", true).apply();
                runOnUiThread(() -> requestPermissions(askMic ? new String[]{android.Manifest.permission.CAMERA, android.Manifest.permission.RECORD_AUDIO}
                        : new String[]{android.Manifest.permission.CAMERA}, 1));
                return "Allow the camera, then try again";
            }
            if (askMic) {
                sp.edit().putBoolean("micAsked", true).apply();
                runOnUiThread(() -> requestPermissions(new String[]{android.Manifest.permission.RECORD_AUDIO}, 2));
            }
            if (!Settings.canDrawOverlays(MainActivity.this)) {
                runOnUiThread(() -> startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + getPackageName()))));
                return "Allow \"display over other apps\", then try again";
            }
            SecurityService.prefs(MainActivity.this).edit().putBoolean("on", true).apply();
            runOnUiThread(() -> { SecurityService.start(MainActivity.this); whenReady(what, 20); });
            return "ok";
        }

        private void whenReady(String what, int tries) {
            SecurityService s = SecurityService.self;
            if (s == null) { if (tries > 0) web.postDelayed(() -> whenReady(what, tries - 1), 100); return; }
            if (what.equals("password")) s.choosePassword("");
            else if (what.equals("arm") || what.equals("lock")) {
                String k = what.equals("arm") ? "armed" : "locked";
                if (s.hasPassword()) s.set(k, "1"); else s.choosePassword(k);
            }
        }

        @JavascriptInterface
        public String version() {
            return VERSION;
        }
    }
}
