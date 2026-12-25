package com.sekironative.port;

import android.app.Activity;
import android.graphics.Color;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.PopupWindow;
import android.widget.TextView;

import java.io.File;
import java.io.FileWriter;
import java.io.IOException;

/**
 * Leaves out one lighting pass at a time, to find the one that draws a defect: the engine stops
 * drawing the shaders listed in skip_shaders_gxn, a file it re-reads while the game runs.
 */
final class ShaderHunt implements View.OnClickListener {
    private static final String TAG = "SekiroHunt";
    /** The full-screen lighting passes of the frame, by shader hash. */
    private static final String[] PASSES = {
            "3bdfae69d3ee4158", "2848211329193d6e", "e3db3c76e51acc70", "45442886081b3b94",
            "5669abf832cad2c2", "b4dc480f47074069", "c98070083360a0f8", "b10bdd2b27a1bbe3",
            "a18ae0424cdc859f", "01fa1bc274339487", "4d3b45c2a30a6ed5", "02517e62469ec143"};

    private final Activity activity;
    private final File skipFile;
    private PopupWindow bar;
    private TextView status;
    /** 0 draws everything, n leaves out PASSES[n - 1]. */
    private int current;

    ShaderHunt(Activity activity) {
        this.activity = activity;
        skipFile = new File(activity.getExternalFilesDir(null), "skip_shaders_gxn");
        skipFile.delete();
    }

    private Button button(String text) {
        Button button = new Button(activity);
        button.setText(text);
        button.setAlpha(0.8f);
        button.setOnClickListener(this);
        return button;
    }

    void show() {
        if (bar != null) return;
        status = new TextView(activity);
        status.setTextColor(Color.WHITE);
        status.setBackgroundColor(0xB0000000);
        status.setGravity(Gravity.CENTER);
        status.setText("LUZ: normal");
        LinearLayout row = new LinearLayout(activity);
        row.addView(button("<"));
        row.addView(status, new LinearLayout.LayoutParams(-2, -1));
        row.addView(button(">"));
        bar = new PopupWindow(row, -2, -2);
        bar.showAtLocation(activity.getWindow().getDecorView(),
                Gravity.TOP | Gravity.CENTER_HORIZONTAL, 0, 0);
    }

    void dismiss() {
        if (bar != null) bar.dismiss();
    }

    @Override
    public void onClick(View v) {
        int step = ((Button) v).getText().toString().equals(">") ? 1 : PASSES.length;
        current = (current + step) % (PASSES.length + 1);
        String hash = current == 0 ? "" : PASSES[current - 1];
        try (FileWriter out = new FileWriter(skipFile)) {
            out.write(hash.isEmpty() ? "" : hash + "\n");
        } catch (IOException e) {
            Log.w(TAG, "lista nao gravada", e);
            return;
        }
        status.setText(current == 0 ? "LUZ: normal" : "SEM LUZ " + current + " de " + PASSES.length);
        Log.i(TAG, "passada " + current + " " + hash);
    }
}
