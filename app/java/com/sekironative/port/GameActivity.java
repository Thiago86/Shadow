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
import android.widget.Toast;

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

    @Override
    protected void onCreate(Bundle saved) {
        startLog();
        defaultFpsCap();
        dynamicLightsOff();
        dumpShaders();
        exportShaders();
        super.onCreate(saved);
        try {
            memory = new CheatMemory("/proc/self/mem", "/proc/self/maps");
        } catch (IOException e) {
            Log.e(TAG, "sem acesso a memoria", e);
        }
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

    /** Diagnosis of the dynamic light patches: the engine saves each shader while this file exists. */
    private void dumpShaders() {
        try {
            new File(getExternalFilesDir(null), "shaderdump").createNewFile();
        } catch (IOException e) {
            Log.w(TAG, "shaderdump nao criado", e);
        }
    }

    /** Zips the dump into Documents while the game runs, so nothing has to be closed. */
    private void exportShaders() {
        final File folder = new File(getExternalFilesDir(null), "shaders");
        Thread worker = new Thread(new Runnable() {
            @Override
            public void run() {
                int packed = 0;
                try {
                    while (true) {
                        Thread.sleep(20000);
                        String[] names = folder.list();
                        int count = names == null ? 0 : names.length;
                        Log.i(TAG, "shaders salvos: " + count);
                        if (count == packed && count > 0) continue;
                        String message;
                        try {
                            packed = ShaderZip.pack(folder,
                                    new File("/storage/emulated/0/Documents/SekiroNative/shaders.zip"));
                            message = packed > 0 ? "shaders.zip salvo (" + packed + ")" : "shaders: nenhum ainda";
                        } catch (IOException e) {
                            Log.w(TAG, "shaders.zip", e);
                            message = "shaders.zip: " + e.getMessage();
                        }
                        final String text = message;
                        runOnUiThread(new Runnable() {
                            @Override
                            public void run() {
                                Toast.makeText(GameActivity.this, text, Toast.LENGTH_LONG).show();
                            }
                        });
                    }
                } catch (InterruptedException e) {
                    Log.i(TAG, "exportacao encerrada");
                }
            }
        });
        worker.setDaemon(true);
        worker.start();
    }

    /** logcat writes all the time, so the file survives a crash or a force close. */
    private void startLog() {
        try {
            File dir = new File("/storage/emulated/0/Documents/SekiroNative");
            dir.mkdirs();
            String file = new File(dir, "log_" + System.currentTimeMillis() + ".txt").getPath();
            Runtime.getRuntime().exec(new String[] {"logcat", "-v", "threadtime", "-f", file, "*:V"});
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
        if (popup != null) popup.dismiss();
        super.onDestroy();
    }
}
