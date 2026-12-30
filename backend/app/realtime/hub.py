"""Channel-aware WebSocket connection manager with bounded recent-event buffer."""

from __future__ import annotations

import asyncio
import threading
from collections import deque
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class RealtimeHub:
    def __init__(self, max_history: int = 50) -> None:
        self._lock = threading.Lock()
        self._connections: dict[WebSocket, set[str]] = {}
        self._history: deque[dict[str, Any]] = deque(maxlen=max_history)
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, ws: WebSocket, channels: set[str]) -> None:
        await ws.accept()
        try:
            self._loop = asyncio.get_running_loop()
        except RuntimeError:
            pass
        with self._lock:
            self._connections[ws] = set(channels)

    def disconnect(self, ws: WebSocket) -> None:
        with self._lock:
            self._connections.pop(ws, None)

    def status(self) -> dict[str, Any]:
        with self._lock:
            count = len(self._connections)
            recent = list(self._history)[-10:]
        return {"connections": count, "recent_events": recent}

    async def broadcast(
        self,
        event_type: str,
        payload: dict[str, Any],
        *,
        channel: str = "public",
    ) -> int:
        event = {
            "type": event_type,
            "channel": channel,
            "payload": payload,
            "timestamp": _utc_now(),
        }
        with self._lock:
            self._history.append(event)
            targets = [ws for ws, chans in self._connections.items() if channel in chans]

        sent = 0
        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(event)
                sent += 1
            except Exception:  # noqa: BLE001
                dead.append(ws)
        if dead:
            with self._lock:
                for ws in dead:
                    self._connections.pop(ws, None)
        return sent

    def publish_sync(
        self,
        event_type: str,
        payload: dict[str, Any],
        *,
        channel: str = "public",
    ) -> None:
        """Safe non-blocking broadcast helper callable from synchronous FastAPI routes."""
        loop = self._loop
        event = {
            "type": event_type,
            "channel": channel,
            "payload": payload,
            "timestamp": _utc_now(),
        }
        with self._lock:
            self._history.append(event)
            has_listeners = any(channel in chans for chans in self._connections.values())
        if not has_listeners or loop is None or loop.is_closed():
            return
        try:
            running = asyncio.get_running_loop()
            if running is loop:
                loop.create_task(self.broadcast(event_type, payload, channel=channel))
                return
        except RuntimeError:
            pass
        try:
            asyncio.run_coroutine_threadsafe(self.broadcast(event_type, payload, channel=channel), loop)
        except Exception:  # noqa: BLE001
            pass


hub = RealtimeHub()
