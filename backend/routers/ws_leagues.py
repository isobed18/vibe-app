import json
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from backend.services.websockets import league_ws_manager
from backend.services.redis_manager import redis_client

router = APIRouter(prefix="/ws", tags=["websockets"])

@router.websocket("/leagues/{league_id}/live")
async def websocket_endpoint(websocket: WebSocket, league_id: str):
    await league_ws_manager.connect(websocket, league_id)
    try:
        # Acknowledge connection
        await league_ws_manager.send_personal_message(
            json.dumps({"type": "system", "message": f"Connected to league {league_id} live stream"}), 
            websocket
        )
        while True:
            # Receive text (can be used for ping/pong or client events)
            data = await websocket.receive_text()
            # Most logic will be 1-way (server to client) for live updates, 
            # but we can handle client messages here if needed.
    except WebSocketDisconnect:
        league_ws_manager.disconnect(websocket, league_id)
