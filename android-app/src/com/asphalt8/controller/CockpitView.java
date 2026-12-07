package com.asphalt8.controller;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Shader;
import android.util.AttributeSet;
import android.view.MotionEvent;
import android.view.View;

import java.util.HashMap;
import java.util.Map;

/**
 * Hardware-accelerated multi-touch racing cockpit View.
 * Renders Gyro horizon, Interactive On-Screen Steering Wheel (with spring auto-return),
 * Touch Pad/Slider, and independent multi-touch Nitro / Brake / Gas / Utility controls.
 */
public final class CockpitView extends View {
    public interface Listener {
        void onModeSelected(String mode);
        void onRecenter();
        void onOpenSettings();
        void onActionChanged();
    }

    public String mode = "gyro"; // "gyro" | "wheel" | "pad"
    public String wheelStyle = "circular"; // "circular" | "horizontal"
    public float maxWheelAngle = 90f;
    public float wheelReturnSpeed = 0.25f;
    public boolean autoAccelerate = true;

    public float rawSteer = 0f;
    public float serverNormSteer = 0f;

    public boolean nitroPressed = false;
    public boolean brakePressed = false;
    public boolean gasPressed = false;
    public boolean camPressed = false;
    public boolean respawnPressed = false;
    public boolean pausePressed = false;

    private String statusText = "Searching PC...";
    private boolean connected = false;
    private String driverLabel = "Sim";
    private boolean driverOk = false;
    private boolean gameRunning = false;
    private int rttMs = -1;

    private Listener listener;

