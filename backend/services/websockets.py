import asyncio
import json
from typing import Dict, Set
from fastapi import WebSocket
from backend.services.redis_manager import redis_client

class LeagueConnectionManager:
    def __init__(self):
        # Maps league_id to a set of active websocket connections
        self.active_connections: Dict[str, Set[WebSocket]] = {}
        # Maps league_id to its redis listener task
        self.listener_tasks: Dict[str, asyncio.Task] = {}

    async def connect(self, websocket: WebSocket, league_id: str):
        await websocket.accept()
        if league_id not in self.active_connections:
            self.active_connections[league_id] = set()
            # Start a background task to listen to Redis Pub/Sub for this league
            self.listener_tasks[league_id] = asyncio.create_task(
                self._listen_to_redis(league_id)
            )
        self.active_connections[league_id].add(websocket)

    def disconnect(self, websocket: WebSocket, league_id: str):
        if league_id in self.active_connections:
            self.active_connections[league_id].discard(websocket)
            if not self.active_connections[league_id]:
                # Stop listener if no one is connected to this league
                task = self.listener_tasks.pop(league_id, None)
                if task:
                    task.cancel()
                self.active_connections.pop(league_id, None)

    async def send_personal_message(self, message: str, websocket: WebSocket):
        await websocket.send_text(message)

    async def broadcast_to_league(self, league_id: str, message: dict):
        """Broadcast directly to connected clients without going through Redis (Internal Use)"""
        if league_id in self.active_connections:
            encoded_message = json.dumps(message)
            disconnected = set()
            for connection in self.active_connections[league_id]:
                try:
                    await connection.send_text(encoded_message)
                except Exception:
                    disconnected.add(connection)
            
            for d in disconnected:
                self.disconnect(d, league_id)

    async def publish_league_update(self, league_id: str, message: dict):
        """Publish an update to Redis so all workers pick it up."""
        channel = f"league_{league_id}_updates"
        await redis_client.publish_event(channel, json.dumps(message))

    async def _listen_to_redis(self, league_id: str):
        """Background task that listens to a specific Redis channel."""
        channel = f"league_{league_id}_updates"
        pubsub = redis_client.redis.pubsub()
        await pubsub.subscribe(channel)
        try:
            async for message in pubsub.listen():
                if message["type"] == "message":
                    data = message["data"]
                    # Broadcast to local connections
                    if league_id in self.active_connections:
                        disconnected = set()
                        for connection in self.active_connections[league_id]:
                            try:
                                await connection.send_text(data)
                            except Exception:
                                disconnected.add(connection)
                        
                        for d in disconnected:
                            self.disconnect(d, league_id)
        except asyncio.CancelledError:
            await pubsub.unsubscribe(channel)
            await pubsub.close()

league_ws_manager = LeagueConnectionManager()
