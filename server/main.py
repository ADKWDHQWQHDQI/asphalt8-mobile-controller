"""FastAPI server, WebSocket controller endpoint, pairing helper, and watchdog."""

from __future__ import annotations

import asyncio
import io
import json
import os
import socket
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import qrcode
import qrcode.image.svg
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from server.auto_watcher import AutoWatcher
from server.certs import detect_lan_ipv4s, ensure_tls_certs
from server.discovery import DISCOVERY_PORT, UdpDiscoveryServer, build_discovery_payload
from server.gamepad_bridge import BUTTON_LAYOUTS, ControllerInput, GamepadBridge
from server.profiles import ProfileStore
from server.steering_math import SteeringConfig


BASE_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = BASE_DIR / "web"
CONFIG_DIR = BASE_DIR / "config"
CERTS_DIR = BASE_DIR / "certs"
APK_PATH = BASE_DIR / "dist" / "Asphalt8Controller.apk"


class SelectProfileRequest(BaseModel):
    name: str


class UpdateProfileRequest(BaseModel):
    mode: str | None = None
    deadzone: float | None = None
    max_angle: float | None = None
    curve_gamma: float | None = None
    sensitivity: float | None = None
    smoothing: float | None = None
    invert: bool | None = None
    auto_accelerate: bool | None = None
    wheel_return_speed: float | None = None
    haptics: bool | None = None
    layout: str | None = None


class SaveProfileRequest(BaseModel):
    name: str
    label: str
    settings: dict[str, Any]


class TestInputRequest(BaseModel):
    steer: float = 0.0
    nitro: bool = False
    brake: bool = False
    gas: bool = False
    duration_ms: int = 350


