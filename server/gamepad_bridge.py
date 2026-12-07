"""Virtual Xbox 360 gamepad bridge with ViGEmBus support and dry-run fallback."""

from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from server.steering_math import (
    SteeringConfig,
    SteeringProcessor,
    to_xinput_axis,
    to_xinput_trigger,
)


# XUSB bitmasks matching ViGEm / XInput specification (allows mock testing without driver).
XUSB_BUTTONS: dict[str, int] = {
    "DPAD_UP": 0x0001,
    "DPAD_DOWN": 0x0002,
    "DPAD_LEFT": 0x0004,
    "DPAD_RIGHT": 0x0008,
    "START": 0x0010,
    "BACK": 0x0020,
    "LEFT_THUMB": 0x0040,
    "RIGHT_THUMB": 0x0080,
    "LB": 0x0100,
    "RB": 0x0200,
    "GUIDE": 0x0400,
    "A": 0x1000,
    "B": 0x2000,
    "X": 0x4000,
    "Y": 0x8000,
}

# Asphalt 8 controller preset layouts mapped to Xbox 360 controls.
BUTTON_LAYOUTS: dict[str, dict[str, str]] = {
    "type_a": {
        "label": "Xbox Type A (Nitro=A, Drift=LT, Gas=RT)",
        "nitro": "A",
        "brake": "LT",
        "gas": "RT",
        "camera": "Y",
        "pause": "START",
        "respawn": "BACK",
    },
    "type_b": {
        "label": "Xbox Type B (Nitro=RT, Drift=LT, Gas=A)",
        "nitro": "RT",
        "brake": "LT",
        "gas": "A",
        "camera": "Y",
        "pause": "START",
        "respawn": "BACK",
    },
    "bumper_arcade": {
        "label": "Bumper Arcade (Nitro=RB, Drift=X, Gas=RT)",
        "nitro": "RB",
        "brake": "X",
        "gas": "RT",
        "camera": "Y",
        "pause": "START",
        "respawn": "BACK",
    },
}


@dataclass
class ControllerInput:
    """Normalized incoming control frame from mobile client."""

    steer: float = 0.0
    is_angle: bool = False
    nitro: bool = False
    brake: bool = False
    gas: bool = False
    camera: bool = False
    pause: bool = False
    respawn: bool = False
    dpad: str | None = None
    extra_buttons: dict[str, bool] = field(default_factory=dict)


@dataclass
class XboxSnapshot:
    """Snapshot of the latest Xbox 360 state report."""

    thumb_lx: int = 0
    thumb_ly: int = 0
    left_trigger: int = 0
    right_trigger: int = 0
    buttons_mask: int = 0
    normalized_steer: float = 0.0
    active_actions: list[str] = field(default_factory=list)


class GamepadTarget(Protocol):
    """Minimal hardware or mock target for Xbox 360 report delivery."""

    @property
    def is_hardware(self) -> bool:
        ...

    def apply(self, snapshot: XboxSnapshot) -> None:
        ...

    def reset(self) -> None:
        ...


class DryRunTarget:
    """In-memory virtual target used for tests and driverless UI preview."""

    is_hardware = False

    def __init__(self) -> None:
        self.last_snapshot = XboxSnapshot()
        self.apply_count = 0

    def apply(self, snapshot: XboxSnapshot) -> None:
        self.last_snapshot = snapshot
        self.apply_count += 1

    def reset(self) -> None:
        self.last_snapshot = XboxSnapshot()


class VigemXboxTarget:
    """Hardware-level Xbox 360 target backed by ViGEmBus via vgamepad."""

    is_hardware = True

    def __init__(
        self,
        rumble_callback: Callable[[int, int], None] | None = None,
    ) -> None:
        import vgamepad as vg  # Lazy import so missing ViGEmBus never crashes startup.

        self._vg = vg
        self._pad = vg.VX360Gamepad()
        self._rumble_callback = rumble_callback
        if rumble_callback is not None:
            self._pad.register_notification(self._on_notification)

    def _on_notification(
        self,
        _client: Any,
        _target: Any,
        large_motor: int,
        small_motor: int,
        _led_number: int,
        _user_data: Any,
    ) -> None:
        if self._rumble_callback is not None:
            self._rumble_callback(int(large_motor), int(small_motor))

    def apply(self, snapshot: XboxSnapshot) -> None:
        self._pad.report.wButtons = snapshot.buttons_mask
        self._pad.left_trigger(snapshot.left_trigger)
        self._pad.right_trigger(snapshot.right_trigger)
        self._pad.left_joystick(x_value=snapshot.thumb_lx, y_value=snapshot.thumb_ly)
        self._pad.update()

    def reset(self) -> None:
        self._pad.reset()
        self._pad.update()


def detect_and_create_target(
    rumble_callback: Callable[[int, int], None] | None = None,
) -> tuple[GamepadTarget, str, str | None]:
    """Try attaching to ViGEmBus; fall back to dry-run mode if unavailable."""
    try:
        target = VigemXboxTarget(rumble_callback=rumble_callback)
        return target, "vigem_ready", None
    except Exception as exc:
        # Clear partially-imported vgamepad modules so later retries re-probe VBus.
        for mod_name in list(sys.modules):
            if mod_name == "vgamepad" or mod_name.startswith("vgamepad."):
                del sys.modules[mod_name]
        return DryRunTarget(), "simulation_no_driver", str(exc)


