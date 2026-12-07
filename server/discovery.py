"""UDP LAN auto-discovery responder so the Android app finds this PC automatically."""

from __future__ import annotations

import asyncio
import json
import socket
from typing import Callable

from server.certs import detect_lan_ipv4s


DISCOVERY_PORT = 8001
DISCOVERY_QUERY = b"ASPHALT8_DISCOVER"


class _DiscoveryProtocol(asyncio.DatagramProtocol):
    def __init__(self, payload_builder: Callable[[], dict[str, object]]) -> None:
        self._payload_builder = payload_builder
        self._transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self._transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        if not data.strip().startswith(DISCOVERY_QUERY):
            return
        if self._transport is None:
            return
        payload = json.dumps(self._payload_builder()).encode("utf-8")
        try:
            self._transport.sendto(payload, addr)
        except OSError:
            pass


class UdpDiscoveryServer:
    """Async UDP beacon responding to mobile auto-discovery probes."""

    def __init__(
        self,
        *,
        port: int = DISCOVERY_PORT,
        payload_builder: Callable[[], dict[str, object]],
    ) -> None:
        self.port = port
        self._payload_builder = payload_builder
        self._transport: asyncio.DatagramTransport | None = None

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        try:
            sock.bind(("0.0.0.0", self.port))
        except OSError:
            sock.close()
            return
        transport, _ = await loop.create_datagram_endpoint(
            lambda: _DiscoveryProtocol(self._payload_builder),
            sock=sock,
        )
        self._transport = transport

    def stop(self) -> None:
        if self._transport is not None:
            self._transport.close()
            self._transport = None


def build_discovery_payload(
    *,
    http_port: int,
    https_port: int,
    asphalt8_running: bool,
    driver_status: str,
) -> dict[str, object]:
    """Build JSON response advertised to discovering Android clients."""
    return {
        "service": "asphalt8_controller",
        "hostname": socket.gethostname(),
        "ips": detect_lan_ipv4s(),
        "http_port": http_port,
        "https_port": https_port,
        "ws_path": "/ws",
        "asphalt8_running": asphalt8_running,
        "driver_status": driver_status,
    }
