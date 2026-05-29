"""
WebSocket router for real-time user notifications.

Endpoint: WS /ws/notifications?token=<JWT>

Events pushed to clients:
  {type: "notification", data: {id, title, body, type, related_id, created_at}}
  {type: "pong"}

The ConnectionManager singleton is importable by notification core logic
to push events when new notifications are created.
"""

import asyncio
import json
import logging
from typing import Dict, Optional
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query

from user_svc.core.auth import decode_token

logger = logging.getLogger("vibe.user")
router = APIRouter(tags=["websocket"])


class UserConnectionManager:
    """Manages per-user WebSocket connections for notification push."""

    def __init__(self):
        self.connections: Dict[str, WebSocket] = {}  # user_id → active WebSocket

    async def connect(self, websocket: WebSocket, user_id: str):
        await websocket.accept()
        # Close any existing connection for this user
        if user_id in self.connections:
            try:
                await self.connections[user_id].close()
            except Exception:
                pass
        self.connections[user_id] = websocket

    def disconnect(self, user_id: str):
        self.connections.pop(user_id, None)

    async def push(self, user_id: str, message: dict) -> bool:
        """
        Push a JSON message to the user's WebSocket.
        Returns True on success, False if not connected.
        """
        ws = self.connections.get(user_id)
        if not ws:
            return False
        try:
            await ws.send_text(json.dumps(message, default=str))
            return True
        except Exception:
            self.disconnect(user_id)
            return False

    def is_connected(self, user_id: str) -> bool:
        return user_id in self.connections


# Singleton — import this in notification helpers to push real-time events
manager = UserConnectionManager()

# The running event loop of the ASGI server. Captured at startup (lifespan) so
# synchronous DB code (notification creation runs in worker threads) can push
# WebSocket messages safely via run_coroutine_threadsafe.
_main_loop: Optional[asyncio.AbstractEventLoop] = None


def register_loop(loop: asyncio.AbstractEventLoop) -> None:
    """Record the server's event loop. Called once from the app lifespan."""
    global _main_loop
    _main_loop = loop


def push_notification_threadsafe(user_id: str, payload: dict) -> None:
    """
    Push a notification event to a user from synchronous (non-async) code.

    Safe to call from request handlers running in a worker thread — schedules
    manager.push() onto the captured event loop. Best-effort: silently no-ops
    if the loop isn't ready or the user isn't connected.
    """
    loop = _main_loop
    if loop is None:
        return
    if not manager.is_connected(user_id):
        return
    message = {"type": "notification", "data": payload}
    try:
        asyncio.run_coroutine_threadsafe(manager.push(user_id, message), loop)
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("ws push failed for %s: %s", user_id, exc)


@router.websocket("/ws/notifications")
async def notification_websocket(
    websocket: WebSocket,
    token: str = Query(...),
):
    """
    WebSocket endpoint for real-time notification delivery.
    Client connects with: ws://<host>/ws/notifications?token=<JWT>
    """
    user_id = decode_token(token)
    if not user_id:
        await websocket.close(code=4001)
        return

    await manager.connect(websocket, user_id)

    try:
        # Send welcome event
        await websocket.send_text(json.dumps({
            "type": "connected",
            "data": {"user_id": user_id, "message": "Notification stream active"},
        }))

        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        manager.disconnect(user_id)
