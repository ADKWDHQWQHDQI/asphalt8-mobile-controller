"""Steering input conditioning, response curves, and XInput scaling."""

from __future__ import annotations

from dataclasses import asdict, dataclass


XINPUT_AXIS_MIN = -32768
XINPUT_AXIS_MAX = 32767


def clamp(value: float, low: float, high: float) -> float:
    """Clamp a scalar value to [low, high]."""
    return max(low, min(high, value))


@dataclass
class SteeringConfig:
    """Configurable steering response parameters for any controller mode."""

    mode: str = "gyro"
    deadzone: float = 0.06
    max_angle: float = 35.0
    curve_gamma: float = 1.5
    sensitivity: float = 1.0
    smoothing: float = 0.25
    invert: bool = False

    def sanitized(self) -> SteeringConfig:
        """Return a copy with parameters clamped to safe operating ranges."""
        mode = self.mode if self.mode in ("gyro", "wheel", "pad") else "gyro"
        return SteeringConfig(
            mode=mode,
            deadzone=clamp(float(self.deadzone), 0.0, 0.45),
            max_angle=clamp(float(self.max_angle), 8.0, 180.0),
            curve_gamma=clamp(float(self.curve_gamma), 0.3, 4.0),
            sensitivity=clamp(float(self.sensitivity), 0.2, 2.5),
            smoothing=clamp(float(self.smoothing), 0.0, 0.92),
            invert=bool(self.invert),
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize configuration as a JSON-compatible dictionary."""
        return asdict(self)


def apply_deadzone(value: float, deadzone: float) -> float:
    """Apply a rescaled center deadzone so output starts smoothly at 0.0."""
    x = clamp(value, -1.0, 1.0)
    dz = clamp(deadzone, 0.0, 0.9)
    magnitude = abs(x)
    if magnitude <= dz:
        return 0.0
    scaled = (magnitude - dz) / (1.0 - dz)
    return scaled if x >= 0.0 else -scaled


def apply_response_curve(value: float, gamma: float, sensitivity: float) -> float:
    """Shape steering response with a power curve and overall gain multiplier."""
    x = clamp(value, -1.0, 1.0)
    if x == 0.0:
        return 0.0
    curved = (abs(x) ** max(0.1, gamma)) * max(0.0, sensitivity)
    curved = min(1.0, curved)
    return curved if x >= 0.0 else -curved


def to_xinput_axis(normalized: float) -> int:
    """Convert normalized [-1.0, 1.0] steering to signed 16-bit XInput range."""
    x = clamp(normalized, -1.0, 1.0)
    if x >= 0.0:
        return int(round(x * XINPUT_AXIS_MAX))
    return int(round(x * abs(XINPUT_AXIS_MIN)))


def to_xinput_trigger(normalized: float) -> int:
    """Convert normalized [0.0, 1.0] trigger input to 8-bit XInput range."""
    return int(round(clamp(normalized, 0.0, 1.0) * 255))


class SteeringProcessor:
    """Stateful steering pipeline with deadzone, curve shaping, and EMA smoothing."""

    def __init__(self, config: SteeringConfig | None = None) -> None:
        self._config = (config or SteeringConfig()).sanitized()
        self._filtered = 0.0

    @property
    def config(self) -> SteeringConfig:
        """Return the active sanitized steering configuration."""
        return self._config

    def update_config(self, **kwargs: object) -> SteeringConfig:
        """Update one or more configuration fields and keep them clamped."""
        merged = self._config.to_dict()
        for key, value in kwargs.items():
            if key in merged and value is not None:
                merged[key] = value
        mode_changed = merged["mode"] != self._config.mode
        self._config = SteeringConfig(**merged).sanitized()
        if mode_changed:
            self.reset()
        return self._config

    def reset(self) -> None:
        """Clear filter memory so steering centers immediately."""
        self._filtered = 0.0

    def process(self, raw_value: float, *, is_angle: bool = False) -> float:
        """Condition a raw angle (degrees) or normalized value into [-1.0, 1.0]."""
        cfg = self._config
        normalized = (raw_value / cfg.max_angle) if is_angle else raw_value
        if cfg.invert:
            normalized = -normalized
        shaped = apply_deadzone(normalized, cfg.deadzone)
        shaped = apply_response_curve(shaped, cfg.curve_gamma, cfg.sensitivity)

        alpha = cfg.smoothing
        # Blend previous filtered output with target to damp raw sensor jitter.
        self._filtered = (alpha * self._filtered) + ((1.0 - alpha) * shaped)
        if abs(self._filtered) < 1e-4 and shaped == 0.0:
            self._filtered = 0.0
        return clamp(self._filtered, -1.0, 1.0)
