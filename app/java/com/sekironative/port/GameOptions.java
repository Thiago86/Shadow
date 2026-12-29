package com.sekironative.port;

import android.util.Log;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.Charset;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** The PC game's own graphics options, in the GraphicsConfig.xml it keeps next to the saves. */
final class GameOptions {
    private static final String FILE =
            "/storage/emulated/0/Sekiro/Userdata/Users/Player/AppData/Roaming/Sekiro/GraphicsConfig.xml";
    /** As in the file the engine writes when there is none. */
    private static final String[][] LOWEST = {{"QualitySetting", "LOW"}, {"TextureQuality", "LOW"},
            {"Antialiasing", "OFF"}, {"SSAO", "DISABLE"}, {"DepthOfField", "DISABLE"}, {"MotionBlur", "DISABLE"},
            {"ShadowQuality", "LOW"}, {"LightingQuality", "LOW"}, {"EffectsQuality", "LOW"},
            {"ReflectionQuality", "DISABLE"}, {"WaterSurfaceQuality", "DISABLE"}, {"ShadeQuality", "LOW"},
            {"LodQuality", "LOW"}, {"VolumetricEffectQuality", "LOW"}};

    private GameOptions() {
    }

    /** Sets them all to the lowest. Without a file, or with an unknown one, nothing changes. */
    static void lowest() {
        File file = new File(FILE);
        if (!file.exists()) return;
        try {
            byte[] bytes = new byte[(int) file.length()];
            try (FileInputStream in = new FileInputStream(file)) {
                int got = 0;
                for (int n; got < bytes.length && (n = in.read(bytes, got, bytes.length - got)) > 0;) got += n;
                if (got < bytes.length) return;
            }
            Charset charset = charset(bytes);
            String text = new String(bytes, charset);
            StringBuilder changed = new StringBuilder();
            String better = lowered(text, changed);
            Log.i("SekiroNative", "game options: " + (changed.length() == 0 ? "already the lowest" : changed.toString()));
            if (better.equals(text)) return;
            try (FileOutputStream out = new FileOutputStream(file)) {
                out.write(better.getBytes(charset));
            }
        } catch (IOException e) {
            Log.w("SekiroNative", "game options: not changed", e);
        }
    }

    /** A byte order mark stays in the text as its first character. */
    static Charset charset(byte[] bytes) {
        if (bytes.length > 3 && (bytes[0] == (byte) 0xff && bytes[1] == (byte) 0xfe || bytes[0] != 0 && bytes[1] == 0))
            return Charset.forName("UTF-16LE");
        if (bytes.length > 3 && (bytes[0] == (byte) 0xfe && bytes[1] == (byte) 0xff || bytes[0] == 0 && bytes[1] != 0))
            return Charset.forName("UTF-16BE");
        return Charset.forName("ISO-8859-1");       // any other: every byte comes back as it was
    }

    static String lowered(String text, StringBuilder changed) {
        for (String[] option : LOWEST) {
            Matcher m = Pattern.compile("(<" + option[0] + ">)([^<]*)(</" + option[0] + ">)").matcher(text);
            if (!m.find() || m.group(2).equals(option[1])) continue;
            changed.append(option[0]).append(' ').append(m.group(2)).append(" -> ").append(option[1]).append(", ");
            text = text.substring(0, m.start(2)) + option[1] + text.substring(m.end(2));
        }
        return text;
    }
}
