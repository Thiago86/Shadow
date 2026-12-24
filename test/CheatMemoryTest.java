import com.sekironative.port.CheatMemory;
import java.io.*;

/** Runs on a PC: a sparse file stands in for the game's memory. */
public class CheatMemoryTest {
    static final long BASE = 0x140000000L, FLAGS = BASE + 0x3D7A366L;
    static RandomAccessFile f;

    static void put(long at, long v, int n) throws IOException {
        f.seek(at);
        for (int i = 0; i < n; i++) f.write((int) (v >>> (8 * i)) & 0xFF);
    }

    static int get(long at) throws IOException {
        f.seek(at);
        return f.read();
    }

    static void check(boolean ok, String what) {
        if (!ok) throw new AssertionError(what);
    }

    public static void main(String[] args) throws IOException {
        File mem = File.createTempFile("mem", null), maps = File.createTempFile("maps", null);
        mem.deleteOnExit();
        maps.deleteOnExit();
        f = new RandomAccessFile(mem, "rw");
        f.setLength(BASE + 0x4000000L);
        try (Writer w = new FileWriter(maps)) {
            w.write("1000-2000 r--p 0 0:0 0\n200000000-200001000 rw-p 0 0:0 0\n");
        }
        CheatMemory m = new CheatMemory(mem.getPath(), maps.getPath());
        boolean[] on = new boolean[CheatMemory.NAMES.length];
        check(m.apply(on) != null, "no image yet");

        // Image placed away from the preferred base, so the maps scan is exercised.
        long base = 0x200000000L;
        f.setLength(base + 0x4000000L);
        put(base, 0x5A4D, 2);
        put(base + 0x3C, 0x100, 4);
        put(base + 0x100, 0x4550, 4);
        put(base + 0x150, 0x3F50000, 4);
        check(m.locate() && m.base() == base, "image found");

        for (int i = 0; i < on.length; i++) on[i] = true;
        check(m.apply(on) != null, "no character loaded");
        long flags = base + 0x3D7A366L;
        for (int i = 0; i < 6; i++) check(get(flags + i) == 1, "flag " + i);

        put(base + 0x3D7A1E0L, 0x10000, 8);
        put(0x10000 + 0x88, 0x20000, 8);
        put(0x20000 + 0x1FF8, 0x30000, 8);
        put(0x30000 + 0x18, 0x40000, 8);
        put(0x40228, 0x04, 1);
        check(m.apply(on) == null, "all applied");
        check(get(0x40228) == 0x1C, "player bits set, others kept");

        check(m.apply(new boolean[on.length]) == null, "switch off");
        check(get(0x40228) == 0x04, "player bits cleared");
        for (int i = 0; i < 6; i++) check(get(flags + i) == 0, "flag cleared " + i);

        put(flags, 0x7F, 1);
        boolean[] one = new boolean[on.length];
        one[1] = true;
        check(m.apply(one) != null && get(flags) == 0x7F, "unexpected value is not overwritten");
        System.out.println("OK");
    }
}
