package com.sekironative.port;

import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.os.Process;
import android.util.Log;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.io.IOException;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Map;

/**
 * Every 10 seconds, writes to the log how hot the phone is, the clock its cores run at and may
 * run at, the threads that use the most CPU, the frame rate, what the game's main thread does with
 * its time, and the memory. During play it also samples, for 10 of every 40 seconds, which
 * functions the threads are in (native/perf). It has its own low priority thread, so the game's
 * threads never wait for these reads. In between, Cores finds the best cores for the threads.
 */
final class PerfLog extends Thread {
    private static final int SECONDS = 10, SHOWN = 10;
    /** Samples are taken for one interval in this many, and this often at most. */
    private static final int PROFILE_EVERY = 4, PROFILES = 10;
    private static final boolean NATIVE = load();

    private final Context context;
    private final Cores cores;
    private Map<String, Long> before = new HashMap<>();
    private long[] mainBefore;
    private int interval, sinceProfile = PROFILE_EVERY, profiles;
    private boolean watching, playing, pagesShown;

    PerfLog(Context context) {
        super("PerfLog");
        this.context = context;
        cores = new Cores(context);
        setDaemon(true);
    }

    private static native int mainThread();

    private static native void counts(int seconds);

    private static native void watch(int[] threads, int[] groups);

    private static native void report();

    private static boolean load() {
        try {
            System.loadLibrary("snperf");
            return true;
        } catch (UnsatisfiedLinkError e) {
            Log.w("SekiroNative", "perf: no profiler", e);
            return false;
        }
    }

