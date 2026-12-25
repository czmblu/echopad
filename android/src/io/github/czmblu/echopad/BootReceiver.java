package io.github.czmblu.echopad;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** After a restart or an app update: the Security tab picks up where it was, alarm and lock included. */
public class BootReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context c, Intent i) {
        if (SecurityService.enabled(c)) WakeActivity.launch(c);
    }
}
