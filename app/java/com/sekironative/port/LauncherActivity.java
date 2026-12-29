package com.sekironative.port;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.NativeActivity;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.view.MotionEvent;
import android.view.Surface;
import android.view.View;
import android.view.WindowManager;
import android.widget.Toast;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

/** First screen: artwork with parallax, language, folder check and play. */
public class LauncherActivity extends Activity implements SensorEventListener {
    private static final int PICK_FOLDER = 100;
    private static final long EXE_SIZE = 68005144L;

    private Screen screen;
    private SensorManager sensors;
    private String[] status;
    private float baseX, baseY, tiltX, tiltY;
    private boolean hasBase;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        // Draw under the camera cutout too (field added in Android 9).
        try {
            WindowManager.LayoutParams lp = getWindow().getAttributes();
            lp.getClass().getField("layoutInDisplayCutoutMode").setInt(lp, 1);
            getWindow().setAttributes(lp);
        } catch (ReflectiveOperationException ignored) {
        }
        screen = new Screen(this);
        setContentView(screen);
        sensors = (SensorManager) getSystemService(Context.SENSOR_SERVICE);
        if (saved == null && Phone.hasOldApp(this)) offerRemoval();
    }

    /** Two icons that look the same are easily mixed up. Android asks once more before it removes. */
    private void offerRemoval() {
        int language = Texts.language(this);
        new AlertDialog.Builder(this)
                .setMessage(Texts.OLD_APP[language])
                .setPositiveButton(Texts.REMOVE[language], new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        startActivity(new Intent(Intent.ACTION_DELETE, Uri.parse("package:" + Phone.OLD_APP)));
                    }
                })
                .setNegativeButton(Texts.LATER[language], null)
                .show();
    }

    @Override
    protected void onResume() {
        super.onResume();
        status = checkGame();
        screen.invalidate();
        hasBase = false;
        Sensor s = sensors.getDefaultSensor(Sensor.TYPE_ACCELEROMETER);
        if (s != null) sensors.registerListener(this, s, SensorManager.SENSOR_DELAY_GAME);
    }

    @Override
    protected void onPause() {
        sensors.unregisterListener(this);
        super.onPause();
    }

    @Override
    public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (focused) {
            screen.setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | 0x1000 /* immersive sticky */
                    | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
        }
    }

    @Override
    public void onSensorChanged(SensorEvent e) {
        float ax = e.values[0], ay = e.values[1], x = ax, y = ay;
        int rotation = getWindowManager().getDefaultDisplay().getRotation();
        if (rotation == Surface.ROTATION_90) { x = -ay; y = ax; }
        else if (rotation == Surface.ROTATION_180) { x = -ax; y = -ay; }
        else if (rotation == Surface.ROTATION_270) { x = ay; y = -ax; }
        if (!hasBase) { baseX = x; baseY = y; hasBase = true; }
        // The resting position follows slowly, so any way of holding the phone becomes the centre.
        baseX += (x - baseX) * 0.008f;
        baseY += (y - baseY) * 0.008f;
        tiltX += (clamp((x - baseX) / 2.5f) - tiltX) * 0.12f;
        tiltY += (clamp((y - baseY) / 2.5f) - tiltY) * 0.12f;
        screen.invalidate();
    }

    private static float clamp(float v) {
        return Math.max(-1f, Math.min(1f, v));
    }

    @Override
    public void onAccuracyChanged(Sensor sensor, int accuracy) {
    }

    /** Status line for the folder the game actually reads. */
    private String[] checkGame() {
        for (String path : new String[] {"/storage/emulated/0/Sekiro/sekiro.exe",
                "/storage/emulated/0/Sekiro/game/sekiro.exe"}) {
            File exe = new File(path);
            if (!exe.isFile()) continue;
            return exe.length() != EXE_SIZE ? Texts.WRONG_VERSION : Texts.FOUND;
        }
        return Texts.MISSING;
    }

    private boolean hasAllFilesAccess() {
        try {
            return (Boolean) Environment.class.getMethod("isExternalStorageManager").invoke(null);
        } catch (ReflectiveOperationException e) {
            return true; // Android 10 has no such switch
        }
    }

    /** The engine reads only from here; its own error screen is off, so the problems are told here. */
    private static final String ROOT = "/storage/emulated/0/Sekiro";
    private static final String[] REQUIRED = {"oo2core_6_win64.dll", "fmod_event64.dll", "fmodex64.dll",
            "bink2w64.dll", "Data1.bhd", "Data1.bdt", "Data2.bhd", "Data2.bdt", "Data3.bhd", "Data3.bdt",
            "Data4.bhd", "Data4.bdt", "Data5.bhd", "Data5.bdt", "sound", "movie"};
    private boolean checking;

    /** Starts the game only when its files are where the engine looks for them. */
    private void play() {
        if (!hasAllFilesAccess()) {
            askAccess();
            return;
        }
        File root = new File(ROOT);
        if (!new File(root, "sekiro.exe").isFile()) root = new File(ROOT, "game");
        final File exe = new File(root, "sekiro.exe");
        if (!exe.isFile()) {
            findGame();
            return;
        }
        if (exe.length() != EXE_SIZE) {
            explain(Texts.WRONG_VERSION[Texts.language(this)]);
            return;
        }
        StringBuilder missing = new StringBuilder();
        for (String name : REQUIRED) {
            if (!new File(root, name).exists()) missing.append('\n').append(name);
        }
        if (missing.length() > 0) {
            explain(Texts.INCOMPLETE[Texts.language(this)] + missing);
            return;
        }
        startActivity(new Intent(this, GameActivity.class));
    }

    /** Says where the game should be and, if it is somewhere else on the phone, where it was found. */
    private void findGame() {
        if (checking) return;
        checking = true;
        toast(Texts.SEARCHING);
        new Thread() {
            @Override
            public void run() {
                List<File> roots = new ArrayList<File>();
                roots.add(new File("/storage/emulated/0"));
                File[] volumes = new File("/storage").listFiles(); // memory cards
                if (volumes != null) {
                    for (File v : volumes) {
                        if (!v.getName().equals("emulated") && !v.getName().equals("self")) roots.add(v);
                    }
                }
                File exe = null;
                for (int i = 0; exe == null && i < roots.size(); i++) exe = search(roots.get(i), 4);
                final File found = exe;
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        checking = false;
                        if (isFinishing()) return;
                        int language = Texts.language(LauncherActivity.this);
                        String text = Texts.NOT_THERE[language];
                        if (found != null) text += "\n\n" + Texts.FOUND_AT[language] + "\n" + found.getParent();
                        explain(text);
                    }
                });
            }
        }.start();
    }

    private static File search(File dir, int depth) {
        File[] files = dir.listFiles();
        if (files == null) return null;
        for (File f : files) {
            if (f.getName().equalsIgnoreCase("sekiro.exe") && f.isFile()) return f;
        }
        if (depth == 0) return null;
        for (File f : files) {
            if (f.isDirectory() && !f.getName().equals("Android") && !f.getName().startsWith(".")) {
                File found = search(f, depth - 1);
                if (found != null) return found;
            }
        }
        return null;
    }

    private void explain(String text) {
        new AlertDialog.Builder(this)
                .setMessage(text)
                .setPositiveButton(Texts.CLOSE[Texts.language(this)], null)
                .show();
    }

    private void askAccess() {
        toast(Texts.ALLOW);
        startActivity(new Intent("android.settings.MANAGE_APP_ALL_FILES_ACCESS_PERMISSION",
                Uri.parse("package:" + getPackageName())));
    }

    private void selectFolder() {
        if (!hasAllFilesAccess()) {
            askAccess();
            return;
        }
        startActivityForResult(new Intent("android.intent.action.OPEN_DOCUMENT_TREE"), PICK_FOLDER);
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        if (request != PICK_FOLDER || result != RESULT_OK || data == null || data.getData() == null) return;
        String path = data.getData().getPath();
        boolean right = path.endsWith("primary:Sekiro") || path.endsWith("primary:Sekiro/game");
        status = right ? checkGame() : Texts.WRONG_FOLDER;
        if (!right) toast(Texts.WRONG_FOLDER);
        screen.invalidate();
    }

    private void toast(String[] text) {
        Toast.makeText(this, text[Texts.language(this)], Toast.LENGTH_LONG).show();
    }

    /** Everything is drawn here; sizes are fractions of the screen. */
    private final class Screen extends View {
        private final Bitmap back = load("launcher/bg.jpg");
        private final Bitmap hero = load("launcher/hero.png");
        private final Bitmap front = load("launcher/fg.png");
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
        private final Typeface font = Typeface.createFromAsset(getAssets(), "launcher/cinzel.ttf");
        private final RectF play = new RectF(), folder = new RectF();
        private final RectF[] languages = {new RectF(), new RectF(), new RectF()};
        private final RectF target = new RectF();

        Screen(Context c) {
            super(c);
        }

        private Bitmap load(String name) {
            try {
                return BitmapFactory.decodeStream(getAssets().open(name));
            } catch (IOException e) {
                return null; // the artwork is not in the repository
            }
        }

        private void layer(Canvas canvas, Bitmap b, float depth) {
            if (b == null) return;
            float w = getWidth(), h = getHeight();
            float scale = Math.max(w / b.getWidth(), h / b.getHeight()) * 1.09f;
            float bw = b.getWidth() * scale, bh = b.getHeight() * scale;
            float left = (w - bw) / 2 - tiltX * depth * w;
            float top = (h - bh) / 2 + tiltY * depth * w;
            target.set(left, top, left + bw, top + bh);
            paint.setShader(null);
            canvas.drawBitmap(b, null, target, paint);
        }

        /** Centred gold text; fills box with the area that answers to a touch. */
        private void label(Canvas canvas, String text, float cx, float y, float size, float maxWidth,
                boolean selected, RectF box) {
            paint.setTypeface(font);
            paint.setTextAlign(Paint.Align.CENTER);
            paint.setTextSize(size);
            float width = paint.measureText(text);
            if (width > maxWidth) {
                paint.setTextSize(size * maxWidth / width);
                width = maxWidth;
            }
            int[] colors = selected ? new int[] {0xFFFFF3D6, 0xFFD9B36A, 0xFF8A5A2B}
                    : new int[] {0xFFB8B0A4, 0xFF8D857A, 0xFF5E574E};
            paint.setShader(new LinearGradient(0, y - size * 0.75f, 0, y, colors, null, Shader.TileMode.CLAMP));
            paint.setShadowLayer(size * 0.12f, 0, size * 0.05f, 0xE6000000);
            canvas.drawText(text, cx, y, paint);
            paint.clearShadowLayer();
            box.set(cx - width / 2 - size * 0.4f, y - size * 1.25f, cx + width / 2 + size * 0.4f, y + size * 0.45f);
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float w = getWidth(), h = getHeight();
            canvas.drawColor(0xFF000000);
            layer(canvas, back, 0.008f);
            layer(canvas, hero, 0.017f);
            layer(canvas, front, 0.028f);

            // Darken the right side so the menu stays readable over the fire.
            paint.setShader(new LinearGradient(w * 0.55f, 0, w, 0, 0x00000000, 0xC8000000, Shader.TileMode.CLAMP));
            canvas.drawRect(w * 0.55f, 0, w, h, paint);

            int language = Texts.language(getContext());
            float cx = w * 0.815f, max = w * 0.29f;
            for (int i = 0; i < 3; i++) {
                label(canvas, Texts.CODES[i], cx + (i - 1) * h * 0.14f, h * 0.13f, h * 0.05f, h * 0.12f,
                        i == language, languages[i]);
            }
            label(canvas, Texts.PLAY[language], cx, h * 0.50f, h * 0.13f, max, true, play);
            paint.setShader(new LinearGradient(cx - max / 2, 0, cx + max / 2, 0,
                    new int[] {0x00D9B36A, 0xFFD9B36A, 0x00D9B36A}, null, Shader.TileMode.CLAMP));
            canvas.drawRect(cx - max / 2, h * 0.555f, cx + max / 2, h * 0.558f, paint);
            label(canvas, Texts.FOLDER[language], cx, h * 0.67f, h * 0.062f, max, true, folder);
            label(canvas, status[language], cx, h * 0.88f, h * 0.03f, max, false, target);
        }

        @Override
        public boolean onTouchEvent(MotionEvent e) {
            if (e.getAction() != MotionEvent.ACTION_UP) return true;
            float x = e.getX(), y = e.getY();
            for (int i = 0; i < 3; i++) {
                if (languages[i].contains(x, y)) {
                    Texts.setLanguage(getContext(), i);
                    invalidate();
                    return true;
                }
            }
            if (play.contains(x, y)) play();
            else if (folder.contains(x, y)) selectFolder();
            return true;
        }
    }
}
