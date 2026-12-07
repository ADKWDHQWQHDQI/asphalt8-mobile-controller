/**
 * Touch button & analog slider steering mode (zero-sensor fallback).
 */
export class PadSteering {
  constructor(leftBtn, rightBtn, trackEl, thumbEl, onNormalizedSample) {
    this.leftBtn = leftBtn;
    this.rightBtn = rightBtn;
    this.trackEl = trackEl;
    this.thumbEl = thumbEl;
    this.onNormalizedSample = onNormalizedSample;

    this.active = false;
    this.leftDown = false;
    this.rightDown = false;
    this.sliderPointerId = null;
    this.value = 0;

    this._bindEvents();
  }

  enable() {
    this.active = true;
    this.recenter();
  }

  disable() {
    this.active = false;
    this.leftDown = false;
    this.rightDown = false;
    this.sliderPointerId = null;
    this.leftBtn.classList.remove("pressed");
    this.rightBtn.classList.remove("pressed");
    this.recenter();
  }

  recenter() {
    this.value = 0;
    this._updateThumb(0);
    if (this.active) this.onNormalizedSample(0);
  }

  _updateThumb(val) {
    if (!this.thumbEl) return;
    const pct = (val + 1) * 50;
    this.thumbEl.style.left = `calc(${pct.toFixed(1)}% - 24px)`;
  }

  _emitButtons() {
    if (!this.active || this.sliderPointerId !== null) return;
    const v = (this.rightDown ? 1 : 0) - (this.leftDown ? 1 : 0);
    this.value = v;
    this._updateThumb(v);
    this.onNormalizedSample(v);
  }

  _bindEvents() {
    const bindBtn = (el, side) => {
      const setState = (down) => {
        if (side === "left") this.leftDown = down;
        else this.rightDown = down;
        el.classList.toggle("pressed", down);
        this._emitButtons();
      };
      el.addEventListener("pointerdown", (e) => {
        if (!this.active) return;
        try { el.setPointerCapture(e.pointerId); } catch (_) {}
        setState(true);
      });
      const release = () => setState(false);
      el.addEventListener("pointerup", release);
      el.addEventListener("pointercancel", release);
    };

    bindBtn(this.leftBtn, "left");
    bindBtn(this.rightBtn, "right");

    const sampleTrack = (clientX) => {
      const rect = this.trackEl.getBoundingClientRect();
      const rel = ((clientX - rect.left) / Math.max(1, rect.width)) * 2 - 1;
      const clamped = Math.max(-1, Math.min(1, rel));
      this.value = clamped;
      this._updateThumb(clamped);
      if (this.active) this.onNormalizedSample(clamped);
    };

    this.trackEl.addEventListener("pointerdown", (e) => {
      if (!this.active || this.sliderPointerId !== null) return;
      this.sliderPointerId = e.pointerId;
      try { this.trackEl.setPointerCapture(e.pointerId); } catch (_) {}
      sampleTrack(e.clientX);
    });
    this.trackEl.addEventListener("pointermove", (e) => {
      if (e.pointerId !== this.sliderPointerId) return;
      sampleTrack(e.clientX);
    });
    const endSlider = (e) => {
      if (e.pointerId !== this.sliderPointerId) return;
      this.sliderPointerId = null;
      this.recenter();
    };
    this.trackEl.addEventListener("pointerup", endSlider);
    this.trackEl.addEventListener("pointercancel", endSlider);
  }
}
