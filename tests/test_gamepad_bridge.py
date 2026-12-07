"""Tests for Xbox 360 gamepad mapping layouts and disconnect watchdog."""

from server.gamepad_bridge import (
    XUSB_BUTTONS,
    ControllerInput,
    DryRunTarget,
    GamepadBridge,
)
from server.steering_math import SteeringConfig


def test_type_a_and_type_b_button_layouts():
    target = DryRunTarget()
    cfg = SteeringConfig(mode="wheel", deadzone=0.0, max_angle=90.0, curve_gamma=1.0, smoothing=0.0)
    bridge = GamepadBridge(target=target, config=cfg, layout="type_a")
    bridge.update_config(auto_accelerate=False)

    snap_a = bridge.apply_input(
        ControllerInput(steer=45.0, is_angle=True, nitro=True, brake=True, gas=True, camera=True),
        now=10.0,
    )
    assert snap_a.thumb_lx > 16000
    assert snap_a.left_trigger == 255
    assert snap_a.right_trigger == 255
    assert snap_a.buttons_mask & XUSB_BUTTONS["A"]
    assert snap_a.buttons_mask & XUSB_BUTTONS["Y"]

    bridge.set_layout("type_b")
    snap_b = bridge.apply_input(
        ControllerInput(steer=0.0, is_angle=False, nitro=True, brake=False, gas=True),
        now=10.1,
    )
    assert snap_b.right_trigger == 255  # Nitro on RT in Type B
    assert snap_b.buttons_mask & XUSB_BUTTONS["A"]  # Gas on A in Type B
    assert snap_b.left_trigger == 0


def test_auto_accelerate_suppresses_gas_trigger():
    target = DryRunTarget()
    bridge = GamepadBridge(target=target, layout="type_a")
    bridge.update_config(auto_accelerate=True)
    snap = bridge.apply_input(ControllerInput(gas=True), now=1.0)
    assert snap.right_trigger == 0


def test_watchdog_resets_engaged_inputs_after_timeout():
    target = DryRunTarget()
    cfg = SteeringConfig(mode="pad", deadzone=0.0, curve_gamma=1.0, smoothing=0.0)
    bridge = GamepadBridge(target=target, config=cfg, watchdog_timeout_s=0.25)

    bridge.apply_input(ControllerInput(steer=1.0, nitro=True), now=100.0)
    assert target.last_snapshot.thumb_lx == 32767
    assert bridge.check_watchdog(now=100.1) is False
    assert bridge.check_watchdog(now=100.3) is True
    assert target.last_snapshot.thumb_lx == 0
    assert target.last_snapshot.buttons_mask == 0
