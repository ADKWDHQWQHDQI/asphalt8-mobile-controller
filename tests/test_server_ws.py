"""FastAPI & WebSocket integration tests for the Asphalt 8 controller server."""

from pathlib import Path

from fastapi.testclient import TestClient

from server.gamepad_bridge import DryRunTarget, GamepadBridge
from server.main import create_app
from server.profiles import ProfileStore


def _make_test_app(tmp_path: Path):
    target = DryRunTarget()
    bridge = GamepadBridge(target=target)
    store = ProfileStore(tmp_path / "profiles.json")
    app = create_app(
        bridge=bridge,
        profile_store=store,
        certs_dir=tmp_path / "certs",
        enable_discovery=False,
        enable_watcher=False,
    )
    return app, target


def test_http_endpoints_and_ca_download(tmp_path: Path):
    app, _ = _make_test_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/pc").status_code == 200
        assert client.get("/pair").status_code == 200

        ca = client.get("/ca.crt")
        assert ca.status_code == 200
        assert b"BEGIN CERTIFICATE" in ca.content

        qr = client.get("/api/qr.svg")
        assert qr.status_code == 200
        assert b"<svg" in qr.content

        status = client.get("/api/status").json()
        assert "urls" in status
        assert status["driver_status"] == "simulation"


def test_websocket_steering_modes_tuning_and_disconnect_reset(tmp_path: Path):
    app, target = _make_test_app(tmp_path)
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            hello = ws.receive_json()
            assert hello["type"] == "hello"

            # Switch to wheel mode with zero smoothing for deterministic check
            ws.send_json({
                "type": "config",
                "mode": "wheel",
                "max_angle": 90,
                "deadzone": 0.0,
                "curve_gamma": 1.0,
                "sensitivity": 1.0,
                "smoothing": 0.0,
            })
            ack = ws.receive_json()
            assert ack["type"] == "config_ack"
            assert ack["profile"]["mode"] == "wheel"

            # Send wheel angle + nitro
            ws.send_json({
                "type": "input",
                "steer": -45.0,
                "is_angle": True,
                "nitro": True,
                "brake": False,
            })
            ws.send_json({"type": "ping", "t": 123})
            pong = ws.receive_json()
            assert pong["type"] == "pong"
            assert pong["telemetry"]["thumb_lx"] < -16000
            assert "nitro" in pong["telemetry"]["active_actions"]

        # Disconnecting WebSocket must trigger failsafe reset
        assert target.last_snapshot.thumb_lx == 0
        assert target.last_snapshot.buttons_mask == 0
