package com.asphalt8.controller;

import android.app.Activity;
import android.content.Context;
import android.content.res.Configuration;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;

import org.json.JSONObject;

/**
 * Fullscreen landscape racing controller Activity.
 * Automatically discovers and connects to the PC bridge as soon as launched.
 */
public final class MainActivity extends Activity {
    private CockpitView cockpit;
    private GyroController gyro;
    private AutoConnector connector;
    private Vibrator vibrator;
    private final Handler uiHandler = new Handler(Looper.getMainLooper());

    // [0]=sens, [1]=maxAngle, [2]=deadzone, [3]=curve, [4]=smoothing, [5]=wheelReturn
    private final float[] params = {1.05f, 35f, 0.06f, 1.50f, 0.25f, 0.25f};
    // [0]=invert, [1]=autoAccel, [2]=haptics
    private final boolean[] flags = {false, true, true};
    // [0]=layout, [1]=wheelStyle
    private final String[] strings = {"type_a", "circular"};

    private volatile boolean connected = false;
    private volatile String statusLabel = "Searching PC...";
    private volatile String driverLabel = "Sim";
    private volatile boolean driverOk = false;
    private volatile boolean gameRunning = false;
    private volatile int rttMs = -1;
    private long lastPingSentMs = 0L;
    private int tickCounter = 0;

