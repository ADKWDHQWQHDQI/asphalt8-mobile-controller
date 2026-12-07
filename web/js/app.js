import { GyroSteering } from "/static/js/modes/gyro.js";
import { WheelSteering } from "/static/js/modes/wheel.js";
import { PadSteering } from "/static/js/modes/pad.js";
import { MultiTouchControls } from "/static/js/controls.js";

const $ = (id) => document.getElementById(id);

const els = {
  connDot: $("connDot"),
  connLabel: $("connLabel"),
  rttBadge: $("rttBadge"),
  driverBadge: $("driverBadge"),
  steerFill: $("steerFill"),
  steerRawLabel: $("steerRawLabel"),
  steerOutLabel: $("steerOutLabel"),

  modePills: document.querySelectorAll("[data-mode]"),
  panelGyro: $("panelGyro"),
  panelWheel: $("panelWheel"),
  panelPad: $("panelPad"),
  gyroHorizon: $("gyroHorizon"),
  gyroAngleText: $("gyroAngleText"),
  gyroStatusText: $("gyroStatusText"),
  zeroBtn: $("zeroBtn"),

  wheelStage: $("wheelStage"),
  wheelSvg: $("wheelSvg"),
  wheelAngleText: $("wheelAngleText"),

  padLeft: $("padLeft"),
  padRight: $("padRight"),
  padTrack: $("padTrack"),
  padThumb: $("padThumb"),

  pedalsGrid: $("pedalsGrid"),
  btnNitro: $("btnNitro"),
  btnBrake: $("btnBrake"),
  btnGas: $("btnGas"),
  btnCam: $("btnCam"),
  btnRespawn: $("btnRespawn"),
  btnPause: $("btnPause"),

  btnFullscreen: $("btnFullscreen"),
  btnSettings: $("btnSettings"),
  btnCloseDrawer: $("btnCloseDrawer"),
  drawer: $("drawer"),

  startOverlay: $("startOverlay"),
  startBtn: $("startBtn"),
  secWarn: $("secWarn"),

  presetSelect: $("presetSelect"),
  layoutSelect: $("layoutSelect"),
  wheelStyleSelect: $("wheelStyleSelect"),
  rngSensitivity: $("rngSensitivity"),
  rngMaxAngle: $("rngMaxAngle"),
  rngDeadzone: $("rngDeadzone"),
  rngCurve: $("rngCurve"),
  rngSmoothing: $("rngSmoothing"),
  rngWheelReturn: $("rngWheelReturn"),
  chkInvert: $("chkInvert"),
  chkAutoAccel: $("chkAutoAccel"),
  chkHaptics: $("chkHaptics"),

  valSensitivity: $("valSensitivity"),
  valMaxAngle: $("valMaxAngle"),
  valDeadzone: $("valDeadzone"),
  valCurve: $("valCurve"),
  valSmoothing: $("valSmoothing"),
  valWheelReturn: $("valWheelReturn"),
  savePresetBtn: $("savePresetBtn"),
};

const state = {
  mode: "gyro",
  isAngle: true,
  rawSteer: 0,
  normalizedOut: 0,
  config: {
    deadzone: 0.06,
    max_angle: 35,
    curve_gamma: 1.5,
    sensitivity: 1.05,
    smoothing: 0.25,
    invert: false,
    auto_accelerate: true,
    wheel_return_speed: 0.25,
    haptics: true,
    layout: "type_a",
    wheel_style: "circular",
  },
  ws: null,
  connected: false,
  wakeLock: null,
  lastSendTs: 0,
};

const controls = new MultiTouchControls(
  {
    nitro: els.btnNitro,
    brake: els.btnBrake,
    gas: els.btnGas,
    camera: els.btnCam,
    respawn: els.btnRespawn,
    pause: els.btnPause,
  },
  () => sendInputFrame(true)
);

const gyro = new GyroSteering((deg) => {
  if (state.mode !== "gyro") return;
  state.rawSteer = deg;
  state.isAngle = true;
  els.gyroAngleText.textContent = `${deg >= 0 ? "+" : ""}${deg.toFixed(1)}°`;
  els.gyroHorizon.style.transform = `rotate(${Math.max(-60, Math.min(60, deg)).toFixed(1)}deg)`;
});

const wheel = new WheelSteering(els.wheelStage, els.wheelSvg, (deg) => {
  if (state.mode !== "wheel") return;
  state.rawSteer = deg;
  state.isAngle = true;
  els.wheelAngleText.textContent = `${deg >= 0 ? "+" : ""}${deg.toFixed(0)}°`;
});

