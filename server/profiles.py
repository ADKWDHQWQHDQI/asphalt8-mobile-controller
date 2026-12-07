"""Preset profile persistence for Asphalt 8 mobile controller modes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from server.steering_math import SteeringConfig


DEFAULT_PROFILES: dict[str, dict[str, Any]] = {
    "gyro_balanced": {
        "label": "Gyro — Balanced",
        "mode": "gyro",
        "deadzone": 0.06,
        "max_angle": 35.0,
        "curve_gamma": 1.5,
        "sensitivity": 1.05,
        "smoothing": 0.25,
        "invert": False,
        "auto_accelerate": True,
        "wheel_return_speed": 0.25,
        "haptics": True,
    },
    "gyro_s_class": {
        "label": "Gyro — S-Class Precision",
        "mode": "gyro",
        "deadzone": 0.08,
        "max_angle": 42.0,
        "curve_gamma": 2.0,
        "sensitivity": 0.95,
        "smoothing": 0.35,
        "invert": False,
        "auto_accelerate": True,
        "wheel_return_speed": 0.25,
        "haptics": True,
    },
    "wheel_arcade": {
        "label": "On-Screen Wheel — Arcade",
        "mode": "wheel",
        "deadzone": 0.03,
        "max_angle": 90.0,
        "curve_gamma": 1.35,
        "sensitivity": 1.1,
        "smoothing": 0.12,
        "invert": False,
        "auto_accelerate": True,
        "wheel_return_speed": 0.28,
        "haptics": True,
    },
    "wheel_precision": {
        "label": "On-Screen Wheel — Precision",
        "mode": "wheel",
        "deadzone": 0.04,
        "max_angle": 135.0,
        "curve_gamma": 1.75,
        "sensitivity": 1.0,
        "smoothing": 0.18,
        "invert": False,
        "auto_accelerate": False,
        "wheel_return_speed": 0.22,
        "haptics": True,
    },
    "pad_touch": {
        "label": "Touch Pad / Slider",
        "mode": "pad",
        "deadzone": 0.05,
        "max_angle": 45.0,
        "curve_gamma": 1.25,
        "sensitivity": 1.0,
        "smoothing": 0.1,
        "invert": False,
        "auto_accelerate": True,
        "wheel_return_speed": 0.3,
        "haptics": True,
    },
}


class ProfileStore:
    """Reads and writes controller presets in a local JSON file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._data = self._load_or_init()

    def _load_or_init(self) -> dict[str, Any]:
        if not self.path.exists():
            data = {
                "active_profile": "gyro_balanced",
                "profiles": {k: dict(v) for k, v in DEFAULT_PROFILES.items()},
            }
            self._write(data)
            return data
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            profiles = loaded.get("profiles", {})
            for key, default in DEFAULT_PROFILES.items():
                profiles.setdefault(key, dict(default))
            active = loaded.get("active_profile", "gyro_balanced")
            if active not in profiles:
                active = "gyro_balanced"
            return {"active_profile": active, "profiles": profiles}
        except (OSError, json.JSONDecodeError):
            return {
                "active_profile": "gyro_balanced",
                "profiles": {k: dict(v) for k, v in DEFAULT_PROFILES.items()},
            }

    def _write(self, data: dict[str, Any]) -> None:
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def list_profiles(self) -> dict[str, Any]:
        """Return active profile id and all saved profiles."""
        return {
            "active_profile": self._data["active_profile"],
            "profiles": self._data["profiles"],
        }

    def get_active(self) -> dict[str, Any]:
        """Return the active profile settings dictionary."""
        key = self._data["active_profile"]
        return dict(self._data["profiles"].get(key, DEFAULT_PROFILES["gyro_balanced"]))

    def select_profile(self, name: str) -> dict[str, Any] | None:
        """Switch active profile if it exists and persist the choice."""
        if name not in self._data["profiles"]:
            return None
        self._data["active_profile"] = name
        self._write(self._data)
        return dict(self._data["profiles"][name])

    def update_active(self, updates: dict[str, Any]) -> dict[str, Any]:
        """Persist tweaked tuning fields onto the currently selected profile."""
        key = self._data["active_profile"]
        profile = dict(self._data["profiles"].get(key, DEFAULT_PROFILES["gyro_balanced"]))
        steering_fields = SteeringConfig(
            mode=str(updates.get("mode", profile.get("mode", "gyro"))),
            deadzone=float(updates.get("deadzone", profile.get("deadzone", 0.06))),
            max_angle=float(updates.get("max_angle", profile.get("max_angle", 35.0))),
            curve_gamma=float(updates.get("curve_gamma", profile.get("curve_gamma", 1.5))),
            sensitivity=float(updates.get("sensitivity", profile.get("sensitivity", 1.0))),
            smoothing=float(updates.get("smoothing", profile.get("smoothing", 0.25))),
            invert=bool(updates.get("invert", profile.get("invert", False))),
        ).sanitized()
        profile.update(steering_fields.to_dict())
        for extra in ("auto_accelerate", "haptics"):
            if extra in updates:
                profile[extra] = bool(updates[extra])
        if "wheel_return_speed" in updates:
            profile["wheel_return_speed"] = max(0.05, min(1.0, float(updates["wheel_return_speed"])))
        self._data["profiles"][key] = profile
        self._write(self._data)
        return dict(profile)

    def save_custom(self, name: str, label: str, settings: dict[str, Any]) -> dict[str, Any]:
        """Save a named custom profile and set it active."""
        safe_key = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in name.strip().lower())
        if not safe_key:
            safe_key = "custom"
        self._data["profiles"][safe_key] = {
            "label": label or safe_key,
            **settings,
        }
        self._data["active_profile"] = safe_key
        self._write(self._data)
        return dict(self._data["profiles"][safe_key])
