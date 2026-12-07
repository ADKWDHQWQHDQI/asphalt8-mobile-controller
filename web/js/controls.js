/**
 * Multi-touch PointerEvents manager for racing pedals and utility buttons.
 * Tracks active pointerIds per control so simultaneous touches never conflict.
 */
export class MultiTouchControls {
  constructor(buttonMap, onChange) {
    this.buttonMap = buttonMap; // { actionName: HTMLElement }
    this.onChange = onChange;
    this.haptics = true;
    this.state = {};
    this._pointers = {};

    for (const [action, el] of Object.entries(buttonMap)) {
      this.state[action] = false;
      this._pointers[action] = new Set();
      this._bindButton(action, el);
    }
  }

  setHaptics(enabled) {
    this.haptics = Boolean(enabled);
  }

  _pulseHaptic(ms = 14) {
    if (this.haptics && typeof navigator.vibrate === "function") {
      navigator.vibrate(ms);
    }
  }

  _bindButton(action, el) {
    const updateActive = () => {
      const pressed = this._pointers[action].size > 0;
      if (this.state[action] !== pressed) {
        this.state[action] = pressed;
        el.classList.toggle("pressed", pressed);
        if (pressed) this._pulseHaptic(action === "nitro" ? 20 : 12);
        this.onChange(this.state);
      }
    };

    el.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      try {
        el.setPointerCapture(e.pointerId);
      } catch (_) {}
      this._pointers[action].add(e.pointerId);
      updateActive();
    });

    const release = (e) => {
      if (this._pointers[action].delete(e.pointerId)) {
        updateActive();
      }
    };

    el.addEventListener("pointerup", release);
    el.addEventListener("pointercancel", release);
    el.addEventListener("lostpointercapture", release);
  }

  releaseAll() {
    let changed = false;
    for (const [action, el] of Object.entries(this.buttonMap)) {
      this._pointers[action].clear();
      if (this.state[action]) {
        this.state[action] = false;
        el.classList.remove("pressed");
        changed = true;
      }
    }
    if (changed) this.onChange(this.state);
  }
}