const pad = new PadSteering(
  els.padLeft,
  els.padRight,
  els.padTrack,
  els.padThumb,
  (norm) => {
    if (state.mode !== "pad") return;
    state.rawSteer = norm;
    state.isAngle = false;
  }
);

function updateSteerMeter(normValue, rawText) {
  const pct = Math.min(50, Math.abs(normValue) * 50);
  if (normValue >= 0) {
    els.steerFill.style.left = "50%";
    els.steerFill.style.width = `${pct.toFixed(1)}%`;
  } else {
    els.steerFill.style.left = `${(50 - pct).toFixed(1)}%`;
    els.steerFill.style.width = `${pct.toFixed(1)}%`;
  }
  els.steerRawLabel.textContent = rawText;
  els.steerOutLabel.textContent = `Steer ${(normValue * 100).toFixed(0)}%`;
}

function sendWs(payload) {
  if (state.ws && state.ws.readyState === WebSocket.OPEN) {
    state.ws.send(JSON.stringify(payload));
  }
}

function sendInputFrame(immediate = false) {
  const now = performance.now();
  if (!immediate && now - state.lastSendTs < 14) return;
  state.lastSendTs = now;
  sendWs({
    type: "input",
    steer: state.rawSteer,
    is_angle: state.isAngle,
    nitro: controls.state.nitro,
    brake: controls.state.brake,
    gas: controls.state.gas,
    camera: controls.state.camera,
    pause: controls.state.pause,
    respawn: controls.state.respawn,
  });
}

function applyProfileToUi(profile) {
  Object.assign(state.config, profile);
  if (profile.mode) setMode(profile.mode, { syncServer: false });

  els.rngSensitivity.value = state.config.sensitivity;
  els.rngMaxAngle.value = state.config.max_angle;
  els.rngDeadzone.value = Math.round(state.config.deadzone * 100);
  els.rngCurve.value = state.config.curve_gamma;
  els.rngSmoothing.value = Math.round(state.config.smoothing * 100);
  els.rngWheelReturn.value = Math.round((state.config.wheel_return_speed || 0.25) * 100);

  els.chkInvert.checked = Boolean(state.config.invert);
  els.chkAutoAccel.checked = Boolean(state.config.auto_accelerate);
  els.chkHaptics.checked = state.config.haptics !== false;

  if (state.config.layout) els.layoutSelect.value = state.config.layout;
  els.wheelStyleSelect.value = state.config.wheel_style || "circular";

  refreshSliderLabels();
  syncHardwareSettings();
}

function refreshSliderLabels() {
  els.valSensitivity.textContent = `${Number(els.rngSensitivity.value).toFixed(2)}x`;
  els.valMaxAngle.textContent = `${Number(els.rngMaxAngle.value).toFixed(0)}°`;
  els.valDeadzone.textContent = `${els.rngDeadzone.value}%`;
  els.valCurve.textContent = `${Number(els.rngCurve.value).toFixed(2)}`;
  els.valSmoothing.textContent = `${els.rngSmoothing.value}%`;
  els.valWheelReturn.textContent = `${els.rngWheelReturn.value}%`;

  const autoAccel = els.chkAutoAccel.checked;
  els.btnGas.classList.toggle("hidden", autoAccel);
  els.pedalsGrid.classList.toggle("with-gas", !autoAccel);
}

function syncHardwareSettings() {
  controls.setHaptics(els.chkHaptics.checked);
  wheel.setConfig({
    maxAngle: Number(els.rngMaxAngle.value),
    returnSpeed: Number(els.rngWheelReturn.value) / 100,
    style: els.wheelStyleSelect.value,
  });
}

function pushConfigUpdate() {
  refreshSliderLabels();
  syncHardwareSettings();
  const payload = {
    type: "config",
    mode: state.mode,
    sensitivity: Number(els.rngSensitivity.value),
    max_angle: Number(els.rngMaxAngle.value),
    deadzone: Number(els.rngDeadzone.value) / 100,
    curve_gamma: Number(els.rngCurve.value),
    smoothing: Number(els.rngSmoothing.value) / 100,
    wheel_return_speed: Number(els.rngWheelReturn.value) / 100,
    invert: els.chkInvert.checked,
    auto_accelerate: els.chkAutoAccel.checked,
    haptics: els.chkHaptics.checked,
    layout: els.layoutSelect.value,
  };
  Object.assign(state.config, payload);
  sendWs(payload);
}

