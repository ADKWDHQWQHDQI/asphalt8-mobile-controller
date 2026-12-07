package com.asphalt8.controller;

import android.app.AlertDialog;
import android.content.Context;
import android.graphics.Color;
import android.text.InputType;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.SeekBar;
import android.widget.Spinner;
import android.widget.TextView;

import org.json.JSONObject;

/**
 * Native tuning sheet for sensitivity, max angle, deadzone, response curve,
 * smoothing, Xbox button layout, and manual PC IP / auto-rediscovery.
 */
public final class TuningDialog {
    public interface Listener {
        void onTuningUpdated(JSONObject config);
        void onManualIpSaved(String ip);
        void onRediscover();
    }

    public static void show(
            Context ctx,
            CockpitView cockpit,
            AutoConnector connector,
            float[] params, // [0]=sens, [1]=maxAngle, [2]=deadzone, [3]=curve, [4]=smooth, [5]=wheelRet
            boolean[] flags, // [0]=invert, [1]=autoAccel, [2]=haptics
            String[] strings, // [0]=layout, [1]=wheelStyle
            Listener listener
    ) {
        ScrollView scroll = new ScrollView(ctx);
        LinearLayout root = new LinearLayout(ctx);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(36, 24, 36, 24);
        root.setBackgroundColor(0xFF0F172A);
        scroll.addView(root);

        SeekBar sbSens = addSlider(ctx, root, "Steering Sensitivity", (int) (params[0] * 100), 30, 220,
                v -> String.format("%.2fx", v / 100f));
        SeekBar sbAngle = addSlider(ctx, root, "Max Lock Angle (Gyro / Wheel)", (int) params[1], 15, 150,
                v -> v + "°");
        SeekBar sbDz = addSlider(ctx, root, "Center Deadzone", (int) (params[2] * 100), 0, 30,
                v -> v + "%");
        SeekBar sbCurve = addSlider(ctx, root, "Response Curve (γ)", (int) (params[3] * 100), 50, 280,
                v -> String.format("%.2f", v / 100f));
        SeekBar sbSmooth = addSlider(ctx, root, "Smoothing Filter", (int) (params[4] * 100), 0, 80,
                v -> v + "%");
        SeekBar sbRet = addSlider(ctx, root, "Wheel Auto-Return Speed", (int) (params[5] * 100), 5, 85,
                v -> v + "%");

        Spinner spLayout = addSpinner(ctx, root, "Xbox Button Mapping",
                new String[]{"type_a", "type_b", "bumper_arcade"},
                new String[]{
                        "Type A (Nitro=A, Drift=LT, Gas=RT)",
                        "Type B (Nitro=RT, Drift=LT, Gas=A)",
                        "Bumper Arcade (Nitro=RB, Drift=X, Gas=RT)"
                },
                strings[0]);

        Spinner spWheelStyle = addSpinner(ctx, root, "On-Screen Wheel Style",
                new String[]{"circular", "horizontal"},
                new String[]{"Circular Wheel Twist", "Horizontal Thumb Drag"},
                strings[1]);

        CheckBox chkInvert = addCheck(ctx, root, "Invert Steering Direction", flags[0]);
        CheckBox chkAutoAccel = addCheck(ctx, root, "Asphalt 8 Auto-Accelerate (Hide Gas)", flags[1]);
        CheckBox chkHaptics = addCheck(ctx, root, "Haptic Vibration", flags[2]);

        TextView ipLbl = new TextView(ctx);
        ipLbl.setText("Manual PC IP Override (Optional for strict Wi-Fi):");
        ipLbl.setTextColor(Color.LTGRAY);
        ipLbl.setPadding(0, 18, 0, 6);
        root.addView(ipLbl);

        EditText etIp = new EditText(ctx);
        etIp.setHint("Auto-detected via USB / UDP (e.g. 192.168.1.50)");
        etIp.setText(connector.getManualIp());
        etIp.setTextColor(Color.WHITE);
        etIp.setHintTextColor(Color.GRAY);
        etIp.setInputType(InputType.TYPE_CLASS_TEXT);
        root.addView(etIp);

        Button btnDiscover = new Button(ctx);
        btnDiscover.setText("Re-scan USB / Wi-Fi PC Now");
        root.addView(btnDiscover);

        AlertDialog dialog = new AlertDialog.Builder(ctx)
                .setTitle("Asphalt 8 Controller Tuning")
                .setView(scroll)
                .setPositiveButton("Apply", (d, w) -> {
                    params[0] = sbSens.getProgress() / 100f;
                    params[1] = sbAngle.getProgress();
                    params[2] = sbDz.getProgress() / 100f;
                    params[3] = sbCurve.getProgress() / 100f;
                    params[4] = sbSmooth.getProgress() / 100f;
                    params[5] = sbRet.getProgress() / 100f;

                    flags[0] = chkInvert.isChecked();
                    flags[1] = chkAutoAccel.isChecked();
                    flags[2] = chkHaptics.isChecked();

                    String[] layoutKeys = {"type_a", "type_b", "bumper_arcade"};
                    String[] styleKeys = {"circular", "horizontal"};
                    strings[0] = layoutKeys[spLayout.getSelectedItemPosition()];
                    strings[1] = styleKeys[spWheelStyle.getSelectedItemPosition()];

                    cockpit.maxWheelAngle = params[1];
                    cockpit.wheelReturnSpeed = params[5];
                    cockpit.autoAccelerate = flags[1];
                    cockpit.wheelStyle = strings[1];
                    cockpit.invalidate();

                    try {
                        JSONObject cfg = new JSONObject();
                        cfg.put("type", "config");
                        cfg.put("mode", cockpit.mode);
                        cfg.put("sensitivity", params[0]);
                        cfg.put("max_angle", params[1]);
                        cfg.put("deadzone", params[2]);
                        cfg.put("curve_gamma", params[3]);
                        cfg.put("smoothing", params[4]);
                        cfg.put("wheel_return_speed", params[5]);
                        cfg.put("invert", flags[0]);
                        cfg.put("auto_accelerate", flags[1]);
                        cfg.put("haptics", flags[2]);
                        cfg.put("layout", strings[0]);
                        listener.onTuningUpdated(cfg);
                    } catch (Exception ignored) {}

                    String newIp = etIp.getText().toString().trim();
                    if (!newIp.equals(connector.getManualIp())) {
                        listener.onManualIpSaved(newIp);
                    }
                })
                .setNegativeButton("Close", null)
                .create();

        btnDiscover.setOnClickListener(v -> {
            listener.onManualIpSaved(etIp.getText().toString().trim());
            listener.onRediscover();
            dialog.dismiss();
        });

        dialog.show();
        if (dialog.getWindow() != null) {
            dialog.getWindow().setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        }
    }

