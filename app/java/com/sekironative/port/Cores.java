package com.sekironative.port;

import android.content.Context;
import android.content.SharedPreferences;

import java.io.File;
import java.util.Arrays;

/**
 * Which cores the game's threads use, on phones with three or more equally fast ones. What is best
 * depends on how the phone's system hands out its cores. So the first time the game is played this
 * tries the PLANS in turn, for a few seconds each, and keeps the one that draws the most frames.
 * Rounds are saved, so closing the game in the middle does not start it over.
 */
final class Cores {
    static final String[] PLANS = {"all cores for all", "one for the main thread alone",
            "drawing and jobs on the fast ones", "both"};
    private static final String WAKER = "Waker";
    private static final int MOMENT = 2000, SETTLE = 300, ROUNDS = 6;
    private static final String KEPT = "cores_plan_2", TRIED = "cores_rounds_2";

    private final SharedPreferences prefs;
    private final double[][] rates = new double[PLANS.length][ROUNDS];
    private final double[] round = new double[PLANS.length];
    private int plan, rounds, turn;
    private boolean started, done;

    Cores(Context context) {
        prefs = context.getSharedPreferences("fixes", Context.MODE_PRIVATE);
    }

    /** Wakes threads for the game's main thread, and never returns (native/perf/helper.h). */
    private static native void wakeForMain();

    private static native int rate();

    private static native long which(boolean all);

    private static native void place(int[] threads, long cores);

    private static native void placeLater(long render, long others);

    /** Waits so long, and tries the plans in the meantime when the game is being played. */
    void during(int ms, int main, boolean playing) throws InterruptedException {
        if (!started && main != 0) start(main);
        if (!started || done || !playing) {
            turn = 0;                           // a round with a pause in it says nothing
            Thread.sleep(ms);
            return;
        }
        for (; ms > 0; ms -= MOMENT) {
            if (done) {
                Thread.sleep(ms);
                return;
            }
            // each round starts with another plan, so a change of scene favours none of them
            use((rounds + turn) % PLANS.length, main);
            Thread.sleep(SETTLE);
            rate();
            Thread.sleep(MOMENT - SETTLE);
            round[plan] = rate();
            if (++turn == PLANS.length) finishRound(main);
        }
    }

    private void start(int main) {
        started = true;
        done = which(false) == 0;               // the usual one or two fast cores: nothing to try
        int kept = prefs.getInt(KEPT, -1);
        if (done) return;
        final long slow = which(true) & ~which(false);
        Thread waker = new Thread(WAKER) {
            @Override
            public void run() {
                android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_URGENT_DISPLAY);
                if (slow != 0) place(new int[] {android.os.Process.myTid()}, slow);
                wakeForMain();
            }
        };
        waker.setDaemon(true);
        waker.start();
        if (kept < 0 || kept >= PLANS.length) {
            for (String line : prefs.getString(TRIED, "").split(";")) {
                String[] numbers = line.split(",");
                if (numbers.length != PLANS.length || rounds == ROUNDS - 1) continue;
                for (int i = 0; i < PLANS.length; i++) rates[i][rounds] = Double.parseDouble(numbers[i]);
                rounds++;
            }
            return;
        }
        done = true;
        use(kept, main);
        PerfLog.log("cores: " + PLANS[kept] + ", as tried before");
    }

    private void finishRound(int main) {
        turn = 0;
        double sum = 0;
        for (double rate : round) {
            if (rate <= 0) return;              // loading
            sum += rate;
        }
        StringBuilder line = new StringBuilder(), fps = new StringBuilder("cores: round " + (rounds + 1) + ":");
        for (int i = 0; i < PLANS.length; i++) {
            rates[i][rounds] = round[i] * PLANS.length / sum;
            line.append(i > 0 ? "," : "").append(rates[i][rounds]);
            fps.append(' ').append(Math.round(round[i] / 100) / 10.0);
        }
        PerfLog.log(fps.append(" frames/s").toString());
        if (++rounds < ROUNDS) {
            prefs.edit().putString(TRIED, prefs.getString(TRIED, "") + line + ";").apply();
            return;
        }
        done = true;
        int best = 0;
        double[] share = new double[PLANS.length];
        StringBuilder text = new StringBuilder("cores: frame rate against the average:");
        for (int i = 0; i < PLANS.length; i++) {
            Arrays.sort(rates[i]);
            share[i] = (rates[i][ROUNDS / 2 - 1] + rates[i][ROUNDS / 2]) / 2;
            if (share[i] > share[best] + 0.02) best = i;
            text.append(' ').append(PLANS[i]).append(' ').append(Math.round(share[i] * 1000) / 10.0).append("%,");
        }
        use(best, main);
        prefs.edit().putInt(KEPT, best).apply();
        PerfLog.log(text.append(" now ").append(PLANS[best]).toString());
    }

    private void use(int next, int main) {
        plan = next;
        long fast = which(false), all = which(true), own = Long.highestOneBit(fast);
        boolean alone = next == 1 || next == 3, near = next >= 2;
        long rest = alone ? all & ~own : all, render = fast & rest;
        String[] ids = new File("/proc/self/task").list();
        if (ids == null) return;
        int[] working = new int[ids.length], presenting = new int[ids.length], others = new int[ids.length];
        int w = 0, p = 0, o = 0;
        for (String text : ids) {
            int id = Integer.parseInt(text);
            String name = PerfLog.line("/proc/self/task/" + text + "/comm");
            if (id == main || name.equals(WAKER)) continue;
            if (name.startsWith("GXWorker") || name.startsWith("FD4JobWorker")) working[w++] = id;
            else if (name.startsWith("GXRender")) presenting[p++] = id;
            else others[o++] = id;
        }
        placeLater(render, rest);
        place(new int[] {main}, alone ? own : fast);
        place(Arrays.copyOf(working, w), near ? render : rest);
        place(Arrays.copyOf(presenting, p), render);
        place(Arrays.copyOf(others, o), rest);
    }
}
