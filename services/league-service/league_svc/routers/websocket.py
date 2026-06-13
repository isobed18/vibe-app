import json
from typing import Dict, Set
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query, Depends
from sqlalchemy.orm import Session

from league_svc.database import get_db
from league_svc.core.auth import decode_token
from league_svc.core.services import fetch_usernames
from league_svc.models.league import League, LeagueMember

router = APIRouter(tags=["websocket"])


class ConnectionManager:
    def __init__(self):
        self.league_rooms: Dict[str, Set] = {}
        self.user_connections: Dict[str, WebSocket] = {}
        # Captured at startup so sync endpoints (worker threads) can schedule
        # WS sends onto the server's event loop via run_coroutine_threadsafe.
        self.loop = None

    async def connect_league(self, websocket: WebSocket, league_id: str, user_id: str):
        await websocket.accept()
        if league_id not in self.league_rooms:
            self.league_rooms[league_id] = set()
        self.league_rooms[league_id].add((websocket, user_id))

    def disconnect_league(self, websocket: WebSocket, league_id: str, user_id: str):
        if league_id in self.league_rooms:
            self.league_rooms[league_id].discard((websocket, user_id))
            if not self.league_rooms[league_id]:
                del self.league_rooms[league_id]

    async def connect_user(self, websocket: WebSocket, user_id: str):
        await websocket.accept()
        self.user_connections[user_id] = websocket

    def disconnect_user(self, user_id: str):
        self.user_connections.pop(user_id, None)

    async def broadcast_to_league(self, league_id: str, message: dict):
        if league_id not in self.league_rooms:
            return
        dead = set()
        data = json.dumps(message, default=str)
        for ws, uid in self.league_rooms[league_id].copy():
            try:
                await ws.send_text(data)
            except Exception:
                dead.add((ws, uid))
        for item in dead:
            self.league_rooms[league_id].discard(item)

    async def send_to_user(self, user_id: str, message: dict):
        ws = self.user_connections.get(user_id)
        if ws:
            try:
                await ws.send_text(json.dumps(message, default=str))
            except Exception:
                self.disconnect_user(user_id)


manager = ConnectionManager()


@router.websocket("/ws/leagues/{league_id}")
async def league_websocket(
    websocket: WebSocket,
    league_id: str,
    token: str = Query(...),
    db: Session = Depends(get_db),
):
    user_id = decode_token(token)
    if not user_id:
        await websocket.close(code=4001)
        return

    import asyncio
    manager.loop = asyncio.get_running_loop()

    # "all" is the global ranked room: any authenticated user may listen for
    # match_found / matchup_resolved events — no league membership required.
    if league_id != "all":
        league = db.query(League).filter(League.id == league_id).first()
        if not league:
            await websocket.close(code=4004)
            return

        is_member = db.query(LeagueMember).filter(
            LeagueMember.league_id == league_id,
            LeagueMember.user_id == user_id,
        ).first()
        if not is_member:
            await websocket.close(code=4003)
            return

    await manager.connect_league(websocket, league_id, user_id)
    # Personal channel: targeted events (your match was found) reach the user
    # regardless of which room they joined.
    manager.user_connections[user_id] = websocket

    # Send current standings on connect — hydrate usernames from user-service
    members = (
        db.query(LeagueMember)
        .filter(LeagueMember.league_id == league_id)
        .order_by(LeagueMember.points.desc())
        .all()
    )
    user_ids = [m.user_id for m in members]
    user_profiles = fetch_usernames(user_ids)
    standings = [
        {
            "user_id": m.user_id,
            "username": user_profiles.get(m.user_id, {}).get("username", m.user_id),
            "avatar_url": user_profiles.get(m.user_id, {}).get("avatar_url"),
            "points": m.points,
            "rank": m.rank,
            "wins": m.wins,
            "losses": m.losses,
        }
        for m in members
    ]
    await websocket.send_text(json.dumps({
        "type": "standing_update",
        "data": {"league_id": league_id, "standings": standings},
    }, default=str))

    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        manager.disconnect_league(websocket, league_id, user_id)
        if manager.user_connections.get(user_id) is websocket:
            manager.disconnect_user(user_id)
