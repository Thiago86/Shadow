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
import android.widget.Toast;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.io.FileWriter;
import java.io.IOException;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Finds the shader that draws a defect: the engine stops drawing the shaders listed in
 * skip_shaders_gxn (re-read while the game runs), and the player says whether it disappeared.
 */
final class ShaderHunt implements View.OnClickListener {
    private static final String TAG = "SekiroHunt";
    private static final Pattern PIPELINE =
            Pattern.compile("new shaders vs ([0-9a-f]{16}) ps ([0-9a-f]+)");
    private static final String[] LABELS = {"SUMIU", "CONTINUA", "TELA RUIM", "VOLTAR", "SAIR"};

    private final Activity activity;
    private final String logFile;
    private final File skipFile;
    private PopupWindow start;
    private PopupWindow bar;
    private TextView status;
    private HuntSteps steps;

    ShaderHunt(Activity activity, String logFile) {
        this.activity = activity;
        this.logFile = logFile;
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
        if (start != null) return;
        start = new PopupWindow(button("CAÇAR ERRO"), -2, -2);
        start.showAtLocation(activity.getWindow().getDecorView(),
                Gravity.TOP | Gravity.CENTER_HORIZONTAL, 0, 0);
    }

    void dismiss() {
        if (start != null) start.dismiss();
        if (bar != null) bar.dismiss();
    }

    @Override
    public void onClick(View v) {
        String label = ((Button) v).getText().toString();
        if (bar == null || !bar.isShowing()) {
            begin();
            return;
        }
        if (label.equals("SAIR")) {
            write(new ArrayList<String>());
            bar.dismiss();
            return;
        }
        if (label.equals("SUMIU") && steps.found() == null) steps.gone();
        else if (label.equals("CONTINUA") && steps.found() == null) steps.stillThere();
        else if (label.equals("TELA RUIM") && steps.found() == null) steps.cannotSee();
        else if (label.equals("VOLTAR")) steps.undo();
        else return;
        Log.i(TAG, "resposta " + label);
        apply();
    }

    private void begin() {
        List<String> shaders = pipelinesSoFar();
        if (shaders.isEmpty()) {
            Toast.makeText(activity, "Entre no jogo antes de caçar", Toast.LENGTH_LONG).show();
            return;
        }
        steps = new HuntSteps(shaders);
        Log.i(TAG, "inicio com " + shaders.size() + " shaders");
        LinearLayout column = new LinearLayout(activity);
        column.setOrientation(LinearLayout.VERTICAL);
        status = new TextView(activity);
        status.setTextColor(Color.WHITE);
        status.setBackgroundColor(0xB0000000);
        status.setGravity(Gravity.CENTER);
        column.addView(status);
        LinearLayout row = new LinearLayout(activity);
        for (String label : LABELS) row.addView(button(label));
        column.addView(row);
        bar = new PopupWindow(column, -2, -2);
        bar.showAtLocation(activity.getWindow().getDecorView(),
                Gravity.TOP | Gravity.CENTER_HORIZONTAL, 0, 0);
        apply();
    }

    private void apply() {
        List<String> test = steps.test();
        write(test);
        if (steps.found() != null) {
            status.setText("ACHEI: " + steps.found() + "  (mande o log)");
            Log.i(TAG, "ACHOU " + steps.found());
        } else if (steps.remaining() == 0) {
            status.setText("Nenhum sozinho. Toque VOLTAR ou mande o log");
            Log.i(TAG, "nenhum shader sozinho");
        } else {
            status.setText("Suspeitos: " + steps.remaining() + "  |  desligados agora: " + test.size()
                    + "\nEspere 2 segundos. O quadrado sumiu?");
            Log.i(TAG, "suspeitos " + steps.remaining() + ", desligados " + test);
        }
    }

    private void write(List<String> hashes) {
        try (FileWriter out = new FileWriter(skipFile)) {
            for (String hash : hashes) out.write(hash + "\n");
        } catch (IOException e) {
            Log.w(TAG, "lista nao gravada", e);
        }
    }

    /** Every pixel shader used in this run, or the vertex shader of a pass that has none. */
    private List<String> pipelinesSoFar() {
        LinkedHashSet<String> found = new LinkedHashSet<>();
        try (BufferedReader in = new BufferedReader(new FileReader(logFile))) {
            for (String line; (line = in.readLine()) != null; ) {
                Matcher match = PIPELINE.matcher(line);
                if (!match.find()) continue;
                String pixel = match.group(2);
                found.add(pixel.length() == 16 ? pixel : match.group(1));
            }
        } catch (IOException e) {
            Log.w(TAG, "log nao lido", e);
        }
        return new ArrayList<>(found);
    }
}
