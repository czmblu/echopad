package io.github.czmblu.echopad;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Handler;
import android.provider.Settings;
import android.util.Log;

/** Finestra invisibile che dura un attimo: da Android 11 un servizio puo' usare la telecamera
 *  solo se e' stato avviato mentre l'app aveva una finestra aperta. */
public class WakeActivity extends Activity {
    static void launch(Context c) {
        if (!Settings.canDrawOverlays(c)) { Log.w(SecurityService.TAG, "missing 'display over other apps'"); return; }
        c.startActivity(new Intent(c, WakeActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_NO_ANIMATION));
    }

    @Override protected void onResume() {
        super.onResume();
        SecurityService.start(this);
        new Handler(getMainLooper()).postDelayed(() -> { finishAndRemoveTask(); noAnimation(); }, 400);
    }

    @SuppressWarnings("deprecation")
    private void noAnimation() {
        if (Build.VERSION.SDK_INT >= 34) overrideActivityTransition(OVERRIDE_TRANSITION_CLOSE, 0, 0);
        else overridePendingTransition(0, 0);
    }
}
