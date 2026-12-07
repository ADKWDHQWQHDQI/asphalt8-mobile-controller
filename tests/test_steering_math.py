"""Unit tests for steering math, curves, deadzone, and XInput scaling."""

from server.steering_math import (
    SteeringConfig,
    SteeringProcessor,
    XINPUT_AXIS_MAX,
    XINPUT_AXIS_MIN,
    apply_deadzone,
    apply_response_curve,
    to_xinput_axis,
    to_xinput_trigger,
)


def test_deadzone_is_continuous_and_symmetric():
    assert apply_deadzone(0.05, 0.1) == 0.0
    assert apply_deadzone(-0.09, 0.1) == 0.0
    # Just past deadzone starts near 0 instead of jumping to 0.1
    val = apply_deadzone(0.19, 0.1)
    assert abs(val - 0.1) < 1e-6
    assert abs(apply_deadzone(-1.0, 0.1) + 1.0) < 1e-6


def test_response_curve_softens_center_and_caps_at_unity():
    linear = apply_response_curve(0.5, gamma=1.0, sensitivity=1.0)
    soft = apply_response_curve(0.5, gamma=2.0, sensitivity=1.0)
    assert soft < linear
    assert abs(soft - 0.25) < 1e-6
    assert apply_response_curve(0.9, gamma=1.0, sensitivity=2.0) == 1.0
    assert apply_response_curve(-0.9, gamma=1.0, sensitivity=2.0) == -1.0


def test_xinput_axis_and_trigger_bounds():
    assert to_xinput_axis(0.0) == 0
    assert to_xinput_axis(1.0) == XINPUT_AXIS_MAX
    assert to_xinput_axis(-1.0) == XINPUT_AXIS_MIN
    assert to_xinput_axis(2.5) == XINPUT_AXIS_MAX
    assert to_xinput_trigger(0.0) == 0
    assert to_xinput_trigger(1.0) == 255
    assert to_xinput_trigger(1.4) == 255


def test_processor_angle_scaling_invert_and_smoothing():
    cfg = SteeringConfig(
        mode="gyro",
        deadzone=0.0,
        max_angle=40.0,
        curve_gamma=1.0,
        sensitivity=1.0,
        smoothing=0.5,
        invert=True,
    )
    proc = SteeringProcessor(cfg)
    first = proc.process(20.0, is_angle=True)
    # 20 / 40 = 0.5 -> inverted = -0.5 -> EMA(0.5 * 0 + 0.5 * -0.5) = -0.25
    assert abs(first - (-0.25)) < 1e-6
    second = proc.process(20.0, is_angle=True)
    assert abs(second - (-0.375)) < 1e-6

    proc.reset()
    assert proc.process(0.0, is_angle=True) == 0.0
