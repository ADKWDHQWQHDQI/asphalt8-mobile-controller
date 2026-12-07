/**
 * Interactive multi-touch on-screen steering wheel with smooth auto-return spring.
 * Supports both circular rim twist (atan2 tracking) and horizontal slide styles.
 */
export class WheelSteering {
  constructor(stageEl, wheelSvgEl, onAngleSample) {
    this.stageEl = stageEl;
    this.wheelSvgEl = wheelSvgEl;
    this.onAngleSample = onAngleSample;

    this.active = false;
    this.style = "circular"; // "circular" | "horizontal"
    this.maxAngle = 90;
    this.returnSpeed = 0.25;

    this.angle = 0;
    this.pointerId = null;
    this.dragging = false;
    this.prevPointerAngle = 0;
    this.startX = 0;
    this.startAngle = 0;
    this._raf = null;

    this._onDown = this._handleDown.bind(this);
    this._onMove = this._handleMove.bind(this);
    this._onUp = this._handleUp.bind(this);
    this._tick = this._animate.bind(this);
  }

  enable() {
    if (this.active) return;
    this.active = true;
    this.stageEl.addEventListener("pointerdown", this._onDown);
    this.stageEl.addEventListener("pointermove", this._onMove);
    this.stageEl.addEventListener("pointerup", this._onUp);
    this.stageEl.addEventListener("pointercancel", this._onUp);
    this._raf = requestAnimationFrame(this._tick);
  }

  disable() {
    this.active = false;
    this.dragging = false;
    this.pointerId = null;
    this.angle = 0;
    this._renderWheel();
    this.stageEl.removeEventListener("pointerdown", this._onDown);
    this.stageEl.removeEventListener("pointermove", this._onMove);
    this.stageEl.removeEventListener("pointerup", this._onUp);
    this.stageEl.removeEventListener("pointercancel", this._onUp);
    if (this._raf !== null) {
      cancelAnimationFrame(this._raf);
      this._raf = null;
    }
  }

  setConfig({ maxAngle, returnSpeed, style }) {
    if (typeof maxAngle === "number") this.maxAngle = Math.max(30, Math.min(180, maxAngle));
    if (typeof returnSpeed === "number") this.returnSpeed = Math.max(0.05, Math.min(0.9, returnSpeed));
    if (style === "circular" || style === "horizontal") this.style = style;
  }

  recenter() {
    this.angle = 0;
    this._renderWheel();
    if (this.active) this.onAngleSample(0);
  }

  _pointerAngleDeg(clientX, clientY) {
    const rect = this.stageEl.getBoundingClientRect();
    const cx = rect.left + rect.width / 2;
    const cy = rect.top + rect.height / 2;
    return (Math.atan2(clientY - cy, clientX - cx) * 180) / Math.PI;
  }

  _handleDown(e) {
    if (!this.active || this.pointerId !== null) return;
    this.pointerId = e.pointerId;
    this.dragging = true;
    try {
      this.stageEl.setPointerCapture(e.pointerId);
    } catch (_) {}
    this.prevPointerAngle = this._pointerAngleDeg(e.clientX, e.clientY);
    this.startX = e.clientX;
    this.startAngle = this.angle;
  }

  _handleMove(e) {
    if (!this.active || !this.dragging || e.pointerId !== this.pointerId) return;
    if (this.style === "horizontal") {
      const rect = this.stageEl.getBoundingClientRect();
      const span = Math.max(80, rect.width * 0.42);
      const deltaDeg = ((e.clientX - this.startX) / span) * this.maxAngle;
      this.angle = Math.max(-this.maxAngle, Math.min(this.maxAngle, this.startAngle + deltaDeg));
    } else {
      const curr = this._pointerAngleDeg(e.clientX, e.clientY);
      let delta = curr - this.prevPointerAngle;
      // Unwrap across +/-180 deg seam so continuous turning never jumps.
      if (delta > 180) delta -= 360;
      if (delta < -180) delta += 360;
      this.prevPointerAngle = curr;
      this.angle = Math.max(-this.maxAngle, Math.min(this.maxAngle, this.angle + delta));
    }
    this._renderWheel();
    this.onAngleSample(this.angle);
  }

  _handleUp(e) {
    if (e.pointerId !== this.pointerId) return;
    this.dragging = false;
    this.pointerId = null;
  }

  _renderWheel() {
    if (this.wheelSvgEl) {
      this.wheelSvgEl.style.transform = `rotate(${this.angle.toFixed(1)}deg)`;
    }
  }

  _animate() {
    if (!this.active) return;
    if (!this.dragging && Math.abs(this.angle) > 0.25) {
      this.angle *= 1 - this.returnSpeed;
      if (Math.abs(this.angle) <= 0.35) {
        this.angle = 0;
      }
      this._renderWheel();
      this.onAngleSample(this.angle);
    }
    this._raf = requestAnimationFrame(this._tick);
  }
}
