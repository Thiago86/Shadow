package com.sekironative.port;

import android.content.Context;
import android.content.pm.PackageManager;
import android.os.Build;
import android.provider.Settings;
import android.util.Log;

import java.util.Locale;

/** What the log says about the phone, and the app this one replaces. */
final class Phone {
    private static final String[] MODES = {"POWER_PERFORMANCE_MODE_OPEN", "POWER_SAVE_MODE_OPEN", "power_mode",
            "speed_mode"};

    private static boolean xiaomi() {
        String maker = (Build.MANUFACTURER + " " + Build.BRAND).toLowerCase(Locale.ROOT);
        return maker.contains("xiaomi") || maker.contains("redmi") || maker.contains("poco");
    }

    /** The app under its name up to v0.42. It would go on with the old code next to this one. */
    static final String OLD_APP = "com.sekironative.port";

    static boolean hasOldApp(Context context) {
        try {
            context.getPackageManager().getPackageInfo(OLD_APP, 0);
            return !context.getPackageName().equals(OLD_APP);
        } catch (PackageManager.NameNotFoundException e) {
            return false;
        }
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
        if (hasOldApp(context)) text.append(", old app still installed");
        Log.i("SekiroNative", text.toString());
    }
}
