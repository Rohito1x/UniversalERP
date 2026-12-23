"""Tenant-isolated WebSocket hub for the real-time Restaurant Kitchen Display System (KDS)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from fastapi import WebSocket


class KdsConnectionManager:
    """Broadcasts kitchen events strictly within the authenticated tenant room."""

    def __init__(self) -> None:
        self._rooms: dict[uuid.UUID, list[WebSocket]] = defaultdict(list)

    async def connect(self, tenant_id: uuid.UUID, ws: WebSocket) -> None:
        await ws.accept()
        self._rooms[tenant_id].append(ws)

    def disconnect(self, tenant_id: uuid.UUID, ws: WebSocket) -> None:
        conns = self._rooms.get(tenant_id, [])
        if ws in conns:
            conns.remove(ws)
        if not conns and tenant_id in self._rooms:
            self._rooms.pop(tenant_id, None)

    async def broadcast_to_tenant(self, tenant_id: uuid.UUID, message: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self._rooms.get(tenant_id, [])):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(tenant_id, ws)


kds_manager = KdsConnectionManager()
