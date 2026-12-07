"""Background watcher for Android ADB USB auto-forwarding and Asphalt 8 detection."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
from dataclasses import dataclass, field


def _find_adb() -> str | None:
    on_path = shutil.which("adb")
    if on_path:
        return on_path
    sdk_adb = os.path.join(
        os.environ.get("LOCALAPPDATA", ""),
        "Android",
        "Sdk",
        "platform-tools",
        "adb.exe",
    )
    return sdk_adb if os.path.isfile(sdk_adb) else None


def _no_window_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


@dataclass
class AutoWatcherState:
    """Observable snapshot of ADB devices, reverse port tunnel, and game process."""

    adb_available: bool = False
    adb_devices: list[str] = field(default_factory=list)
    adb_reverse_active: bool = False
    asphalt8_running: bool = False


class AutoWatcher:
    """Polls ADB devices and Asphalt8.exe silently in the background."""

    def __init__(self, *, http_port: int = 8000, poll_interval_s: float = 2.0) -> None:
        self.http_port = http_port
        self.poll_interval_s = poll_interval_s
        self.adb_path = _find_adb()
        self.state = AutoWatcherState(adb_available=self.adb_path is not None)
        self._reversed_serials: set[str] = set()

    def _run_quiet(self, args: list[str], timeout: float = 2.0) -> str:
        try:
            proc = subprocess.run(
                args,
                capture_output=True,
                text=True,
                timeout=timeout,
                creationflags=_no_window_flags(),
            )
            return proc.stdout or ""
        except Exception:
            return ""

    def poll_once_sync(self) -> AutoWatcherState:
        """Perform one synchronous check of ADB devices and Asphalt8.exe."""
        asphalt_running = False
        if os.name == "nt":
            out = self._run_quiet(
                ["tasklist", "/FI", "IMAGENAME eq Asphalt8.exe", "/NH"],
                timeout=2.0,
            )
            asphalt_running = "Asphalt8.exe" in out

        devices: list[str] = []
        reverse_ok = False
        if self.adb_path:
            adb_out = self._run_quiet([self.adb_path, "devices"], timeout=2.5)
            for line in adb_out.splitlines()[1:]:
                parts = line.strip().split()
                if len(parts) >= 2 and parts[1] == "device":
                    devices.append(parts[0])

            current_set = set(devices)
            # Clear stale serials so re-plugging triggers adb reverse cleanly again.
            self._reversed_serials &= current_set

            for serial in devices:
                if serial not in self._reversed_serials:
                    try:
                        proc = subprocess.run(
                            [
                                self.adb_path,
                                "-s",
                                serial,
                                "reverse",
                                f"tcp:{self.http_port}",
                                f"tcp:{self.http_port}",
                            ],
                            capture_output=True,
                            text=True,
                            timeout=2.5,
                            creationflags=_no_window_flags(),
                        )
                        if proc.returncode == 0:
                            self._reversed_serials.add(serial)
                    except Exception:
                        pass
                if serial in self._reversed_serials:
                    reverse_ok = True

        self.state = AutoWatcherState(
            adb_available=self.adb_path is not None,
            adb_devices=devices,
            adb_reverse_active=reverse_ok,
            asphalt8_running=asphalt_running,
        )
        return self.state

    async def run_loop(self) -> None:
        """Continuously refresh ADB reverse and game state without blocking event loop."""
        while True:
            await asyncio.to_thread(self.poll_once_sync)
            await asyncio.sleep(self.poll_interval_s)
