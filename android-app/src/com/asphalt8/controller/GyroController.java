package com.asphalt8.controller;

import android.content.Context;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.view.Display;
import android.view.Surface;

/**
 * Hardware IMU tilt-steering sensor using Game Rotation Vector (no magnetic interference),
 * with automatic fallback to Accelerometer gravity tilt.
 */
public final class GyroController implements SensorEventListener {
    public interface Listener {
        void onTiltDegrees(float relativeDeg);
    }

    private final SensorManager sensorManager;
    private final Sensor gameRotSensor;
    private final Sensor rotSensor;
    private final Sensor accelSensor;
    private final Listener listener;
    private final float[] rotMatrix = new float[9];

    private Display display;
    private boolean active = false;
    private boolean hasReading = false;
    private float zeroOffsetDeg = 0f;
    private float lastRawDeg = 0f;

    public GyroController(Context context, Display display, Listener listener) {
        this.sensorManager = (SensorManager) context.getSystemService(Context.SENSOR_SERVICE);
        this.display = display;
        this.listener = listener;
        this.gameRotSensor = sensorManager != null
                ? sensorManager.getDefaultSensor(Sensor.TYPE_GAME_ROTATION_VECTOR) : null;
        this.rotSensor = sensorManager != null
                ? sensorManager.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR) : null;
        this.accelSensor = sensorManager != null
                ? sensorManager.getDefaultSensor(Sensor.TYPE_ACCELEROMETER) : null;
    }

    public void setDisplay(Display display) {
        this.display = display;
    }

    public boolean isSupported() {
        return gameRotSensor != null || rotSensor != null || accelSensor != null;
    }

    public void enable() {
        if (active || sensorManager == null) return;
        Sensor chosen = gameRotSensor != null ? gameRotSensor
                : (rotSensor != null ? rotSensor : accelSensor);
        if (chosen != null) {
            sensorManager.registerListener(this, chosen, SensorManager.SENSOR_DELAY_GAME);
            active = true;
        }
    }

    public void disable() {
        if (!active || sensorManager == null) return;
        sensorManager.unregisterListener(this);
        active = false;
    }

    public void recenter() {
        if (hasReading) {
            zeroOffsetDeg = lastRawDeg;
        }
    }

    @Override
    public void onSensorChanged(SensorEvent event) {
        float gy;
        if (event.sensor.getType() == Sensor.TYPE_GAME_ROTATION_VECTOR
                || event.sensor.getType() == Sensor.TYPE_ROTATION_VECTOR) {
            SensorManager.getRotationMatrixFromVector(rotMatrix, event.values);
            // Row 2 of R is world Up vector expressed in device frame; R[7] is Up along device +Y.
            gy = Math.max(-1f, Math.min(1f, rotMatrix[7]));
        } else {
            float gNorm = (float) Math.sqrt(
                    event.values[0] * event.values[0]
                    + event.values[1] * event.values[1]
                    + event.values[2] * event.values[2]);
            if (gNorm < 1e-3f) return;
            gy = Math.max(-1f, Math.min(1f, event.values[1] / gNorm));
        }

        int rot = display != null ? display.getRotation() : Surface.ROTATION_90;
        if (rot == Surface.ROTATION_270) {
            gy = -gy;
        } else if (rot == Surface.ROTATION_0) {
            // Portrait fallback: use X component if held upright
            if (event.sensor.getType() == Sensor.TYPE_ACCELEROMETER) {
                float gNorm = Math.max(1f, (float) Math.sqrt(
                        event.values[0] * event.values[0]
                        + event.values[1] * event.values[1]
                        + event.values[2] * event.values[2]));
                gy = -event.values[0] / gNorm;
            } else {
                gy = Math.max(-1f, Math.min(1f, rotMatrix[6]));
            }
        }

        float deg = (float) Math.toDegrees(Math.asin(gy));
        if (!hasReading) {
            hasReading = true;
            zeroOffsetDeg = deg;
        }
        lastRawDeg = deg;
        if (active) {
            listener.onTiltDegrees(deg - zeroOffsetDeg);
        }
    }

    @Override
    public void onAccuracyChanged(Sensor sensor, int accuracy) {}
}
