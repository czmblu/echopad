package io.github.czmblu.echopad;

import android.content.Context;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * The keypad over everything (12/12/2026): it locks EchoPad while the alarm is on, and it is also where the password is
 * chosen. It is a window of its own, above every app, and not part of the page: it works with the PC off and survives
 * the page reloading. All calls on the main thread.
 */
final class LockScreen {
    interface Host {
        String title();                 // big line
        String info();                  // small line under it
        /** A full password was typed. null = fine (the caller closes the screen), otherwise what to say. */
        String enter(String password);
        void cancel();
    }

    private static final int BLUE = 0xFF7B8CFF, TEXT = 0xFFE8EEF5, DIM = 0xFF93A1B0, KEY = 0xFF1B222D, BG = 0xFF070A0E;

    private final Context c;
    private final WindowManager wm;
    private final Handler h = new Handler(Looper.getMainLooper());
    private final boolean cancellable;
    private final Host host;
    private Root root;
    private TextView title, info, dots, error;
    private String typed = "";

    LockScreen(Context c, boolean cancellable, Host host) {
        this.c = c; this.cancellable = cancellable; this.host = host;
        wm = c.getSystemService(WindowManager.class);
    }

    boolean shown() { return root != null; }

    @SuppressWarnings("deprecation")
    void show() {
        if (root != null) return;
        Root r = build();
        WindowManager.LayoutParams p = new WindowManager.LayoutParams(-1, -1, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS
                        | WindowManager.LayoutParams.FLAG_FULLSCREEN | WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON, PixelFormat.OPAQUE);
        p.screenOrientation = ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE;
        p.setTitle("EchoPad lock");
        if (Build.VERSION.SDK_INT >= 28) p.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        wm.addView(r, p);
        root = r;
        refresh();
    }

    void hide() {
        if (root == null) return;
        h.removeCallbacksAndMessages(null);
        try { wm.removeView(root); } catch (IllegalArgumentException ignored) {}
        root = null;
    }

    /** Only rewrites what changed: a still screen costs nothing. */
    void refresh() {
        if (root == null) return;
        put(title, host.title());
        put(info, host.info());
    }

    void clear(String message) { typed = ""; dots(); put(error, message); }

    private static void put(TextView t, String s) { if (!s.contentEquals(t.getText())) t.setText(s); }

    private void dots() {
        StringBuilder b = new StringBuilder();
        for (int i = 0; i < typed.length(); i++) b.append("●");
        put(dots, b.length() == 0 ? "– – – –" : b.toString());
        dots.setTextColor(typed.isEmpty() ? 0xFF3A4656 : TEXT);
    }

    private void key(String k) {
        if (k.equals("⌫")) { if (typed.isEmpty() && cancellable) { host.cancel(); return; } typed = typed.isEmpty() ? "" : typed.substring(0, typed.length() - 1); }
        else if (k.equals("OK")) {
            if (typed.length() < Lock.MIN) { put(error, "At least " + Lock.MIN + " digits"); return; }
            String p = typed, e = host.enter(p);
            if (root != null) clear(e == null ? "" : e);
            refreshSoon();
            return;
        } else if (typed.length() < Lock.MAX) typed += k;
        put(error, "");
        dots();
    }

    private void refreshSoon() { h.post(this::refresh); }

    // ---------------------------------------------------------------- views

    private int px(float dp) { return Math.round(dp * c.getResources().getDisplayMetrics().density); }

    private TextView text(float dp, int color, boolean bold) {
        TextView t = new TextView(c);
        t.setTextSize(TypedValue.COMPLEX_UNIT_DIP, dp);
        t.setTextColor(color);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }

