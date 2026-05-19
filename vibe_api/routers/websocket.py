"""
WebSocket endpoints for real-time updates.

/ws/leagues/{league_id}?token=JWT  →  live standings & battle updates
/ws/notifications?token=JWT         →  personal notifications

Events broadcast as JSON:
  {type: "rating_update",    data: {matchup_id, post_id, new_avg, rating_count}}
  {type: "matchup_resolved", data: {matchup_id, winner_id, challenger_score, opponent_score}}
  {type: "standing_update",  data: {league_id, standings: [...]}}
  {type: "new_follower",     data: {follower_id, follower_username}}
  {type: "notification",     data: {id, title, body, type}}
"""

import json
import asyncio
from typing import Dict, Set
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query, Depends
from sqlalchemy.orm import Session

from vibe_api.database import get_db
from vibe_api.core.auth import decode_token
from vibe_api.models.user import User
from vibe_api.models.league import League, LeagueMember

router = APIRouter(tags=["websocket"])


# ─── Connection Manager ────────────────────────────────────────────────────────

class ConnectionManager:
    def __init__(self):
        # league_id → set of (websocket, user_id)
        self.league_rooms: Dict[str, Set] = {}
        # user_id → websocket
        self.user_connections: Dict[str, WebSocket] = {}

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


# Global singleton — imported by other routers to broadcast events
manager = ConnectionManager()


# ─── Endpoints ────────────────────────────────────────────────────────────────

@router.websocket("/ws/leagues/{league_id}")
async def league_websocket(
    websocket: WebSocket,
    league_id: str,
    token: str = Query(...),
    db: Session = Depends(get_db),
):
    """
    Connect to a league room for live battle/standing updates.
    Auth via ?token=JWT query param (browser WS doesn't support Authorization header).
    """
    user_id = decode_token(token)
    if not user_id:
        await websocket.close(code=4001)
        return

    user = db.query(User).filter(User.id == user_id, User.is_active == True).first()
    if not user:
        await websocket.close(code=4001)
        return

    league = db.query(League).filter(League.id == league_id).first()
    if not league:
        await websocket.close(code=4004)
        return

    # Must be a member (or admin)
    if not user.is_admin:
        is_member = db.query(LeagueMember).filter(
            LeagueMember.league_id == league_id,
            LeagueMember.user_id == user_id,
        ).first()
        if not is_member:
            await websocket.close(code=4003)
            return

    await manager.connect_league(websocket, league_id, user_id)

    # Send current standing immediately on connect
    members = (
        db.query(LeagueMember)
        .filter(LeagueMember.league_id == league_id)
        .order_by(LeagueMember.points.desc())
        .all()
    )
    standings = [
        {
            "user_id": m.user_id,
            "username": m.user.username,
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
            # Keep connection alive; server pushes events via manager
            data = await websocket.receive_text()
            # Optionally handle client ping
            if data == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        manager.disconnect_league(websocket, league_id, user_id)


@router.websocket("/ws/notifications")
async def notifications_websocket(
    websocket: WebSocket,
    token: str = Query(...),
    db: Session = Depends(get_db),
):
    """
    Personal notification channel.
    """
    user_id = decode_token(token)
    if not user_id:
        await websocket.close(code=4001)
        return

    user = db.query(User).filter(User.id == user_id, User.is_active == True).first()
    if not user:
        await websocket.close(code=4001)
        return

    await manager.connect_user(websocket, user_id)

    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        manager.disconnect_user(user_id)
