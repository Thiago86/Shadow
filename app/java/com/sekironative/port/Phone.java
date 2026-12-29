package com.sekironative.port;

import android.content.Context;
import android.content.pm.PackageManager;
import android.os.Build;
import android.provider.Settings;
import android.util.Log;

import java.util.Locale;

/**
 * Xiaomi, Redmi and POCO phones. Their system decides by an app's internal name how fast the
 * processor may run for it, and an app cannot change its own. So there is a second APK for them,
 * the same but for the name, which is that of a benchmark app (scripts/build.py --xiaomi).
 */
final class Phone {
    private static final String[] MODES = {"POWER_PERFORMANCE_MODE_OPEN", "POWER_SAVE_MODE_OPEN", "power_mode",
            "speed_mode"};

    static boolean xiaomi() {
        String maker = (Build.MANUFACTURER + " " + Build.BRAND).toLowerCase(Locale.ROOT);
        return maker.contains("xiaomi") || maker.contains("redmi") || maker.contains("poco");
    }

    /** Whether the other APK is the one for this phone. */
    static boolean otherApk(Context context) {
        return xiaomi() && context.getPackageName().equals("com.sekironative.port");
    }

    static void log(Context context) {
        String version = "?";
        try {
            version = context.getPackageManager().getPackageInfo(context.getPackageName(), 0).versionName;
        } catch (PackageManager.NameNotFoundException e) {
            // cannot happen: it is this app
        }
        StringBuilder text = new StringBuilder("phone: " + Build.MANUFACTURER + ' ' + Build.MODEL + ", Android "
                + Build.VERSION.RELEASE + ", app " + context.getPackageName() + ' ' + version);
        for (String mode : xiaomi() ? MODES : new String[0]) {
            try {
                String value = Settings.System.getString(context.getContentResolver(), mode);
                if (value != null) text.append(", ").append(mode).append(' ').append(value);
            } catch (RuntimeException e) {
                // not for apps on this version
            }
        }
        Log.i("SekiroNative", text.toString());
    }
}
