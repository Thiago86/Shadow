package com.sekironative.port;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

/** Packs the engine's shader dump into one file the user can attach. */
final class ShaderZip {
    /** Returns how many shaders went into the zip; 0 leaves an older zip alone. */
    static synchronized int pack(File folder, File zip) throws IOException {
        File[] files = folder.listFiles();
        if (files == null || files.length == 0) return 0;
        zip.getParentFile().mkdirs();
        File part = new File(zip.getPath() + ".tmp");
        byte[] buffer = new byte[65536];
        int count = 0;
        try (ZipOutputStream out = new ZipOutputStream(new FileOutputStream(part))) {
            for (File file : files) {
                if (!file.isFile()) continue;
                out.putNextEntry(new ZipEntry(file.getName()));
                try (FileInputStream in = new FileInputStream(file)) {
                    for (int n; (n = in.read(buffer)) > 0; ) out.write(buffer, 0, n);
                }
                out.closeEntry();
                count++;
            }
        }
        zip.delete();
        if (!part.renameTo(zip)) throw new IOException("nao renomeou " + part);
        return count;
    }
}