    private static GradientDrawable box(int color, int radius) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color); g.setCornerRadius(radius);
        return g;
    }

    private Root build() {
        Root r = new Root(c);
        r.setBackgroundColor(BG);
        LinearLayout row = new LinearLayout(c);
        row.setGravity(Gravity.CENTER);
        LinearLayout left = new LinearLayout(c);
        left.setOrientation(LinearLayout.VERTICAL);
        left.setPadding(0, 0, px(26), 0);
        TextView name = text(13, BLUE, true); name.setText("ECHOPAD SECURITY"); name.setLetterSpacing(.18f);
        title = text(34, TEXT, true); title.setPadding(0, px(6), 0, px(4));
        info = text(16, DIM, false); info.setMinLines(2);
        dots = text(30, TEXT, false); dots.setPadding(0, px(18), 0, px(4));
        error = text(15, 0xFFFF8A80, false); error.setMinLines(2);
        for (TextView t : new TextView[]{name, title, info, dots, error}) left.addView(t, new LinearLayout.LayoutParams(-1, -2));
        row.addView(left, new LinearLayout.LayoutParams(px(330), -2));
        LinearLayout pad = new LinearLayout(c);
        pad.setOrientation(LinearLayout.VERTICAL);
        String[][] keys = {{"1", "2", "3"}, {"4", "5", "6"}, {"7", "8", "9"}, {"⌫", "0", "OK"}};
        for (String[] line : keys) {
            LinearLayout l = new LinearLayout(c);
            l.setBaselineAligned(false);
            for (String k : line) {
                TextView b = text(k.equals("OK") ? 22 : 28, k.equals("OK") ? 0xFF080C1C : TEXT, false);
                b.setText(k); b.setGravity(Gravity.CENTER);
                int color = k.equals("OK") ? BLUE : KEY;
                b.setBackground(box(color, px(14)));
                b.setOnTouchListener((v, e) -> {
                    int a = e.getActionMasked();
                    if (a == MotionEvent.ACTION_DOWN) { v.setAlpha(.55f); key(k); }
                    else if (a == MotionEvent.ACTION_UP || a == MotionEvent.ACTION_CANCEL) v.setAlpha(1);
                    return true;
                });
                LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(px(92), px(72));
                lp.setMargins(px(5), px(5), px(5), px(5));
                l.addView(b, lp);
            }
            pad.addView(l);
        }
        row.addView(pad);
        r.addView(row, new FrameLayout.LayoutParams(-1, -1));
        if (cancellable) {
            TextView x = text(17, DIM, false);
            x.setText("Cancel"); x.setPadding(px(22), px(16), px(22), px(16));
            x.setOnClickListener(v -> host.cancel());
            r.addView(x, new FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.START));
        }
        typed = "";
        dots();
        return r;
    }

    /** Takes every touch and key. Where Android allows it (up to 11) it also closes the notification shade, the recent
     *  apps and the power menu as soon as they open. */
    private final class Root extends FrameLayout {
        Root(Context c) { super(c); setClickable(true); setFocusable(true); setFocusableInTouchMode(true); bars(); }

        @SuppressWarnings("deprecation")
        private void bars() {
            setSystemUiVisibility(SYSTEM_UI_FLAG_IMMERSIVE_STICKY | SYSTEM_UI_FLAG_FULLSCREEN | SYSTEM_UI_FLAG_HIDE_NAVIGATION
                    | SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | SYSTEM_UI_FLAG_LAYOUT_STABLE);
        }

        @Override public boolean dispatchKeyEvent(KeyEvent e) {
            if (e.getAction() == KeyEvent.ACTION_DOWN) {
                int k = e.getKeyCode();
                if (k >= KeyEvent.KEYCODE_0 && k <= KeyEvent.KEYCODE_9) key(String.valueOf(k - KeyEvent.KEYCODE_0));
                else if (k == KeyEvent.KEYCODE_DEL) key("⌫");
                else if (k == KeyEvent.KEYCODE_ENTER) key("OK");
                else if (k == KeyEvent.KEYCODE_BACK && cancellable) host.cancel();
            }
            return true;
        }

        @Override public void onWindowFocusChanged(boolean focus) {
            super.onWindowFocusChanged(focus);
            if (focus) { bars(); return; }
            if (!cancellable) closeDialogs(6);
        }

        @SuppressWarnings({"deprecation", "MissingPermission"})
        private void closeDialogs(int times) {
            if (root == null || hasWindowFocus() || Build.VERSION.SDK_INT >= 31) return;
            try { c.sendBroadcast(new Intent(Intent.ACTION_CLOSE_SYSTEM_DIALOGS)); } catch (SecurityException ignored) { return; }
            if (times > 0) h.postDelayed(() -> closeDialogs(times - 1), 250);
        }
    }
}