class GamepadBridge:
    """Translates conditioned mobile controls into Xbox 360 reports with failsafe."""

    def __init__(
        self,
        target: GamepadTarget | None = None,
        config: SteeringConfig | None = None,
        layout: str = "type_a",
        watchdog_timeout_s: float = 0.25,
        rumble_callback: Callable[[int, int], None] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self.processor = SteeringProcessor(config)
        self.layout = layout if layout in BUTTON_LAYOUTS else "type_a"
        self.auto_accelerate = True
        self.watchdog_timeout_s = watchdog_timeout_s

        if target is not None:
            self.target = target
            self.driver_status = "vigem_ready" if target.is_hardware else "simulation"
            self.driver_error: str | None = None
        else:
            self.target, self.driver_status, self.driver_error = detect_and_create_target(
                rumble_callback=rumble_callback
            )

        self._snapshot = XboxSnapshot()
        self._last_input_ts = 0.0
        self._packets_received = 0
        self._is_engaged = False

    def retry_driver_attach(
        self,
        rumble_callback: Callable[[int, int], None] | None = None,
    ) -> str:
        """Attempt attaching to ViGEmBus again (e.g. after user installs driver)."""
        with self._lock:
            target, status, error = detect_and_create_target(rumble_callback=rumble_callback)
            self.target = target
            self.driver_status = status
            self.driver_error = error
            return status

    def set_layout(self, layout: str) -> str:
        """Switch Asphalt 8 Xbox button binding layout."""
        with self._lock:
            if layout in BUTTON_LAYOUTS:
                self.layout = layout
            return self.layout

    def update_config(self, **kwargs: object) -> SteeringConfig:
        """Update steering math config and optional layout/auto-accelerate flags."""
        with self._lock:
            if "layout" in kwargs and isinstance(kwargs["layout"], str):
                if kwargs["layout"] in BUTTON_LAYOUTS:
                    self.layout = kwargs["layout"]
            if "auto_accelerate" in kwargs and kwargs["auto_accelerate"] is not None:
                self.auto_accelerate = bool(kwargs["auto_accelerate"])
            return self.processor.update_config(**kwargs)

    def apply_input(self, frame: ControllerInput, now: float | None = None) -> XboxSnapshot:
        """Process a mobile control frame and push an updated report to the target."""
        with self._lock:
            norm_steer = self.processor.process(frame.steer, is_angle=frame.is_angle)
            thumb_lx = to_xinput_axis(norm_steer)
            bindings = BUTTON_LAYOUTS[self.layout]

            buttons_mask = 0
            left_trig = 0
            right_trig = 0
            active_actions: list[str] = []

            def activate(binding_target: str, label: str) -> None:
                nonlocal buttons_mask, left_trig, right_trig
                active_actions.append(label)
                if binding_target == "LT":
                    left_trig = to_xinput_trigger(1.0)
                elif binding_target == "RT":
                    right_trig = to_xinput_trigger(1.0)
                elif binding_target in XUSB_BUTTONS:
                    buttons_mask |= XUSB_BUTTONS[binding_target]

            if frame.nitro:
                activate(bindings["nitro"], "nitro")
            if frame.brake:
                activate(bindings["brake"], "brake")
            if frame.gas and not self.auto_accelerate:
                activate(bindings["gas"], "gas")
            if frame.camera:
                activate(bindings["camera"], "camera")
            if frame.pause:
                activate(bindings["pause"], "pause")
            if frame.respawn:
                activate(bindings["respawn"], "respawn")

            if frame.dpad:
                dpad_key = f"DPAD_{frame.dpad.upper()}"
                if dpad_key in XUSB_BUTTONS:
                    buttons_mask |= XUSB_BUTTONS[dpad_key]
                    active_actions.append(dpad_key.lower())

            for btn_name, pressed in frame.extra_buttons.items():
                key = btn_name.upper()
                if pressed and key in XUSB_BUTTONS:
                    buttons_mask |= XUSB_BUTTONS[key]
                    active_actions.append(key.lower())

            snapshot = XboxSnapshot(
                thumb_lx=thumb_lx,
                thumb_ly=0,
                left_trigger=left_trig,
                right_trigger=right_trig,
                buttons_mask=buttons_mask,
                normalized_steer=round(norm_steer, 4),
                active_actions=active_actions,
            )
            self.target.apply(snapshot)
            self._snapshot = snapshot
            self._last_input_ts = time.monotonic() if now is None else now
            self._packets_received += 1
            self._is_engaged = bool(
                thumb_lx != 0 or left_trig != 0 or right_trig != 0 or buttons_mask != 0
            )
            return snapshot

    def reset_inputs(self) -> XboxSnapshot:
        """Immediately center steering and release all buttons and triggers."""
        with self._lock:
            self.processor.reset()
            self.target.reset()
            self._snapshot = XboxSnapshot()
            self._is_engaged = False
            return self._snapshot

    def check_watchdog(self, now: float | None = None) -> bool:
        """Reset outputs if inputs went stale while any control was engaged."""
        current = time.monotonic() if now is None else now
        with self._lock:
            if not self._is_engaged:
                return False
            if (current - self._last_input_ts) <= self.watchdog_timeout_s:
                return False
        self.reset_inputs()
        return True

    def get_status(self) -> dict[str, Any]:
        """Return live telemetry and driver state for REST and WebSocket views."""
        with self._lock:
            return {
                "driver_status": self.driver_status,
                "driver_error": self.driver_error,
                "hardware_active": self.target.is_hardware,
                "layout": self.layout,
                "auto_accelerate": self.auto_accelerate,
                "config": self.processor.config.to_dict(),
                "packets_received": self._packets_received,
                "telemetry": {
                    "thumb_lx": self._snapshot.thumb_lx,
                    "left_trigger": self._snapshot.left_trigger,
                    "right_trigger": self._snapshot.right_trigger,
                    "buttons_mask": self._snapshot.buttons_mask,
                    "normalized_steer": self._snapshot.normalized_steer,
                    "active_actions": list(self._snapshot.active_actions),
                },
            }
