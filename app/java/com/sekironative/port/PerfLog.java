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
 * run at, and the threads that use the most CPU. It has its own low priority thread, so the
 * game's threads never wait for these reads.
 */
final class PerfLog extends Thread {
    private static final int SECONDS = 10, SHOWN = 10;
    private final Context context;
    private Map<String, Long> before = new HashMap<>();

    PerfLog(Context context) {
        super("PerfLog");
        this.context = context;
        setDaemon(true);
    }

    @Override
    public void run() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_BACKGROUND);
        try {
            while (true) {
                sleep(SECONDS * 1000);
                Log.i("SekiroNative", "perf: " + heat() + " | " + clocks() + " | cpu ms/s: " + threads());
            }
        } catch (InterruptedException e) {
            // the activity is closing
        }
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

    /** "cpu0 2745/3532 cpu6 2566/4473": now / allowed, in MHz, for the two kinds of cores. */
    private static String clocks() {
        StringBuilder text = new StringBuilder();
        for (int core : new int[] {0, Runtime.getRuntime().availableProcessors() - 1}) {
            String dir = "/sys/devices/system/cpu/cpu" + core + "/cpufreq/scaling_";
            text.append(text.length() > 0 ? " " : "").append("cpu").append(core).append(' ')
                    .append(number(dir + "cur_freq") / 1000).append('/').append(number(dir + "max_freq") / 1000);
        }
        return text.append(" MHz").toString();
    }

    private String threads() {
        String[] ids = new File("/proc/self/task").list();
        if (ids == null) return "?";
        Map<String, Long> now = new HashMap<>();
        long[] used = new long[ids.length];
        for (int i = 0; i < ids.length; i++) {
            long total = number("/proc/self/task/" + ids[i] + "/schedstat");
            now.put(ids[i], total);
            Long last = before.get(ids[i]);
            used[i] = (last == null ? 0 : Math.max(0, total - last)) / 1000000 / SECONDS * 10000 + i;
        }
        before = now;
        Arrays.sort(used);
        StringBuilder text = new StringBuilder();
        for (int i = used.length - 1; i >= 0 && i >= used.length - SHOWN && used[i] >= 10000; i--) {
            text.append(line("/proc/self/task/" + ids[(int) (used[i] % 10000)] + "/comm"))
                    .append(' ').append(used[i] / 10000).append(", ");
        }
        return text.toString();
    }

    private static long number(String path) {
        try {
            return Long.parseLong(line(path).split(" ")[0]);
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    private static String line(String path) {
        try (BufferedReader in = new BufferedReader(new FileReader(path))) {
            String line = in.readLine();
            return line == null ? "" : line;
        } catch (IOException e) {
            return "";
        }
    }
}
