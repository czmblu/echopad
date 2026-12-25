package io.github.czmblu.echopad;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/**
 * EchoPad Control on the phone (12/12/2026): its own icon next to EchoPad's, the /control page of the same PC.
 * Upright like any phone app, without keeping the screen on. The address is the one EchoPad is connected to,
 * or the one of the "Control for phones" QR code.
 */
public class ControlActivity extends Activity {
    private WebView web;
    private SharedPreferences prefs;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        prefs = getSharedPreferences("echopad", MODE_PRIVATE);
        web = new WebView(this);
        web.setBackgroundColor(0xFF070B10);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setUserAgentString(s.getUserAgentString() + " EchoPadControl/" + MainActivity.VERSION);
        web.addJavascriptInterface(new Bridge(), "EchoPadApp");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame() && !"file".equals(req.getUrl().getScheme())) view.loadUrl(MainActivity.OFFLINE + "#control");
            }

            @Override
            public void onReceivedHttpError(WebView view, WebResourceRequest req, WebResourceResponse res) {
                if (req.isForMainFrame()) setup();          // wrong or old code, or an EchoPad without Control for phones
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                Uri u = req.getUrl();
                String host = Uri.parse(address()).getHost();
                if ("file".equals(u.getScheme()) || u.getHost() != null && u.getHost().equals(host)) return false;
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, u));
                } catch (Exception ignored) {
                }
                return true;
            }
        });
        setContentView(web);
        load();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        String want = address(), now = web.getUrl();
        if (!want.equals(now)) load();                      // a new QR code; otherwise the page stays as it is
    }

    private void load() {
        String url = address();
        if (url.isEmpty()) setup(); else web.loadUrl(url);
    }

    /** No PC yet, or a refused code: EchoPad's first screen, which explains the QR code. */
    private void setup() {
        startActivity(new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        finish();
    }

    /** Control on the Echo Show if its code was scanned, otherwise on the PC. */
    private String address() {
        String hub = prefs.getString("control", "");
        return MainActivity.valid(hub) ? hub : control(prefs.getString("url", ""));
    }

    /** http://PC:8765/?k=code -> http://PC:8765/control?k=code ("" if it isn't an EchoPad address) */
    static String control(String url) {
        return MainActivity.valid(url) ? Uri.parse(url).buildUpon().path("/control").build().toString() : "";
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        // Back closes the full-screen panel first, then leaves the app
        web.evaluateJavascript("document.body.classList.contains('full') ? (document.getElementById('fullclose').click(), 1) : 0",
                r -> { if (!"1".equals(r)) finish(); });
    }

    @Override
    protected void onPause() {
        super.onPause();
        web.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        web.onResume();
    }

    @Override
    protected void onDestroy() {
        web.destroy();
        super.onDestroy();
    }

    /** For the "not answering" page only. */
    class Bridge {
        @JavascriptInterface
        public void retry() { runOnUiThread(ControlActivity.this::load); }

        @JavascriptInterface
        public void forget() {
            runOnUiThread(() -> {
                prefs.edit().remove("url").remove("control").apply();
                setup();
            });
        }
    }
}