def create_app(
    *,
    bridge: GamepadBridge | None = None,
    profile_store: ProfileStore | None = None,
    certs_dir: Path = CERTS_DIR,
    https_port: int = 8443,
    http_port: int = 8000,
    discovery_port: int = DISCOVERY_PORT,
    enable_discovery: bool = True,
    enable_watcher: bool = True,
) -> FastAPI:
    """Create configured FastAPI application for controller UI and WebSocket bridge."""
    store = profile_store or ProfileStore(CONFIG_DIR / "profiles.json")
    active = store.get_active()
    initial_cfg = SteeringConfig(
        mode=str(active.get("mode", "gyro")),
        deadzone=float(active.get("deadzone", 0.06)),
        max_angle=float(active.get("max_angle", 35.0)),
        curve_gamma=float(active.get("curve_gamma", 1.5)),
        sensitivity=float(active.get("sensitivity", 1.0)),
        smoothing=float(active.get("smoothing", 0.25)),
        invert=bool(active.get("invert", False)),
    )

    rumble_queue: asyncio.Queue[tuple[int, int]] = asyncio.Queue(maxsize=16)
    event_loop: asyncio.AbstractEventLoop | None = None

    def on_rumble(large: int, small: int) -> None:
        if event_loop is None or event_loop.is_closed():
            return

        def _push() -> None:
            if rumble_queue.full():
                try:
                    rumble_queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                rumble_queue.put_nowait((large, small))
            except asyncio.QueueFull:
                pass

        event_loop.call_soon_threadsafe(_push)

    ctrl_bridge = bridge or GamepadBridge(
        config=initial_cfg,
        rumble_callback=on_rumble,
    )
    ctrl_bridge.update_config(auto_accelerate=bool(active.get("auto_accelerate", True)))
    connected_clients: set[WebSocket] = set()
    cert_paths = ensure_tls_certs(certs_dir)
    watcher = AutoWatcher(http_port=http_port)
    discovery = UdpDiscoveryServer(
        port=discovery_port,
        payload_builder=lambda: build_discovery_payload(
            http_port=http_port,
            https_port=https_port,
            asphalt8_running=watcher.state.asphalt8_running,
            driver_status=ctrl_bridge.driver_status,
        ),
    )
    lifespan_refs = 0
    wd_task: asyncio.Task[None] | None = None
    rb_task: asyncio.Task[None] | None = None
    watch_task: asyncio.Task[None] | None = None

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        nonlocal event_loop, lifespan_refs, wd_task, rb_task, watch_task
        event_loop = asyncio.get_running_loop()
        lifespan_refs += 1

        async def watchdog_loop() -> None:
            retry_tick = 0
            while True:
                await asyncio.sleep(0.05)
                ctrl_bridge.check_watchdog()
                retry_tick += 1
                # Periodically auto-attach if user installs ViGEmBus while server runs.
                if (
                    retry_tick % 60 == 0
                    and ctrl_bridge.driver_status == "simulation_no_driver"
                ):
                    new_status = await asyncio.to_thread(
                        ctrl_bridge.retry_driver_attach, on_rumble
                    )
                    if new_status == "vigem_ready" and connected_clients:
                        hello_status = ctrl_bridge.get_status()
                        hello_status["asphalt8_running"] = watcher.state.asphalt8_running
                        msg = json.dumps(
                            {
                                "type": "hello",
                                "status": hello_status,
                                "profiles": store.list_profiles(),
                            }
                        )
                        for ws in list(connected_clients):
                            try:
                                await ws.send_text(msg)
                            except Exception:
                                pass

        async def rumble_loop() -> None:
            while True:
                large, small = await rumble_queue.get()
                if not connected_clients:
                    continue
                payload = json.dumps({"type": "rumble", "large": large, "small": small})
                stale: list[WebSocket] = []
                for ws in list(connected_clients):
                    try:
                        await ws.send_text(payload)
                    except Exception:
                        stale.append(ws)
                for ws in stale:
                    connected_clients.discard(ws)

        if lifespan_refs == 1:
            wd_task = asyncio.create_task(watchdog_loop())
            rb_task = asyncio.create_task(rumble_loop())
            if enable_watcher:
                watch_task = asyncio.create_task(watcher.run_loop())
            if enable_discovery:
                await discovery.start()
        try:
            yield
        finally:
            lifespan_refs -= 1
            if lifespan_refs <= 0:
                if wd_task is not None:
                    wd_task.cancel()
                if rb_task is not None:
                    rb_task.cancel()
                if watch_task is not None:
                    watch_task.cancel()
                discovery.stop()
                ctrl_bridge.reset_inputs()

    app = FastAPI(title="Asphalt 8 Mobile Controller", lifespan=lifespan)
    app.state.bridge = ctrl_bridge
    app.state.profile_store = store
    app.state.cert_paths = cert_paths
    app.state.https_port = https_port
    app.state.http_port = http_port

    if WEB_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

    def _primary_lan_ip() -> str:
        ips = detect_lan_ipv4s()
        return ips[0] if ips else "127.0.0.1"

    def _urls() -> dict[str, str]:
        ip = _primary_lan_ip()
        return {
            "lan_ip": ip,
            "usb_adb_url": f"http://localhost:{http_port}/",
            "wifi_https_url": f"https://{ip}:{https_port}/",
            "wifi_pair_url": f"http://{ip}:{http_port}/pair",
            "pc_dashboard_url": f"http://localhost:{http_port}/pc",
        }

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        return HTMLResponse((WEB_DIR / "index.html").read_text(encoding="utf-8"))

    @app.get("/pc", response_class=HTMLResponse)
    async def pc_dashboard() -> HTMLResponse:
        return HTMLResponse((WEB_DIR / "pc.html").read_text(encoding="utf-8"))

    @app.get("/pair", response_class=HTMLResponse)
    async def pair_page(request: Request) -> HTMLResponse:
        urls = _urls()
        host_header = request.headers.get("host", f"{urls['lan_ip']}:{http_port}").split(":")[0]
        https_target = f"https://{host_header}:{https_port}/"
        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Asphalt 8 Controller — Wi-Fi Pair</title>
  <style>
    body {{ font-family: system-ui, sans-serif; background: #0c1018; color: #f3f6fc; margin: 0; padding: 24px; }}
    .card {{ max-width: 520px; margin: 0 auto; background: #151c29; border: 1px solid #263248; border-radius: 16px; padding: 22px; }}
    h1 {{ margin-top: 0; font-size: 1.35rem; color: #38bdf8; }}
    ol {{ line-height: 1.6; padding-left: 20px; color: #cbd5e1; }}
    .btn {{ display: block; text-align: center; padding: 14px 18px; border-radius: 12px; font-weight: 700; text-decoration: none; margin: 12px 0; }}
    .btn-ca {{ background: #1e293b; border: 1px solid #38bdf8; color: #38bdf8; }}
    .btn-go {{ background: linear-gradient(135deg, #0ea5e9, #2563eb); color: #fff; }}
    code {{ background: #090d14; padding: 2px 6px; border-radius: 6px; color: #fbbf24; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>Asphalt 8 Mobile Controller — Wi-Fi Setup</h1>
    <p>Android Chrome requires HTTPS with a trusted certificate for <strong>Gyroscope</strong>, <strong>Wake Lock</strong>, and <strong>Fullscreen</strong>.</p>
    <ol>
      <li>Tap <strong>Download Local CA Certificate</strong> below.</li>
      <li>Open Android <strong>Settings → Security → Encryption &amp; credentials → Install a certificate → CA certificate</strong> and select <code>AsphaltControllerCA.crt</code>.</li>
      <li>Tap <strong>Launch HTTPS Controller</strong>.</li>
    </ol>
    <a class="btn btn-ca" href="/ca.crt">1. Download Local CA Certificate</a>
    <a class="btn btn-go" href="{https_target}">2. Launch HTTPS Controller</a>
    <p style="font-size:0.85rem;color:#94a3b8;">Using USB cable with ADB? Open <code>{urls['usb_adb_url']}</code> directly — no certificate needed.</p>
  </div>
</body>
</html>"""
        return HTMLResponse(html)

    @app.get("/ca.crt")
    async def download_ca_cert() -> Response:
        ca_bytes = cert_paths["ca_cert"].read_bytes()
        return Response(
            content=ca_bytes,
            media_type="application/x-x509-ca-cert",
            headers={"Content-Disposition": 'attachment; filename="AsphaltControllerCA.crt"'},
        )

    @app.get("/manifest.webmanifest")
    async def manifest() -> Response:
        data = {
            "name": "Asphalt 8 Racing Controller",
            "short_name": "A8 Controller",
            "start_url": "/",
            "display": "fullscreen",
            "orientation": "landscape",
            "background_color": "#080b12",
            "theme_color": "#080b12",
        }
        return Response(content=json.dumps(data), media_type="application/manifest+json")

    @app.get("/apk/Asphalt8Controller.apk")
    async def download_apk() -> FileResponse:
        if not APK_PATH.exists():
            raise HTTPException(status_code=404, detail="APK not built yet")
        return FileResponse(
            path=str(APK_PATH),
            media_type="application/vnd.android.package-archive",
            filename="Asphalt8Controller.apk",
        )

    @app.get("/api/qr.svg")
    async def qr_svg(target: str = "pair") -> Response:
        urls = _urls()
        if target == "https":
            data = urls["wifi_https_url"]
        elif target == "apk":
            data = f"http://{urls['lan_ip']}:{http_port}/apk/Asphalt8Controller.apk"
        else:
            data = urls["wifi_pair_url"]
        img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=8)
        buf = io.BytesIO()
        img.save(buf)
        return Response(content=buf.getvalue(), media_type="image/svg+xml")

    @app.get("/api/status")
    async def get_status() -> dict[str, Any]:
        status = ctrl_bridge.get_status()
        status["urls"] = _urls()
        status["layouts"] = {k: v["label"] for k, v in BUTTON_LAYOUTS.items()}
        status["connected_clients"] = len(connected_clients)
        status["active_profile"] = store.list_profiles()["active_profile"]
        status["asphalt8_running"] = watcher.state.asphalt8_running
        status["adb_devices"] = watcher.state.adb_devices
        status["adb_reverse_active"] = watcher.state.adb_reverse_active
        status["apk_available"] = APK_PATH.exists()
        status["discovery_port"] = discovery_port if enable_discovery else None
        return status

    @app.post("/api/driver/retry")
    async def retry_driver() -> dict[str, Any]:
        status = ctrl_bridge.retry_driver_attach(rumble_callback=on_rumble)
        return {"driver_status": status, "driver_error": ctrl_bridge.driver_error}

    @app.get("/api/profiles")
    async def list_profiles() -> dict[str, Any]:
        return store.list_profiles()

    @app.post("/api/profiles/select")
    async def select_profile(req: SelectProfileRequest) -> dict[str, Any]:
        profile = store.select_profile(req.name)
        if profile is None:
            raise HTTPException(status_code=404, detail=f"Unknown profile: {req.name}")
        ctrl_bridge.update_config(**profile)
        return {"active_profile": req.name, "profile": profile}

    @app.post("/api/profiles/update")
    async def update_profile(req: UpdateProfileRequest) -> dict[str, Any]:
        updates = {k: v for k, v in req.model_dump().items() if v is not None}
        profile = store.update_active(updates)
        ctrl_bridge.update_config(**updates)
        return {"profile": profile, "status": ctrl_bridge.get_status()}

    @app.post("/api/profiles/save")
    async def save_profile(req: SaveProfileRequest) -> dict[str, Any]:
        saved = store.save_custom(req.name, req.label, req.settings)
        ctrl_bridge.update_config(**saved)
        return {"profile": saved, "profiles": store.list_profiles()}

    @app.post("/api/test-input")
    async def test_input(req: TestInputRequest) -> dict[str, Any]:
        ctrl_bridge.apply_input(
            ControllerInput(
                steer=req.steer,
                is_angle=False,
                nitro=req.nitro,
                brake=req.brake,
                gas=req.gas,
            )
        )
        duration_s = max(0.05, min(1.5, req.duration_ms / 1000.0))

        async def _release() -> None:
            await asyncio.sleep(duration_s)
            ctrl_bridge.reset_inputs()

        asyncio.create_task(_release())
        return {"ok": True, "telemetry": ctrl_bridge.get_status()["telemetry"]}

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        # Keep a single active controller socket so stale tabs/reconnects never fight.
        for prev in list(connected_clients):
            connected_clients.discard(prev)
            try:
                await prev.close(code=1000, reason="Replaced by newer controller")
            except Exception:
                pass
        connected_clients.add(ws)
        hello_status = ctrl_bridge.get_status()
        hello_status["asphalt8_running"] = watcher.state.asphalt8_running
        await ws.send_text(
            json.dumps(
                {
                    "type": "hello",
                    "status": hello_status,
                    "profiles": store.list_profiles(),
                }
            )
        )
        try:
            while True:
                raw = await ws.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                msg_type = msg.get("type")
                if msg_type == "input":
                    frame = ControllerInput(
                        steer=float(msg.get("steer", 0.0)),
                        is_angle=bool(msg.get("is_angle", False)),
                        nitro=bool(msg.get("nitro", False)),
                        brake=bool(msg.get("brake", False)),
                        gas=bool(msg.get("gas", False)),
                        camera=bool(msg.get("camera", False)),
                        pause=bool(msg.get("pause", False)),
                        respawn=bool(msg.get("respawn", False)),
                        dpad=msg.get("dpad"),
                        extra_buttons=msg.get("extra_buttons") or {},
                    )
                    ctrl_bridge.apply_input(frame)
                elif msg_type == "config":
                    updates = {k: v for k, v in msg.items() if k != "type"}
                    profile = store.update_active(updates)
                    ctrl_bridge.update_config(**updates)
                    await ws.send_text(
                        json.dumps({"type": "config_ack", "profile": profile})
                    )
                elif msg_type == "profile":
                    name = str(msg.get("name", ""))
                    profile = store.select_profile(name)
                    if profile is not None:
                        ctrl_bridge.update_config(**profile)
                        await ws.send_text(
                            json.dumps(
                                {
                                    "type": "profile_ack",
                                    "active_profile": name,
                                    "profile": profile,
                                }
                            )
                        )
                elif msg_type == "recenter":
                    ctrl_bridge.reset_inputs()
                elif msg_type == "ping":
                    await ws.send_text(
                        json.dumps(
                            {
                                "type": "pong",
                                "t": msg.get("t", 0),
                                "telemetry": ctrl_bridge.get_status()["telemetry"],
                                "asphalt8_running": watcher.state.asphalt8_running,
                            }
                        )
                    )
        except WebSocketDisconnect:
            pass
        finally:
            was_active = ws in connected_clients
            connected_clients.discard(ws)
            if was_active and not connected_clients:
                ctrl_bridge.reset_inputs()

    return app


def _ensure_stdio_for_windowless() -> None:
    """Prevent uvicorn crash under pythonw.exe where stdout/stderr are None."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    logs_dir = BASE_DIR / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = open(logs_dir / "server.log", "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = log_file  # type: ignore[assignment]
    if sys.stderr is None:
        sys.stderr = log_file  # type: ignore[assignment]


def _port_is_listening(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


async def serve_dual() -> None:
    """Run HTTP (for USB adb localhost & pairing) and HTTPS (for Wi-Fi LAN) together."""
    _ensure_stdio_for_windowless()
    import uvicorn

    http_port = int(os.environ.get("ASPHALT_HTTP_PORT", "8000"))
    https_port = int(os.environ.get("ASPHALT_HTTPS_PORT", "8443"))
    if _port_is_listening(http_port):
        return

    local_app = create_app(https_port=https_port, http_port=http_port)
    cert_paths = local_app.state.cert_paths

    http_cfg = uvicorn.Config(
        local_app,
        host="0.0.0.0",
        port=http_port,
        log_level="info",
    )
    https_cfg = uvicorn.Config(
        local_app,
        host="0.0.0.0",
        port=https_port,
        ssl_certfile=str(cert_paths["server_cert"]),
        ssl_keyfile=str(cert_paths["server_key"]),
        log_level="info",
    )
    await asyncio.gather(
        uvicorn.Server(http_cfg).serve(),
        uvicorn.Server(https_cfg).serve(),
    )


if __name__ == "__main__":
    asyncio.run(serve_dual())
