/**
 * Gyroscope / tilt steering mode using DeviceOrientationEvent.
 * Automatically picks beta vs gamma based on screen orientation angle.
 */
export class GyroSteering {
  constructor(onSample) {
    this.onSample = onSample;
    this.active = false;
    this.zeroOffset = 0;
    this.lastRawAngle = 0;
    this.hasReading = false;
    this._handler = this._onOrientation.bind(this);
  }

  static isSupported() {
    return typeof window !== "undefined" && "DeviceOrientationEvent" in window;
  }

  async enable() {
    if (!GyroSteering.isSupported()) {
      return { ok: false, reason: "DeviceOrientationEvent unavailable" };
    }
    if (typeof DeviceOrientationEvent.requestPermission === "function") {
      try {
        const res = await DeviceOrientationEvent.requestPermission();
        if (res !== "granted") {
          return { ok: false, reason: "Motion sensor permission denied" };
        }
      } catch (err) {
        return { ok: false, reason: String(err) };
      }
    }
    if (!this.active) {
      window.addEventListener("deviceorientation", this._handler, true);
      this.active = true;
    }
    return { ok: true };
  }

  disable() {
    if (this.active) {
      window.removeEventListener("deviceorientation", this._handler, true);
      this.active = false;
    }
  }

  recenter() {
    if (this.hasReading) {
      this.zeroOffset = this.lastRawAngle;
    }
  }

  _extractSteeringTilt(event) {
    const angle =
      (screen.orientation && typeof screen.orientation.angle === "number"
        ? screen.orientation.angle
        : window.orientation) || 0;

    // In landscape orientation on Android, steering tilt (wheel twist) maps to beta.
    // Landscape-primary (90) and landscape-secondary (270 / -90) invert beta polarity.
    if (angle === 90) {
      return typeof event.beta === "number" ? event.beta : 0;
    }
    if (angle === 270 || angle === -90) {
      return typeof event.beta === "number" ? -event.beta : 0;
    }
    if (angle === 180) {
      return typeof event.gamma === "number" ? -event.gamma : 0;
    }
    // Portrait fallback
    return typeof event.gamma === "number" ? event.gamma : 0;
  }

  _onOrientation(event) {
    if (event.beta === null && event.gamma === null) {
      return;
    }
    const raw = this._extractSteeringTilt(event);
    if (!this.hasReading) {
      this.hasReading = true;
      this.zeroOffset = raw;
    }
    this.lastRawAngle = raw;
    const relativeDeg = raw - this.zeroOffset;
    if (this.active) {
      this.onSample(relativeDeg);
    }
  }
}