    private final Paint bgPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint cardPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint borderPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint textPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint mutedPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint accentPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint redPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);

    // Hit rectangles updated in onSizeChanged / draw
    private final RectF pillGyro = new RectF();
    private final RectF pillWheel = new RectF();
    private final RectF pillPad = new RectF();
    private final RectF btnSettings = new RectF();
    private final RectF leftZone = new RectF();
    private final RectF btnZero = new RectF();
    private final RectF padLeftRect = new RectF();
    private final RectF padRightRect = new RectF();
    private final RectF padSliderRect = new RectF();
    private final RectF btnCam = new RectF();
    private final RectF btnRespawn = new RectF();
    private final RectF btnPause = new RectF();
    private final RectF btnBrake = new RectF();
    private final RectF btnNitro = new RectF();
    private final RectF btnGas = new RectF();

    // Multi-touch pointer tracking
    private final Map<Integer, String> pointerOwners = new HashMap<>();
    private Integer wheelPointerId = null;
    private float prevWheelPointerDeg = 0f;
    private float wheelStartX = 0f;
    private float wheelStartAngle = 0f;
    private Integer sliderPointerId = null;
    private boolean padLeftDown = false;
    private boolean padRightDown = false;

    public CockpitView(Context context) {
        this(context, null);
    }

    public CockpitView(Context context, AttributeSet attrs) {
        super(context, attrs);
        initPaints();
    }

    public void setListener(Listener listener) {
        this.listener = listener;
    }

    public void updateConnectionStatus(String text, boolean isConnected, String drvLabel, boolean drvOk, boolean gameRun, int rtt) {
        this.statusText = text;
        this.connected = isConnected;
        this.driverLabel = drvLabel;
        this.driverOk = drvOk;
        this.gameRunning = gameRun;
        this.rttMs = rtt;
        postInvalidateOnAnimation();
    }

    public void setGyroDegrees(float deg) {
        if ("gyro".equals(mode)) {
            this.rawSteer = deg;
            postInvalidateOnAnimation();
        }
    }

    public void setServerSteer(float norm) {
        this.serverNormSteer = norm;
        postInvalidateOnAnimation();
    }

    private void initPaints() {
        cardPaint.setColor(0xFF111827);
        borderPaint.setColor(0xFF28354F);
        borderPaint.setStyle(Paint.Style.STROKE);
        borderPaint.setStrokeWidth(3f);

        textPaint.setColor(0xFFF1F5F9);
        textPaint.setFakeBoldText(true);

        mutedPaint.setColor(0xFF94A3B8);
        accentPaint.setColor(0xFF38BDF8);
        redPaint.setColor(0xFFEF4444);
    }

    @Override
    protected void onSizeChanged(int w, int h, int oldw, int oldh) {
        super.onSizeChanged(w, h, oldw, oldh);
        bgPaint.setShader(new LinearGradient(0, 0, 0, h, 0xFF10192D, 0xFF070A10, Shader.TileMode.CLAMP));

        float pad = h * 0.028f;
        float topH = Math.max(88f, h * 0.135f);

        // Mode & settings pills on top right
        float btnW = w * 0.088f;
        float pillH = topH - 16f;
        float rx = w - pad;
        btnSettings.set(rx - btnW * 0.85f, pad + 8f, rx, pad + 8f + pillH);
        rx = btnSettings.left - 10f;
        pillPad.set(rx - btnW, pad + 8f, rx, pad + 8f + pillH);
        rx = pillPad.left - 8f;
        pillWheel.set(rx - btnW, pad + 8f, rx, pad + 8f + pillH);
        rx = pillWheel.left - 8f;
        pillGyro.set(rx - btnW, pad + 8f, rx, pad + 8f + pillH);

        float bodyTop = pad + topH + pad * 0.8f;
        float bodyBottom = h - pad;
        float midX = w * 0.53f;

        leftZone.set(pad, bodyTop, midX - pad * 0.5f, bodyBottom);
        float zW = leftZone.width();
        float zH = leftZone.height();
        btnZero.set(leftZone.centerX() - zW * 0.28f, bodyBottom - zH * 0.17f,
                leftZone.centerX() + zW * 0.28f, bodyBottom - zH * 0.04f);

        float padTop = leftZone.top + pad;
        float sliderH = zH * 0.2f;
        float arrowBottom = bodyBottom - sliderH - pad * 1.4f;
        padLeftRect.set(leftZone.left + pad, padTop, leftZone.centerX() - pad * 0.4f, arrowBottom);
        padRightRect.set(leftZone.centerX() + pad * 0.4f, padTop, leftZone.right - pad, arrowBottom);
        padSliderRect.set(leftZone.left + pad, arrowBottom + pad * 0.7f, leftZone.right - pad, bodyBottom - pad);

        // Right zone: utility row + big pedals
        float rLeft = midX + pad * 0.5f;
        float rRight = w - pad;
        float utilH = Math.max(72f, zH * 0.145f);
        float uW = (rRight - rLeft - pad * 2f) / 3f;
        btnCam.set(rLeft, bodyTop, rLeft + uW, bodyTop + utilH);
        btnRespawn.set(rLeft + uW + pad, bodyTop, rLeft + uW * 2f + pad, bodyTop + utilH);
        btnPause.set(rLeft + uW * 2f + pad * 2f, bodyTop, rRight, bodyTop + utilH);

        layoutPedals(rLeft, bodyTop + utilH + pad, rRight, bodyBottom, pad);
    }

    private void layoutPedals(float rLeft, float pTop, float rRight, float pBottom, float pad) {
        if (autoAccelerate) {
            float pW = (rRight - rLeft - pad) / 2f;
            btnBrake.set(rLeft, pTop, rLeft + pW, pBottom);
            btnNitro.set(rLeft + pW + pad, pTop, rRight, pBottom);
            btnGas.setEmpty();
        } else {
            float pW = (rRight - rLeft - pad * 2f) / 3f;
            btnBrake.set(rLeft, pTop, rLeft + pW, pBottom);
            btnNitro.set(rLeft + pW + pad, pTop, rLeft + pW * 2f + pad, pBottom);
            btnGas.set(rLeft + pW * 2f + pad * 2f, pTop, rRight, pBottom);
        }
    }

    @Override
    protected void onDraw(Canvas c) {
        super.onDraw(c);
        int w = getWidth();
        int h = getHeight();
        c.drawRect(0, 0, w, h, bgPaint);

        float pad = h * 0.028f;
        float topH = Math.max(88f, h * 0.135f);
        layoutPedals(btnCam.left, btnCam.bottom + pad, btnPause.right, h - pad, pad);

        // Auto-return spring for Wheel mode when finger released
        if ("wheel".equals(mode) && wheelPointerId == null && Math.abs(rawSteer) > 0.25f) {
            rawSteer *= (1f - wheelReturnSpeed);
            if (Math.abs(rawSteer) <= 0.35f) rawSteer = 0f;
            postInvalidateOnAnimation();
        }

        drawTopBar(c, w, pad, topH);
        drawLeftSteeringZone(c);
        drawRightActionZone(c);
    }

    private void drawTopBar(Canvas c, int w, float pad, float topH) {
        RectF bar = new RectF(pad, pad, w - pad, pad + topH);
        c.drawRoundRect(bar, 22f, 22f, cardPaint);
        c.drawRoundRect(bar, 22f, 22f, borderPaint);

        // Connection status dot + label
        fillPaint.setColor(connected ? 0xFF22C55E : 0xFFEF4444);
        c.drawCircle(bar.left + 28f, bar.centerY(), 11f, fillPaint);

        textPaint.setTextSize(topH * 0.27f);
        textPaint.setTextAlign(Paint.Align.LEFT);
        String line = statusText + (rttMs >= 0 ? "  (" + rttMs + " ms)" : "");
        c.drawText(line, bar.left + 50f, bar.centerY() - 6f, textPaint);

        mutedPaint.setTextSize(topH * 0.22f);
        mutedPaint.setTextAlign(Paint.Align.LEFT);
        String sub = (driverOk ? "Xbox 360 OK" : driverLabel) + "  •  " + (gameRunning ? "Asphalt 8 Active" : "Waiting for Asphalt 8");
        c.drawText(sub, bar.left + 50f, bar.centerY() + topH * 0.24f, mutedPaint);

        // Center steering bar
        float meterLeft = bar.left + w * 0.30f;
        float meterRight = pillGyro.left - 18f;
        if (meterRight - meterLeft > 90f) {
            RectF meter = new RectF(meterLeft, bar.centerY() - 9f, meterRight, bar.centerY() + 9f);
            fillPaint.setColor(0xFF070A10);
            c.drawRoundRect(meter, 9f, 9f, fillPaint);
            c.drawRoundRect(meter, 9f, 9f, borderPaint);

            float cx = meter.centerX();
            float half = meter.width() * 0.5f;
            float fillW = Math.min(half, Math.abs(serverNormSteer) * half);
            fillPaint.setColor(0xFF38BDF8);
            if (serverNormSteer >= 0) {
                c.drawRoundRect(cx, meter.top + 2f, cx + fillW, meter.bottom - 2f, 6f, 6f, fillPaint);
            } else {
                c.drawRoundRect(cx - fillW, meter.top + 2f, cx, meter.bottom - 2f, 6f, 6f, fillPaint);
            }
        }

        drawPill(c, pillGyro, "Gyro", "gyro".equals(mode));
        drawPill(c, pillWheel, "Wheel", "wheel".equals(mode));
        drawPill(c, pillPad, "Pad", "pad".equals(mode));
        drawPill(c, btnSettings, "⚙", false);
    }

    private void drawPill(Canvas c, RectF r, String label, boolean active) {
        fillPaint.setColor(active ? 0xFF0284C7 : 0xFF182235);
        c.drawRoundRect(r, 16f, 16f, fillPaint);
        borderPaint.setColor(active ? 0xFF38BDF8 : 0xFF28354F);
        c.drawRoundRect(r, 16f, 16f, borderPaint);
        borderPaint.setColor(0xFF28354F);

        textPaint.setTextSize(r.height() * 0.38f);
        textPaint.setTextAlign(Paint.Align.CENTER);
        c.drawText(label, r.centerX(), r.centerY() + textPaint.getTextSize() * 0.35f, textPaint);
    }

    private void drawLeftSteeringZone(Canvas c) {
        c.drawRoundRect(leftZone, 28f, 28f, cardPaint);
        c.drawRoundRect(leftZone, 28f, 28f, borderPaint);

        if ("gyro".equals(mode)) {
            float cx = leftZone.centerX();
            float cy = leftZone.centerY() - leftZone.height() * 0.08f;
            float radius = Math.min(leftZone.width(), leftZone.height() * 0.72f) * 0.38f;

            fillPaint.setColor(0xFF0B111E);
            c.drawCircle(cx, cy, radius, fillPaint);
            borderPaint.setStrokeWidth(5f);
            c.drawCircle(cx, cy, radius, borderPaint);
            borderPaint.setStrokeWidth(3f);

            c.save();
            float clampDeg = Math.max(-65f, Math.min(65f, rawSteer));
            c.rotate(clampDeg, cx, cy);
            accentPaint.setStrokeWidth(7f);
            c.drawLine(cx - radius * 0.78f, cy, cx + radius * 0.78f, cy, accentPaint);
            c.restore();

            textPaint.setTextSize(radius * 0.42f);
            textPaint.setTextAlign(Paint.Align.CENTER);
            c.drawText(String.format("%+.1f°", rawSteer), cx, cy + textPaint.getTextSize() * 0.35f, textPaint);

            mutedPaint.setTextSize(radius * 0.18f);
            mutedPaint.setTextAlign(Paint.Align.CENTER);
            c.drawText("Tilt phone to steer", cx, cy + radius * 0.52f, mutedPaint);

            drawPill(c, btnZero, "Recenter / Zero Gyro", false);
        } else if ("wheel".equals(mode)) {
            float cx = leftZone.centerX();
            float cy = leftZone.centerY();
            float radius = Math.min(leftZone.width(), leftZone.height()) * 0.38f;

            c.save();
            c.rotate(rawSteer, cx, cy);

            // Steering wheel outer rim
            Paint rimPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
            rimPaint.setStyle(Paint.Style.STROKE);
            rimPaint.setStrokeWidth(radius * 0.24f);
            rimPaint.setColor(0xFF1E293B);
            c.drawCircle(cx, cy, radius, rimPaint);

            rimPaint.setStrokeWidth(4f);
            rimPaint.setColor(0xFF475569);
            c.drawCircle(cx, cy, radius + radius * 0.12f, rimPaint);

            // 12 o'clock red center stripe
            c.drawRect(cx - radius * 0.08f, cy - radius - radius * 0.12f,
                    cx + radius * 0.08f, cy - radius + radius * 0.12f, redPaint);

            // Spokes
            Paint spokePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
            spokePaint.setColor(0xFF334155);
            spokePaint.setStrokeWidth(radius * 0.16f);
            c.drawLine(cx - radius * 0.9f, cy, cx + radius * 0.9f, cy, spokePaint);
            c.drawLine(cx, cy, cx, cy + radius * 0.9f, spokePaint);

            // Center hub
            fillPaint.setColor(0xFF0F172A);
            c.drawCircle(cx, cy, radius * 0.34f, fillPaint);
            accentPaint.setStyle(Paint.Style.STROKE);
            accentPaint.setStrokeWidth(5f);
            c.drawCircle(cx, cy, radius * 0.34f, accentPaint);
            accentPaint.setStyle(Paint.Style.FILL);
            c.restore();

            textPaint.setTextSize(radius * 0.26f);
            textPaint.setTextAlign(Paint.Align.CENTER);
            c.drawText(String.format("%+.0f°", rawSteer), cx, cy + textPaint.getTextSize() * 0.35f, textPaint);
        } else {
            drawDriveButton(c, padLeftRect, "◀", "LEFT", padLeftDown, 0xFF0284C7, 0xFF182235);
            drawDriveButton(c, padRightRect, "▶", "RIGHT", padRightDown, 0xFF0284C7, 0xFF182235);

            fillPaint.setColor(0xFF0A101B);
            c.drawRoundRect(padSliderRect, 18f, 18f, fillPaint);
            c.drawRoundRect(padSliderRect, 18f, 18f, borderPaint);

            float thumbW = padSliderRect.width() * 0.14f;
            float thumbCx = padSliderRect.centerX() + rawSteer * (padSliderRect.width() * 0.5f - thumbW * 0.5f);
            fillPaint.setColor(0xFF38BDF8);
            c.drawRoundRect(thumbCx - thumbW * 0.5f, padSliderRect.top + 8f,
                    thumbCx + thumbW * 0.5f, padSliderRect.bottom - 8f, 12f, 12f, fillPaint);
        }
    }

    private void drawRightActionZone(Canvas c) {
        drawPill(c, btnCam, "CAM (Y)", camPressed);
        drawPill(c, btnRespawn, "RESPAWN", respawnPressed);
        drawPill(c, btnPause, "PAUSE", pausePressed);

        drawDriveButton(c, btnBrake, "BRAKE / DRIFT", "Tap to Drift", brakePressed, 0xFFEF4444, 0xFF5F1317);
        drawDriveButton(c, btnNitro, "NITRO", "Tap / Double-Tap", nitroPressed, 0xFF06B6D4, 0xFF0D4E63);
        if (!autoAccelerate && !btnGas.isEmpty()) {
            drawDriveButton(c, btnGas, "GAS", "Manual", gasPressed, 0xFF22C55E, 0xFF144B2A);
        }
    }

    private void drawDriveButton(Canvas c, RectF r, String title, String sub, boolean pressed, int activeCol, int idleCol) {
        fillPaint.setColor(pressed ? activeCol : idleCol);
        c.drawRoundRect(r, 26f, 26f, fillPaint);
        borderPaint.setColor(pressed ? 0xFFFFFFFF : activeCol);
        borderPaint.setStrokeWidth(pressed ? 5f : 3f);
        c.drawRoundRect(r, 26f, 26f, borderPaint);
        borderPaint.setColor(0xFF28354F);
        borderPaint.setStrokeWidth(3f);

        textPaint.setTextSize(Math.min(48f, r.width() * 0.16f));
        textPaint.setTextAlign(Paint.Align.CENTER);
        c.drawText(title, r.centerX(), r.centerY(), textPaint);

        mutedPaint.setTextSize(Math.min(28f, r.width() * 0.095f));
        mutedPaint.setTextAlign(Paint.Align.CENTER);
        c.drawText(sub, r.centerX(), r.centerY() + textPaint.getTextSize() * 0.9f, mutedPaint);
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        int action = event.getActionMasked();
        int idx = event.getActionIndex();
        int pid = event.getPointerId(idx);

        switch (action) {
            case MotionEvent.ACTION_DOWN:
            case MotionEvent.ACTION_POINTER_DOWN: {
                float x = event.getX(idx);
                float y = event.getY(idx);
                handlePointerDown(pid, x, y);
                break;
            }
            case MotionEvent.ACTION_MOVE: {
                for (int i = 0; i < event.getPointerCount(); i++) {
                    handlePointerMove(event.getPointerId(i), event.getX(i), event.getY(i));
                }
                break;
            }
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_POINTER_UP:
            case MotionEvent.ACTION_CANCEL: {
                handlePointerUp(pid);
                break;
            }
        }
        invalidate();
        return true;
    }

    private void handlePointerDown(int pid, float x, float y) {
        if (pillGyro.contains(x, y)) {
            selectMode("gyro");
            return;
        }
        if (pillWheel.contains(x, y)) {
            selectMode("wheel");
            return;
        }
        if (pillPad.contains(x, y)) {
            selectMode("pad");
            return;
        }
        if (btnSettings.contains(x, y)) {
            if (listener != null) listener.onOpenSettings();
            return;
        }

        if ("gyro".equals(mode) && btnZero.contains(x, y)) {
            if (listener != null) listener.onRecenter();
            return;
        }

        if ("wheel".equals(mode) && leftZone.contains(x, y) && wheelPointerId == null) {
            wheelPointerId = pid;
            prevWheelPointerDeg = pointerAngleDeg(x, y);
            wheelStartX = x;
            wheelStartAngle = rawSteer;
            pointerOwners.put(pid, "wheel");
            return;
        }

        if ("pad".equals(mode)) {
            if (padLeftRect.contains(x, y)) {
                pointerOwners.put(pid, "pad_left");
                recomputePadButtons();
                return;
            }
            if (padRightRect.contains(x, y)) {
                pointerOwners.put(pid, "pad_right");
                recomputePadButtons();
                return;
            }
            if (padSliderRect.contains(x, y) && sliderPointerId == null) {
                sliderPointerId = pid;
                pointerOwners.put(pid, "pad_slider");
                updateSlider(x);
                return;
            }
        }

        String actionTarget = hitActionButton(x, y);
        if (actionTarget != null) {
            pointerOwners.put(pid, actionTarget);
            recomputeActions();
        }
    }

    private void handlePointerMove(int pid, float x, float y) {
        String owner = pointerOwners.get(pid);
        if ("wheel".equals(owner) && "wheel".equals(mode)) {
            if ("horizontal".equals(wheelStyle)) {
                float span = Math.max(120f, leftZone.width() * 0.42f);
                float delta = ((x - wheelStartX) / span) * maxWheelAngle;
                rawSteer = Math.max(-maxWheelAngle, Math.min(maxWheelAngle, wheelStartAngle + delta));
            } else {
                float curr = pointerAngleDeg(x, y);
                float delta = curr - prevWheelPointerDeg;
                if (delta > 180f) delta -= 360f;
                if (delta < -180f) delta += 360f;
                prevWheelPointerDeg = curr;
                rawSteer = Math.max(-maxWheelAngle, Math.min(maxWheelAngle, rawSteer + delta));
            }
        } else if ("pad_slider".equals(owner) && "pad".equals(mode)) {
            updateSlider(x);
        }
    }

    private void handlePointerUp(int pid) {
        String owner = pointerOwners.remove(pid);
        if (owner == null) return;
        if ("wheel".equals(owner)) {
            wheelPointerId = null;
        } else if ("pad_slider".equals(owner)) {
            sliderPointerId = null;
            rawSteer = 0f;
        } else if ("pad_left".equals(owner) || "pad_right".equals(owner)) {
            recomputePadButtons();
        } else {
            recomputeActions();
        }
    }

    private void selectMode(String next) {
        mode = next;
        rawSteer = 0f;
        wheelPointerId = null;
        sliderPointerId = null;
        padLeftDown = false;
        padRightDown = false;
        if (listener != null) listener.onModeSelected(next);
    }

    private String hitActionButton(float x, float y) {
        if (btnNitro.contains(x, y)) return "nitro";
        if (btnBrake.contains(x, y)) return "brake";
        if (!autoAccelerate && btnGas.contains(x, y)) return "gas";
        if (btnCam.contains(x, y)) return "cam";
        if (btnRespawn.contains(x, y)) return "respawn";
        if (btnPause.contains(x, y)) return "pause";
        return null;
    }

    private void recomputePadButtons() {
        padLeftDown = pointerOwners.containsValue("pad_left");
        padRightDown = pointerOwners.containsValue("pad_right");
        if (sliderPointerId == null && "pad".equals(mode)) {
            rawSteer = (padRightDown ? 1f : 0f) - (padLeftDown ? 1f : 0f);
        }
    }

    private void updateSlider(float x) {
        float rel = ((x - padSliderRect.left) / Math.max(1f, padSliderRect.width())) * 2f - 1f;
        rawSteer = Math.max(-1f, Math.min(1f, rel));
    }

    private void recomputeActions() {
        boolean n = pointerOwners.containsValue("nitro");
        boolean b = pointerOwners.containsValue("brake");
        boolean g = pointerOwners.containsValue("gas");
        boolean c = pointerOwners.containsValue("cam");
        boolean r = pointerOwners.containsValue("respawn");
        boolean p = pointerOwners.containsValue("pause");
        boolean changed = (n != nitroPressed || b != brakePressed || g != gasPressed
                || c != camPressed || r != respawnPressed || p != pausePressed);
        nitroPressed = n;
        brakePressed = b;
        gasPressed = g;
        camPressed = c;
        respawnPressed = r;
        pausePressed = p;
        if (changed && listener != null) listener.onActionChanged();
    }

    private float pointerAngleDeg(float x, float y) {
        return (float) Math.toDegrees(Math.atan2(y - leftZone.centerY(), x - leftZone.centerX()));
    }
}
