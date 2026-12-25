package com.sekironative.port;

import android.content.Context;
import android.util.Log;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;

/** Puts the fixed light shader (assets/fix/light.spv) into the engine's shader cache. */
final class LightFix {
    private static final long HASH = 0x45442886081b3b94L;
    private static final int HEADER = 24, WORDS = 40, MAGIC = 0x07230203;

    static void apply(Context context) {
        try {
            File file = new File(context.getFilesDir(), "shader_cache.bin");
            if (!file.isFile()) {
                Log.i("SekiroNative", "light fix: no shader cache yet, open the game again after this run");
                return;
            }
            byte[] cache = read(new FileInputStream(file));
            byte[] shader = read(context.getAssets().open("fix/light.spv"));
            ByteArrayOutputStream out = new ByteArrayOutputStream(cache.length + shader.length);
            int done = 0, found = 0, at = 16;
            while (at + HEADER <= cache.length && cache[at] == 'S' && cache[at + 1] == 'N'
                    && cache[at + 2] == 'S' && cache[at + 3] == 'C') {
                int size = number(cache, at + 4), next = at + HEADER + size;
                if (size < 0 || next > cache.length || next < at) break;
                if (number(cache, at + 8) == (int) HASH && number(cache, at + 12) == (int) (HASH >>> 32)) {
                    found++;
                    int length = number(cache, at + WORDS) * 4, start = next - length;
                    if (length > 0 && start > at && number(cache, start) == MAGIC && length != shader.length) {
                        byte[] head = new byte[start - at];
                        System.arraycopy(cache, at, head, 0, head.length);
                        put(head, 4, head.length - HEADER + shader.length);
                        put(head, WORDS, shader.length / 4);
                        out.write(cache, done, at - done);
                        out.write(head);
                        out.write(shader);
                        done = next;
                    }
                }
                at = next;
            }
            if (done == 0) {
                Log.i("SekiroNative", "light fix: nothing to change, records found " + found);
                return;
            }
            out.write(cache, done, cache.length - done);
            File temp = new File(file.getPath() + ".new");
            try (FileOutputStream stream = new FileOutputStream(temp)) {
                out.writeTo(stream);
            }
            if (!temp.renameTo(file)) throw new IOException("rename failed");
            Log.i("SekiroNative", "light fix: applied");
        } catch (IOException e) {
            Log.w("SekiroNative", "light fix failed: " + e);
        }
    }

    private static int number(byte[] b, int at) {
        return (b[at] & 255) | (b[at + 1] & 255) << 8 | (b[at + 2] & 255) << 16 | b[at + 3] << 24;
    }

    private static void put(byte[] b, int at, int value) {
        for (int i = 0; i < 4; i++) b[at + i] = (byte) (value >>> (8 * i));
    }

    private static byte[] read(InputStream in) throws IOException {
        try (InputStream stream = in) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[1 << 16];
            for (int n; (n = stream.read(buffer)) > 0; ) out.write(buffer, 0, n);
            return out.toByteArray();
        }
    }
}