async function setMode(nextMode, { syncServer = true } = {}) {
  state.mode = nextMode;
  state.rawSteer = 0;
  state.isAngle = nextMode !== "pad";

  els.modePills.forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.mode === nextMode);
  });
  els.panelGyro.classList.toggle("active", nextMode === "gyro");
  els.panelWheel.classList.toggle("active", nextMode === "wheel");
  els.panelPad.classList.toggle("active", nextMode === "pad");

  gyro.disable();
  wheel.disable();
  pad.disable();

  if (nextMode === "gyro") {
    if (Number(els.rngMaxAngle.value) > 75) {
      els.rngMaxAngle.value = 35;
      refreshSliderLabels();
    }
    const res = await gyro.enable();
    els.gyroStatusText.textContent = res.ok
      ? "Tilt phone left/right to steer"
      : `Gyro blocked: ${res.reason}`;
  } else if (nextMode === "wheel") {
    if (Number(els.rngMaxAngle.value) < 60) {
      els.rngMaxAngle.value = 90;
      refreshSliderLabels();
    }
    wheel.setConfig({
      maxAngle: Number(els.rngMaxAngle.value),
      returnSpeed: Number(els.rngWheelReturn.value) / 100,
      style: els.wheelStyleSelect.value,
    });
    wheel.enable();
  } else {
    pad.enable();
  }

  if (syncServer) {
    sendWs({ type: "config", mode: nextMode, max_angle: Number(els.rngMaxAngle.value) });
  }
}

function connectWebSocket() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(`${proto}//${location.host}/ws`);
  state.ws = ws;

  ws.onopen = () => {
    state.connected = true;
    els.connDot.classList.add("online");
    const isUsb = location.hostname === "localhost" || location.hostname === "127.0.0.1";
    els.connLabel.textContent = isUsb ? "USB / Local" : "Wi-Fi WSS";
  };

  ws.onmessage = (event) => {
    try {
      const msg = JSON.parse(event.data);
      if (msg.type === "hello") {
        const status = msg.status;
        if (status.driver_status === "vigem_ready") {
          els.driverBadge.textContent = "Xbox 360";
          els.driverBadge.className = "badge ok";
        } else {
          els.driverBadge.textContent = "Sim Mode";
          els.driverBadge.className = "badge warn";
        }
        if (status.layouts) {
          els.layoutSelect.innerHTML = "";
          for (const [key, label] of Object.entries(status.layouts)) {
            const opt = document.createElement("option");
            opt.value = key;
            opt.textContent = label;
            els.layoutSelect.appendChild(opt);
          }
          els.layoutSelect.value = status.layout || "type_a";
        }
        if (msg.profiles) {
          populatePresets(msg.profiles);
          const activeKey = msg.profiles.active_profile;
          const activeProf = msg.profiles.profiles[activeKey];
          if (activeProf) applyProfileToUi(activeProf);
        }
      } else if (msg.type === "pong") {
        const rtt = Math.max(1, Math.round(performance.now() - msg.t));
        els.rttBadge.textContent = `${rtt} ms`;
        if (msg.telemetry) {
          state.normalizedOut = msg.telemetry.normalized_steer || 0;
          const rawStr =
            state.mode === "pad"
              ? `Pad ${(state.rawSteer * 100).toFixed(0)}%`
              : `${state.rawSteer >= 0 ? "+" : ""}${state.rawSteer.toFixed(1)}°`;
          updateSteerMeter(state.normalizedOut, rawStr);
        }
      } else if (msg.type === "profile_ack" && msg.profile) {
        applyProfileToUi(msg.profile);
      } else if (msg.type === "rumble") {
        if (els.chkHaptics.checked && typeof navigator.vibrate === "function") {
          const strength = Math.max(msg.large || 0, msg.small || 0);
          if (strength > 40) navigator.vibrate(Math.min(55, Math.round(strength / 5)));
        }
      }
    } catch (_) {}
  };

  ws.onclose = () => {
    state.connected = false;
    els.connDot.classList.remove("online");
    els.connLabel.textContent = "Reconnecting…";
    controls.releaseAll();
    setTimeout(connectWebSocket, 1200);
  };
}

function populatePresets(profileData) {
  els.presetSelect.innerHTML = "";
  for (const [key, prof] of Object.entries(profileData.profiles || {})) {
    const opt = document.createElement("option");
    opt.value = key;
    opt.textContent = prof.label || key;
    els.presetSelect.appendChild(opt);
  }
  if (profileData.active_profile) {
    els.presetSelect.value = profileData.active_profile;
  }
}