    private interface Formatter {
        String fmt(int val);
    }

    private static SeekBar addSlider(Context ctx, LinearLayout parent, String title, int val, int min, int max, Formatter f) {
        TextView tv = new TextView(ctx);
        tv.setTextColor(Color.WHITE);
        tv.setText(title + ": " + f.fmt(val));
        tv.setPadding(0, 12, 0, 4);
        parent.addView(tv);

        SeekBar sb = new SeekBar(ctx);
        sb.setMin(min);
        sb.setMax(max);
        sb.setProgress(Math.max(min, Math.min(max, val)));
        sb.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onProgressChanged(SeekBar s, int p, boolean fromUser) {
                tv.setText(title + ": " + f.fmt(p));
            }
            @Override public void onStartTrackingTouch(SeekBar s) {}
            @Override public void onStopTrackingTouch(SeekBar s) {}
        });
        parent.addView(sb);
        return sb;
    }

    private static Spinner addSpinner(Context ctx, LinearLayout parent, String title, String[] keys, String[] labels, String current) {
        TextView tv = new TextView(ctx);
        tv.setTextColor(Color.WHITE);
        tv.setText(title);
        tv.setPadding(0, 14, 0, 4);
        parent.addView(tv);

        Spinner sp = new Spinner(ctx);
        ArrayAdapter<String> adapter = new ArrayAdapter<>(ctx, android.R.layout.simple_spinner_dropdown_item, labels);
        sp.setAdapter(adapter);
        for (int i = 0; i < keys.length; i++) {
            if (keys[i].equals(current)) sp.setSelection(i);
        }
        parent.addView(sp);
        return sp;
    }

    private static CheckBox addCheck(Context ctx, LinearLayout parent, String label, boolean checked) {
        CheckBox cb = new CheckBox(ctx);
        cb.setText(label);
        cb.setTextColor(Color.WHITE);
        cb.setChecked(checked);
        parent.addView(cb);
        return cb;
    }
}
