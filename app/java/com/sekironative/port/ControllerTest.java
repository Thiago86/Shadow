package com.sekironative.port;

import android.app.AlertDialog;
import android.content.Context;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.widget.TextView;

/** Shows what Android receives from a controller, to find buttons the game reads wrongly. */
final class ControllerTest {
    private static final String[] TITLE = {"Teste do controle", "Prueba del mando", "Controller test"};
    private static final String[] HELP = {
            "Aperte um botão por vez e mova os analógicos.\nTire um print e mande.",
            "Pulsa un botón cada vez y mueve los sticks.\nHaz una captura y envíala.",
            "Press one button at a time and move the sticks.\nTake a screenshot and send it."};
    private static final int[] AXES = {MotionEvent.AXIS_X, MotionEvent.AXIS_Y, MotionEvent.AXIS_Z,
            MotionEvent.AXIS_RZ, MotionEvent.AXIS_RX, MotionEvent.AXIS_RY, MotionEvent.AXIS_LTRIGGER,
            MotionEvent.AXIS_RTRIGGER, MotionEvent.AXIS_BRAKE, MotionEvent.AXIS_GAS,
            MotionEvent.AXIS_HAT_X, MotionEvent.AXIS_HAT_Y};

    static void show(Context context) {
        final int language = Texts.language(context);
        StringBuilder found = new StringBuilder();
        for (int id : InputDevice.getDeviceIds()) {
            InputDevice device = InputDevice.getDevice(id);
            if (device == null || (device.getSources() & InputDevice.SOURCE_GAMEPAD) != InputDevice.SOURCE_GAMEPAD) continue;
            found.append(device.getName()).append(String.format(" (%04x:%04x)\n",
                    device.getVendorId(), device.getProductId()));
        }
        final String header = HELP[language] + "\n\n" + found;
        final TextView text = new TextView(context) {
            private final StringBuilder history = new StringBuilder();
            private String axes = "";
            private int presses;

            private void refresh() {
                setText(header + "\n" + axes + "\n" + history);
            }

            @Override
            public boolean onKeyDown(int code, KeyEvent event) {
                if (code == KeyEvent.KEYCODE_BACK && (event.getSource() & InputDevice.SOURCE_GAMEPAD)
                        != InputDevice.SOURCE_GAMEPAD) return false;
                if (event.getRepeatCount() == 0) {
                    history.insert(0, ++presses + ". " + KeyEvent.keyCodeToString(code).replace("KEYCODE_", "")
                            + "  (" + code + ", scan " + event.getScanCode() + ")\n");
                    refresh();
                }
                return true;
            }

            @Override
            public boolean onKeyUp(int code, KeyEvent event) {
                return code != KeyEvent.KEYCODE_BACK;
            }

            @Override
            public boolean onGenericMotionEvent(MotionEvent event) {
                StringBuilder moved = new StringBuilder();
                for (int axis : AXES) {
                    float value = event.getAxisValue(axis);
                    if (Math.abs(value) > 0.4f) {
                        moved.append(MotionEvent.axisToString(axis).replace("AXIS_", ""))
                                .append(value > 0 ? "+ " : "- ");
                    }
                }
                if (moved.length() > 0) {
                    axes = "Eixos: " + moved;
                    refresh();
                }
                return true;
            }
        };
        text.setText(header);
        text.setTextSize(14);
        text.setPadding(40, 20, 40, 20);
        text.setFocusable(true);
        text.setFocusableInTouchMode(true);
        new AlertDialog.Builder(context).setTitle(TITLE[language]).setView(text)
                .setPositiveButton(Texts.CLOSE[language], null).show();
        text.requestFocus();
    }
}
