"""Tests for UDP LAN auto-discovery, ADB/game watcher, and APK/PWA endpoints."""

import asyncio
import json
import socket
import subprocess
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from server.auto_watcher import AutoWatcher
from server.discovery import UdpDiscoveryServer, build_discovery_payload
from server.gamepad_bridge import DryRunTarget, GamepadBridge
from server.main import APK_PATH, create_app
from server.profiles import ProfileStore


def test_udp_discovery_server_replies_with_controller_metadata():
    async def run() -> None:
        srv = UdpDiscoveryServer(
            port=0,
            payload_builder=lambda: build_discovery_payload(
                http_port=8000,
                https_port=8443,
                asphalt8_running=True,
                driver_status="vigem_ready",
            ),
        )
        # Bind directly via ephemeral port
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()

        srv.port = port
        await srv.start()
        try:
            def probe_sync() -> bytes:
                probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                probe.settimeout(2.0)
                try:
                    probe.sendto(b"ASPHALT8_DISCOVER", ("127.0.0.1", port))
                    raw, _ = probe.recvfrom(4096)
                    return raw
                finally:
                    probe.close()

            raw = await asyncio.to_thread(probe_sync)
            data = json.loads(raw.decode("utf-8"))
            assert data["service"] == "asphalt8_controller"
            assert data["http_port"] == 8000
            assert data["ws_path"] == "/ws"
            assert data["asphalt8_running"] is True
        finally:
            srv.stop()

    asyncio.run(run())


def test_auto_watcher_detects_game_and_runs_adb_reverse():
    watcher = AutoWatcher(http_port=8000)
    watcher.adb_path = "adb.exe"

    calls: list[list[str]] = []

    def fake_run(args, **_kwargs):
        calls.append(args)
        if args[0] == "tasklist":
            return subprocess.CompletedProcess(args, 0, stdout="Asphalt8.exe   1234 Console   1  120,000 K\n", stderr="")
        if args[1] == "devices":
            return subprocess.CompletedProcess(args, 0, stdout="List of devices attached\nVIVO123\tdevice\n", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="8000\n", stderr="")

    with patch("server.auto_watcher.subprocess.run", side_effect=fake_run):
        state = watcher.poll_once_sync()

    assert state.asphalt8_running is True
    assert state.adb_devices == ["VIVO123"]
    assert state.adb_reverse_active is True
    assert any("reverse" in c and "tcp:8000" in c for c in calls)


def test_manifest_and_signed_apk_endpoint(tmp_path: Path):
    app = create_app(
        bridge=GamepadBridge(target=DryRunTarget()),
        profile_store=ProfileStore(tmp_path / "profiles.json"),
        certs_dir=tmp_path / "certs",
        enable_discovery=False,
        enable_watcher=False,
    )
    with TestClient(app) as client:
        mf = client.get("/manifest.webmanifest")
        assert mf.status_code == 200
        assert mf.json()["display"] == "fullscreen"

        assert APK_PATH.exists(), "Compiled APK should exist at dist/Asphalt8Controller.apk"
        apk_resp = client.get("/apk/Asphalt8Controller.apk")
        assert apk_resp.status_code == 200
        assert apk_resp.content[:2] == b"PK"
