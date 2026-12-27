package com.musewake;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;

public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (!Intent.ACTION_BOOT_COMPLETED.equals(intent.getAction())) return;
        SharedPreferences prefs = context.getSharedPreferences(
                MainActivity.PREFS, Context.MODE_PRIVATE);
        boolean autostart = prefs.getBoolean(MainActivity.PREF_AUTOSTART, false);
        boolean enabled = prefs.getBoolean(MainActivity.PREF_ENABLED, false);
        if (!autostart || !enabled || !ModelStore.isReady(context)) return;
        Intent service = new Intent(context, WakeService.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            context.startForegroundService(service);
        } else {
            context.startService(service);
        }
    }
}