    @Override
    public void run() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_BACKGROUND);
        try {
            while (true) {
                cores.during(SECONDS * 1000, NATIVE ? mainThread() : 0, playing);
                try {
                    interval();
                } catch (RuntimeException e) {
                    Log.w("SekiroNative", "perf: skipped", e);
                }
            }
        } catch (InterruptedException e) {
            if (watching) report();             // the activity is closing
        }
    }

    private void interval() {
        interval++;
        if (watching) report();
        watching = false;
        String[] ids = new File("/proc/self/task").list();
        if (ids == null) return;
        long[] used = usage(ids);
        log(heat() + " | " + clocks() + " | cpu ms/s: " + busiest(ids, used));
        int main = NATIVE ? mainThread() : 0;
        if (main != 0) {
            log(mainThreadTimes(main));
            counts(SECONDS);
        }
        log(memory());
        if (main == 0) return;
        if (!pagesShown && interval >= 3) {
            pagesShown = true;
            log("large pages " + field("/proc/self/smaps_rollup", "AnonHugePages:") / 1024 + " MB");
        }
        profile(ids, used, main);
    }

    static void log(String text) {
        Log.i("SekiroNative", "perf: " + text);
    }

    /** Starts watching the threads for the next interval, when the game is drawing. */
    private void profile(String[] ids, long[] used, int main) {
        sinceProfile++;
        int[] threads = new int[64], groups = new int[64];
        int count = 0;
        long drawing = 0;
        for (int i = 0; i < ids.length && count < threads.length; i++) {
            if (used[i] < 15) continue;
            String name = line("/proc/self/task/" + ids[i] + "/comm");
            int id = Integer.parseInt(ids[i]);
            boolean draws = name.startsWith("GXWorker");
            if (draws) drawing += used[i];
            threads[count] = id;
            groups[count++] = id == main ? 0 : draws ? 1 : name.startsWith("MOMain") ? 2 : 3;
        }
        playing = drawing >= 150;
        if (!playing || sinceProfile < PROFILE_EVERY || profiles >= PROFILES) return;
        watch(Arrays.copyOf(threads, count), Arrays.copyOf(groups, count));
        watching = true;
        sinceProfile = 0;
        profiles++;
    }

    private String heat() {
        Intent battery = context.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        String text = "heat " + power("getCurrentThermalStatus") + " headroom " + power("getThermalHeadroom", 10);
        if (battery == null) return text;
        return text + " battery " + battery.getIntExtra("temperature", 0) / 10 + "C"
                + (battery.getIntExtra("plugged", 0) != 0 ? " charging" : "");
    }

    /** PowerManager methods newer than the SDK this is compiled with. */
    private Object power(String method, int... argument) {
        try {
            Object manager = context.getSystemService(Context.POWER_SERVICE);
            return argument.length == 0 ? manager.getClass().getMethod(method).invoke(manager)
                    : manager.getClass().getMethod(method, int.class).invoke(manager, argument[0]);
        } catch (Exception e) {
            return "?";
        }
    }

    /** "cpu0 1958/1958 of 1958 cpu7 2054/2054 of 2400": now / allowed, of what it was made for. */
    private static String clocks() {
        StringBuilder text = new StringBuilder();
        for (int core : new int[] {0, Runtime.getRuntime().availableProcessors() - 1}) {
            String dir = "/sys/devices/system/cpu/cpu" + core + "/cpufreq/";
            text.append(text.length() > 0 ? " " : "").append("cpu").append(core).append(' ')
                    .append(number(dir + "scaling_cur_freq") / 1000).append('/')
                    .append(number(dir + "scaling_max_freq") / 1000).append(" of ")
                    .append(number(dir + "cpuinfo_max_freq") / 1000);
        }
        long gpu = number("/sys/class/kgsl/kgsl-3d0/gpuclk"), most = number("/sys/class/kgsl/kgsl-3d0/max_gpuclk");
        if (gpu > 0) text.append(" gpu ").append(gpu / 1000000).append('/').append(most / 1000000);
        return text.append(" MHz").toString();
    }

    /** Processor time of each thread since the last call, in ms a second. */
    private long[] usage(String[] ids) {
        Map<String, Long> now = new HashMap<>();
        long[] used = new long[ids.length];
        for (int i = 0; i < ids.length; i++) {
            long total = number("/proc/self/task/" + ids[i] + "/schedstat");
            now.put(ids[i], total);
            Long last = before.get(ids[i]);
            used[i] = (last == null ? 0 : Math.max(0, total - last)) / 1000000 / SECONDS;
        }
        before = now;
        return used;
    }

    private static String busiest(String[] ids, long[] used) {
        long[] order = new long[ids.length];
        for (int i = 0; i < order.length; i++) order[i] = used[i] * 10000 + i;
        Arrays.sort(order);
        StringBuilder text = new StringBuilder();
        String app = line("/proc/self/comm");   // also what threads without a name of their own show
        for (int i = order.length - 1; i >= 0 && i >= order.length - SHOWN && order[i] >= 10000; i--) {
            String id = ids[(int) (order[i] % 10000)], name = line("/proc/self/task/" + id + "/comm");
            text.append(name).append(name.equals(app) ? "#" + id : "").append(' ').append(order[i] / 10000).append(", ");
        }
        return text.toString();
    }

    /** Running, ready but without a core, and waiting for something; and its page faults. */
    private String mainThreadTimes(int id) {
        String dir = "/proc/self/task/" + id;
        String[] times = line(dir + "/schedstat").split(" ");
        String stat = line(dir + "/stat");
        String[] fields = stat.substring(stat.lastIndexOf(')') + 1).trim().split(" ");
        if (times.length < 2 || fields.length < 10) return "main thread ?";
        long[] now = {Long.parseLong(times[0]) / 1000000, Long.parseLong(times[1]) / 1000000,
                Long.parseLong(fields[7]), Long.parseLong(fields[9])};
        long[] last = mainBefore;
        mainBefore = now;
        if (last == null) return "main thread seen";
        long running = (now[0] - last[0]) / SECONDS, ready = (now[1] - last[1]) / SECONDS;
        return "main thread ms/s: " + running + " running, " + ready + " ready without a core, "
                + (1000 - running - ready) + " waiting | page faults/s " + (now[2] - last[2]) / SECONDS
                + ", from storage or swap " + (now[3] - last[3]) / SECONDS;
    }

    private static String memory() {
        String own = "/proc/self/status", phone = "/proc/meminfo";
        return "memory MB: game " + field(own, "RssAnon:") / 1024 + " + files " + field(own, "RssFile:") / 1024
                + ", swapped out " + field(own, "VmSwap:") / 1024 + " | phone free "
                + field(phone, "MemAvailable:") / 1024 + " of " + field(phone, "MemTotal:") / 1024
                + ", swap free " + field(phone, "SwapFree:") / 1024;
    }

    /** A number from a file of "name: number unit" lines. */
    private static long field(String path, String name) {
        try (BufferedReader in = new BufferedReader(new FileReader(path))) {
            for (String line; (line = in.readLine()) != null; ) {
                if (line.startsWith(name)) return Long.parseLong(line.substring(name.length()).trim().split(" ")[0]);
            }
        } catch (IOException | NumberFormatException e) {
            // not readable here
        }
        return 0;
    }

    private static long number(String path) {
        try {
            return Long.parseLong(line(path).split(" ")[0]);
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    static String line(String path) {
        try (BufferedReader in = new BufferedReader(new FileReader(path))) {
            String line = in.readLine();
            return line == null ? "" : line;
        } catch (IOException e) {
            return "";
        }
    }
}
