package com.sekironative.port;

import java.io.BufferedReader;
import java.io.FileReader;
import java.io.IOException;
import java.io.RandomAccessFile;

/**
 * Reads and writes the game's data inside our own process.
 * The port keeps guest addresses equal to host addresses, so the PC pointers work as they are.
 * Addresses are for sekiro.exe 1.06 (68,005,144 bytes), taken from the open source tools
 * veeenu/sekiro-practice-tool and borgCode/SekiroTool.
 */
public final class CheatMemory {
    public static final String[] NAMES = {
        "Vida infinita", "Nao morrer", "Postura infinita", "Ataque mortal",
        "Itens infinitos", "Emblemas infinitos", "Ressurreicao infinita"
    };

    private static final long WORLD_CHR_MAN = 0x3D7A1E0L;
    private static final long DEBUG_FLAGS = 0x3D7A366L;
    private static final long MIN_IMAGE_SIZE = 0x3F43000L;
    private static final long PREFERRED_BASE = 0x140000000L;
    private static final int NO_DAMAGE = 1 << 3;
    private static final int NO_POSTURE = 1 << 4;
    /** Debug flag bytes (offsets from DEBUG_FLAGS) for each cheat. */
    private static final int[][] FLAGS = {{}, {0}, {}, {1, 2}, {3}, {4}, {5}};

    private final RandomAccessFile mem;
    private final String mapsPath;
    private final boolean[] applied = new boolean[NAMES.length];
    private long base;

    public CheatMemory(String memPath, String mapsPath) throws IOException {
        this.mem = new RandomAccessFile(memPath, "rw");
        this.mapsPath = mapsPath;
    }

    public long base() {
        return base;
    }

    /** Looks for the loaded sekiro.exe image. Returns false until the game has loaded it. */
    public boolean locate() {
        if (base != 0) return true;
        if (isImage(PREFERRED_BASE)) {
            base = PREFERRED_BASE;
            return true;
        }
        try (BufferedReader maps = new BufferedReader(new FileReader(mapsPath))) {
            String line;
            while ((line = maps.readLine()) != null) {
                String[] f = line.split("\\s+");
                if (f.length < 2 || f[1].charAt(0) != 'r' || line.endsWith("sekiro.exe")) continue;
                long start;
                try {
                    start = Long.parseLong(f[0].substring(0, f[0].indexOf('-')), 16);
                } catch (NumberFormatException e) {
                    continue;
                }
                if (isImage(start)) {
                    base = start;
                    return true;
                }
            }
        } catch (IOException e) {
            return false;
        }
        return false;
    }

    private boolean isImage(long at) {
        try {
            if ((read(at, 2)) != 0x5A4D) return false;            // "MZ"
            long pe = at + read(at + 0x3C, 4);
            if (pe - at > 0x1000 || read(pe, 4) != 0x4550) return false; // "PE"
            return read(pe + 0x50, 4) >= MIN_IMAGE_SIZE;          // SizeOfImage
        } catch (IOException e) {
            return false;
        }
    }

    private long read(long address, int bytes) throws IOException {
        byte[] b = new byte[bytes];
        mem.seek(address);
        mem.readFully(b);
        long v = 0;
        for (int i = bytes - 1; i >= 0; i--) v = (v << 8) | (b[i] & 0xFF);
        return v;
    }

    private void writeByte(long address, int value) throws IOException {
        mem.seek(address);
        mem.write(value);
    }

    /** Address of the player's flag word, or 0 while no character is loaded. */
    private long playerFlags() throws IOException {
        long p = read(base + WORLD_CHR_MAN, 8);
        long[] chain = {0x88, 0x1FF8, 0x18};
        for (long offset : chain) {
            if (p == 0) return 0;
            p = read(p + offset, 8);
        }
        return p == 0 ? 0 : p + 0x228;
    }

    /**
     * Keeps the chosen cheats on and switches off the ones just unchecked.
     * Returns null on success, or a short reason to write to the log.
     */
    public String apply(boolean[] wanted) {
        if (!locate()) return "jogo ainda nao carregado";
        String problem = null;
        for (int i = 0; i < NAMES.length; i++) {
            if (!wanted[i] && !applied[i]) continue;
            try {
                if (i == 0 || i == 2) {
                    long at = playerFlags();
                    if (at == 0) {
                        problem = "personagem ainda nao carregado";
                        if (!wanted[i]) applied[i] = false;
                        continue;
                    }
                    int bit = i == 0 ? NO_DAMAGE : NO_POSTURE;
                    int old = (int) read(at, 1);
                    writeByte(at, wanted[i] ? old | bit : old & ~bit);
                } else {
                    for (int offset : FLAGS[i]) {
                        long at = base + DEBUG_FLAGS + offset;
                        // A flag is 0 or 1. Anything else means this is another game version.
                        if (read(at, 1) > 1) throw new IOException("valor inesperado em " + Long.toHexString(at));
                        writeByte(at, wanted[i] ? 1 : 0);
                    }
                }
                applied[i] = wanted[i];
            } catch (IOException e) {
                problem = NAMES[i] + ": " + e.getMessage();
            }
        }
        return problem;
    }
}