    private final Runnable pumpRunnable = new Runnable() {
        @Override
        public void run() {
            if (connected) {
                sendInputFrame();
                tickCounter++;
                if (tickCounter % 12 == 0) {
                    sendPing();
                }
            }
            uiHandler.postDelayed(this, 16);
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        cockpit = new CockpitView(this);
        setContentView(cockpit);
        applyImmersiveMode();

        vibrator = (Vibrator) getSystemService(Context.VIBRATOR_SERVICE);
        gyro = new GyroController(this, getDisplaySafe(), deg -> cockpit.setGyroDegrees(deg));

        cockpit.setListener(new CockpitView.Listener() {
            @Override
            public void onModeSelected(String mode) {
                switchSteeringMode(mode, true);
            }

            @Override
            public void onRecenter() {
                gyro.recenter();
                cockpit.rawSteer = 0f;
                try {
                    connector.sendJson(new JSONObject().put("type", "recenter"));
                } catch (Exception ignored) {}
            }

            @Override
            public void onOpenSettings() {
                TuningDialog.show(
                        MainActivity.this,
                        cockpit,
                        connector,
                        params,
                        flags,
                        strings,
                        new TuningDialog.Listener() {
                            @Override
                            public void onTuningUpdated(JSONObject cfg) {
                                connector.sendJson(cfg);
                            }

                            @Override
                            public void onManualIpSaved(String ip) {
                                connector.setManualIp(ip);
                            }

                            @Override
                            public void onRediscover() {
                                connector.reconnectNow();
                            }
                        }
                );
            }

            @Override
            public void onActionChanged() {
                if (flags[2] && (cockpit.nitroPressed || cockpit.brakePressed || cockpit.gasPressed)) {
                    pulseHaptic(cockpit.nitroPressed ? 22 : 12);
                }
                if (connected) sendInputFrame();
            }
        });

        connector = new AutoConnector(this, new AutoConnector.Callback() {
            @Override
            public void onStateChanged(String label, boolean isConnected, String transport) {
                connected = isConnected;
                statusLabel = label;
                if (!isConnected) rttMs = -1;
                uiHandler.post(() -> cockpit.updateConnectionStatus(
                        statusLabel, connected, driverLabel, driverOk, gameRunning, rttMs));
            }

            @Override
            public void onMessage(String jsonText) {
                handleServerMessage(jsonText);
            }
        });
    }

    @Override
    protected void onResume() {
        super.onResume();
        applyImmersiveMode();
        gyro.setDisplay(getDisplaySafe());
        switchSteeringMode(cockpit.mode, false);
        connector.start();
        uiHandler.post(pumpRunnable);
    }

    @Override
    public void onConfigurationChanged(Configuration newConfig) {
        super.onConfigurationChanged(newConfig);
        applyImmersiveMode();
        if (gyro != null) gyro.setDisplay(getDisplaySafe());
    }

    @Override
    protected void onPause() {
        super.onPause();
        uiHandler.removeCallbacks(pumpRunnable);
        gyro.disable();
        try {
            connector.sendJson(new JSONObject().put("type", "recenter"));
        } catch (Exception ignored) {}
        connector.stop();
    }

    @SuppressWarnings("deprecation")
    private android.view.Display getDisplaySafe() {
        if (Build.VERSION.SDK_INT >= 30) {
            return getDisplay();
        }
        return getWindowManager().getDefaultDisplay();
    }

    @SuppressWarnings("deprecation")
    private void applyImmersiveMode() {
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            WindowInsetsController ctrl = getWindow().getInsetsController();
            if (ctrl != null) {
                ctrl.hide(WindowInsets.Type.statusBars() | WindowInsets.Type.navigationBars());
                ctrl.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            }
        } else {
            getWindow().getDecorView().setSystemUiVisibility(
                    View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                    | View.SYSTEM_UI_FLAG_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                    | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                    | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
        }
    }

    private void switchSteeringMode(String mode, boolean notifyServer) {
        if ("gyro".equals(mode)) {
            if (params[1] > 75f) params[1] = 35f;
            gyro.enable();
        } else {
            gyro.disable();
            if ("wheel".equals(mode) && params[1] < 60f) params[1] = 90f;
        }
        cockpit.maxWheelAngle = params[1];
        if (notifyServer && connected) {
            try {
                connector.sendJson(new JSONObject()
                        .put("type", "config")
                        .put("mode", mode)
                        .put("max_angle", params[1]));
            } catch (Exception ignored) {}
        }
    }

    private void sendInputFrame() {
        try {
            JSONObject obj = new JSONObject();
            obj.put("type", "input");
            obj.put("steer", cockpit.rawSteer);
            obj.put("is_angle", !"pad".equals(cockpit.mode));
            obj.put("nitro", cockpit.nitroPressed);
            obj.put("brake", cockpit.brakePressed);
            obj.put("gas", cockpit.gasPressed);
            obj.put("camera", cockpit.camPressed);
            obj.put("pause", cockpit.pausePressed);
            obj.put("respawn", cockpit.respawnPressed);
            connector.sendJson(obj);
        } catch (Exception ignored) {}
    }

    private void sendPing() {
        try {
            lastPingSentMs = System.currentTimeMillis();
            connector.sendJson(new JSONObject().put("type", "ping").put("t", lastPingSentMs));
        } catch (Exception ignored) {}
    }

    private void handleServerMessage(String text) {
        try {
            JSONObject msg = new JSONObject(text);
            String type = msg.optString("type");
            if ("hello".equals(type)) {
                JSONObject st = msg.optJSONObject("status");
                if (st != null) {
                    String ds = st.optString("driver_status", "simulation");
                    driverOk = "vigem_ready".equals(ds);
                    driverLabel = driverOk ? "Xbox 360" : "Sim Mode";
                    gameRunning = st.optBoolean("asphalt8_running", false);

                    JSONObject cfg = st.optJSONObject("config");
                    if (cfg != null) {
                        params[0] = (float) cfg.optDouble("sensitivity", params[0]);
                        params[1] = (float) cfg.optDouble("max_angle", params[1]);
                        params[2] = (float) cfg.optDouble("deadzone", params[2]);
                        params[3] = (float) cfg.optDouble("curve_gamma", params[3]);
                        params[4] = (float) cfg.optDouble("smoothing", params[4]);
                        flags[0] = cfg.optBoolean("invert", flags[0]);
                    }
                    flags[1] = st.optBoolean("auto_accelerate", flags[1]);
                    strings[0] = st.optString("layout", strings[0]);
                    uiHandler.post(() -> {
                        cockpit.autoAccelerate = flags[1];
                        cockpit.maxWheelAngle = params[1];
                        cockpit.updateConnectionStatus(statusLabel, connected, driverLabel, driverOk, gameRunning, rttMs);
                    });
                }
            } else if ("pong".equals(type)) {
                long t = msg.optLong("t", 0L);
                if (t > 0L) rttMs = (int) Math.max(1L, System.currentTimeMillis() - t);
                JSONObject tel = msg.optJSONObject("telemetry");
                if (tel != null) {
                    float norm = (float) tel.optDouble("normalized_steer", 0.0);
                    cockpit.setServerSteer(norm);
                }
                if (msg.has("asphalt8_running")) {
                    gameRunning = msg.optBoolean("asphalt8_running", gameRunning);
                }
                uiHandler.post(() -> cockpit.updateConnectionStatus(
                        statusLabel, connected, driverLabel, driverOk, gameRunning, rttMs));
            } else if ("rumble".equals(type) && flags[2]) {
                int strength = Math.max(msg.optInt("large", 0), msg.optInt("small", 0));
                if (strength > 40) pulseHaptic(Math.min(55, strength / 5));
            }
        } catch (Exception ignored) {}
    }

    @SuppressWarnings("deprecation")
    private void pulseHaptic(int ms) {
        if (vibrator == null || !vibrator.hasVibrator()) return;
        if (Build.VERSION.SDK_INT >= 26) {
            vibrator.vibrate(VibrationEffect.createOneShot(ms, VibrationEffect.DEFAULT_AMPLITUDE));
        } else {
            vibrator.vibrate(ms);
        }
    }
}
