package com.sekironative.port;

import android.app.AlertDialog;
import android.app.NativeActivity;
import android.content.DialogInterface;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.os.Handler;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.PopupWindow;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.io.FileWriter;
import java.io.IOException;

/** The game activity plus a CHEATS button and a log file in Documents. */
public class GameActivity extends NativeActivity implements View.OnClickListener, Runnable {
    private static final String TAG = "SekiroCheats";
    private final boolean[] wanted = new boolean[CheatMemory.NAMES.length];
    private final Handler handler = new Handler();
    private CheatMemory memory;
    private PopupWindow popup;
    private String lastProblem;
    private PerfLog perfLog;

    @Override
    protected void onCreate(Bundle saved) {
        startLog();
        Phone.log(this);
        lightProfile();
        defaultFpsCap();
        dynamicLightsOff();
        testSwitches();
        LightFix.apply(this);
        super.onCreate(saved);
        try {
            memory = new CheatMemory("/proc/self/mem", "/proc/self/maps");
        } catch (IOException e) {
            Log.e(TAG, "sem acesso a memoria", e);
        }
        perfLog = new PerfLog(getApplicationContext());
        perfLog.start();
    }

    /**
     * Phones below the flagship range (no core reaching 2.8 GHz, such as the Snapdragon 7s Gen 2)
     * start at 30 FPS and 480 lines, with quarter-size textures, half the grass and no shadows.
     * Done once: a later choice is kept.
     */
    private void lightProfile() {
        SharedPreferences prefs = getSharedPreferences("fixes", MODE_PRIVATE);
        boolean first = !prefs.getBoolean("light_profile", false), second = !prefs.getBoolean("light_profile_2", false);
        if (!first && !second) return;
        int fastest = 0;
        for (int i = 0; i < 16; i++) {
            try (BufferedReader in = new BufferedReader(new FileReader(
                    "/sys/devices/system/cpu/cpu" + i + "/cpufreq/cpuinfo_max_freq"))) {
                fastest = Math.max(fastest, Integer.parseInt(in.readLine().trim()));
            } catch (IOException | NumberFormatException e) {
                // no such core, or not readable
            }
        }
        if (fastest == 0) return; // unknown phone: leave the usual settings
        if (fastest < 2800000) {
            String[][] settings = {{"fps_cap", "30"}, {"resolution_h", "480"}, {"texture_scale", "25"},
                    {"grass", "1"}, {"shadows", "0"}};
            String[][] later = {{"lod_scale", "60"}};               // since v0.44: simpler models from nearer
            for (String[] setting : first ? settings : later) {
                try (FileWriter out = new FileWriter(new File(getExternalFilesDir(null), setting[0]))) {
                    out.write(setting[1] + "\n");
                } catch (IOException e) {
                    Log.w(TAG, setting[0] + " nao gravado", e);
                    return;
                }
            }
        }
        Log.i(TAG, "processador ate " + fastest / 1000 + " MHz, perfil leve: " + (fastest < 2800000));
        prefs.edit().putBoolean(first ? "light_profile" : "light_profile_2", true).apply();
        if (first) lightProfile();
    }

    /** First run: 60 FPS, the PC game's own limit (the engine's default is 120). A later choice is kept. */
    private void defaultFpsCap() {
        File file = new File(getExternalFilesDir(null), "fps_cap");
        if (file.exists()) return;
        try (FileWriter out = new FileWriter(file)) {
            out.write("60\n");
        } catch (IOException e) {
            Log.w(TAG, "limite de FPS nao gravado", e);
        }
    }

    /**
     * DYNAMIC LIGHTS draws the blocky patches on Adreno 830, so it starts off.
     * Done once: turning it on again in EDIT, ENGINE OPTIONS is kept.
     */
    private void dynamicLightsOff() {
        SharedPreferences prefs = getSharedPreferences("fixes", MODE_PRIVATE);
        if (prefs.getBoolean("dynamic_lights_off", false)) return;
        File file = new File(getExternalFilesDir(null), "engine_flags");
        // the engine's format: one "address type" line for each option that is off
        StringBuilder off = new StringBuilder("10fe9 0\n");
        try {
            if (file.exists()) {
                try (BufferedReader in = new BufferedReader(new FileReader(file))) {
                    for (String line; (line = in.readLine()) != null; ) {
                        // 143b05310 is MAP EFFECTS, which v0.13 turned off by mistake
                        if (!line.equals("10fe9 0") && !line.equals("143b05310 0")) off.append(line).append('\n');
                    }
                }
            }
            try (FileWriter out = new FileWriter(file)) {
                out.write(off.toString());
            }
        } catch (IOException e) {
            Log.w(TAG, "engine_flags nao gravado", e);
            return;
        }
        prefs.edit().putBoolean("dynamic_lights_off", true).apply();
    }

    /** Removes the switch files that the light tests of v0.18 and v0.19 left behind. */
    private void testSwitches() {
        File dir = getExternalFilesDir(null);
        for (String name : new String[] {"no_robust", "no_robust2", "vk_no_defer", "vk_no_reuse",
                "vk_no_suballoc", "no_volumes", "no_compute", "skip_shaders_gxn",
                "gxn_no_inplace", "gxn_no_merge", "gxn_no_dyn"}) {
            new File(dir, name).delete();
        }
    }

    /** logcat writes all the time, so the file survives a crash or a force close. */
    private void startLog() {
        try {
            File dir = new File("/storage/emulated/0/Documents/SekiroNative");
            dir.mkdirs();
            String logFile = new File(dir, "log_" + System.currentTimeMillis() + ".txt").getPath();
            Runtime.getRuntime().exec(new String[] {"logcat", "-v", "threadtime", "-f", logFile, "*:V"});
        } catch (IOException e) {
            Log.w(TAG, "log nao iniciado", e);
        }
    }

    @Override
    public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (!focused || popup != null) return;
        Button button = new Button(this);
        button.setText("CHEATS");
        button.setAlpha(0.6f);
        button.setOnClickListener(this);
        popup = new PopupWindow(button, -2, -2);
        popup.showAtLocation(getWindow().getDecorView(), Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL, 0, 0);
    }

    @Override
    public void onClick(View v) {
        int language = Texts.language(this);
        boolean found = memory != null && memory.locate();
        String title = "Cheats (" + (found ? Texts.LOCATED : Texts.NOT_LOCATED)[language] + ")";
        new AlertDialog.Builder(this)
                .setTitle(title)
                .setMultiChoiceItems(Texts.CHEATS[language], wanted, new DialogInterface.OnMultiChoiceClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which, boolean checked) {
                        wanted[which] = checked;
                        Log.i(TAG, CheatMemory.NAMES[which] + (checked ? " ligado" : " desligado"));
                        handler.removeCallbacks(GameActivity.this);
                        GameActivity.this.run();
                    }
                })
                .setPositiveButton(Texts.CLOSE[language], null)
                .show();
    }

    /** The game can reset these values, so write them again a few times a second. */
    @Override
    public void run() {
        if (memory == null) return;
        String problem = memory.apply(wanted);
        if (problem != null && !problem.equals(lastProblem)) Log.w(TAG, problem);
        if (problem == null && lastProblem != null) Log.i(TAG, "cheats aplicados");
        lastProblem = problem;
        handler.postDelayed(this, 250);
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacks(this);
        perfLog.interrupt();
        if (popup != null) popup.dismiss();
        super.onDestroy();
    }
}