async function enterFullscreenAndLock() {
  try {
    if (!document.fullscreenElement && document.documentElement.requestFullscreen) {
      await document.documentElement.requestFullscreen();
    }
  } catch (_) {}
  try {
    if (screen.orientation && screen.orientation.lock) {
      await screen.orientation.lock("landscape");
    }
  } catch (_) {}
  try {
    if ("wakeLock" in navigator) {
      state.wakeLock = await navigator.wakeLock.request("screen");
    }
  } catch (_) {}
}

document.addEventListener("visibilitychange", async () => {
  if (document.visibilityState === "hidden") {
    controls.releaseAll();
    sendWs({ type: "recenter" });
  } else if ("wakeLock" in navigator && state.wakeLock !== null) {
    try {
      state.wakeLock = await navigator.wakeLock.request("screen");
    } catch (_) {}
  }
});

// UI Wiring
els.modePills.forEach((btn) => {
  btn.addEventListener("click", () => setMode(btn.dataset.mode));
});

els.zeroBtn.addEventListener("click", () => {
  gyro.recenter();
  wheel.recenter();
  pad.recenter();
  state.rawSteer = 0;
  sendWs({ type: "recenter" });
});

els.btnFullscreen.addEventListener("click", enterFullscreenAndLock);
els.btnSettings.addEventListener("click", () => els.drawer.classList.add("open"));
els.btnCloseDrawer.addEventListener("click", () => els.drawer.classList.remove("open"));

els.presetSelect.addEventListener("change", () => {
  sendWs({ type: "profile", name: els.presetSelect.value });
});

[
  els.rngSensitivity,
  els.rngMaxAngle,
  els.rngDeadzone,
  els.rngCurve,
  els.rngSmoothing,
  els.rngWheelReturn,
  els.chkInvert,
  els.chkAutoAccel,
  els.chkHaptics,
  els.layoutSelect,
  els.wheelStyleSelect,
].forEach((input) => {
  input.addEventListener("input", pushConfigUpdate);
  input.addEventListener("change", pushConfigUpdate);
});

els.savePresetBtn.addEventListener("click", async () => {
  const name = window.prompt("Preset name:", `Custom ${state.mode}`);
  if (!name) return;
  const res = await fetch("/api/profiles/save", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name,
      label: name,
      settings: {
        mode: state.mode,
        sensitivity: Number(els.rngSensitivity.value),
        max_angle: Number(els.rngMaxAngle.value),
        deadzone: Number(els.rngDeadzone.value) / 100,
        curve_gamma: Number(els.rngCurve.value),
        smoothing: Number(els.rngSmoothing.value) / 100,
        wheel_return_speed: Number(els.rngWheelReturn.value) / 100,
        invert: els.chkInvert.checked,
        auto_accelerate: els.chkAutoAccel.checked,
        haptics: els.chkHaptics.checked,
      },
    }),
  });
  if (res.ok) {
    const data = await res.json();
    populatePresets(data.profiles);
  }
});

els.startBtn.addEventListener("click", async () => {
  await enterFullscreenAndLock();
  await setMode(state.mode);
  els.startOverlay.classList.add("hidden");
});

if (!window.isSecureContext) {
  els.secWarn.classList.remove("hidden");
  els.secWarn.innerHTML =
    `<strong>Insecure HTTP detected:</strong> Android blocks Gyroscope over plain HTTP LAN IP. ` +
    `Use <a href="/pair" style="color:#38bdf8">Wi-Fi HTTPS Setup (/pair)</a> or USB <code>adb reverse</code> at <code>http://localhost:8000</code>. ` +
    `(On-Screen Wheel &amp; Pad still work!)`;
}

// 60Hz input pump + 5Hz ping RTT check
setInterval(() => {
  if (state.connected) {
    sendInputFrame(false);
    const rawStr =
      state.mode === "pad"
        ? `Pad ${(state.rawSteer * 100).toFixed(0)}%`
        : `${state.rawSteer >= 0 ? "+" : ""}${state.rawSteer.toFixed(1)}°`;
    updateSteerMeter(state.normalizedOut, rawStr);
  }
}, 16);

setInterval(() => {
  if (state.connected) {
    sendWs({ type: "ping", t: performance.now() });
  }
}, 200);

refreshSliderLabels();
connectWebSocket();
