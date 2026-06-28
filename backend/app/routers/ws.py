"""
WebSocket 路由。
"""

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from app.core.runtime import get_game_manager
from app.services.ws_messages import build_connected_payload, build_missing_game_payload, handle_websocket_message


router = APIRouter()


@router.websocket("/ws/{game_id}/{seat}")
async def websocket_endpoint(websocket: WebSocket, game_id: str, seat: int, game_manager = Depends(get_game_manager)):
    """WebSocket connection for real-time game updates"""
    await websocket.accept()
    
    engine = game_manager.get_game(game_id)
    if not engine:
        await websocket.send_json(build_missing_game_payload())
        await websocket.close()
        return
    
    # Register connection
    game_manager.add_connection(game_id, seat, websocket)
    
    # Send initial state
    player = engine.players.get(seat)
    if player:
        await websocket.send_json(build_connected_payload(engine, seat, player))
    
    try:
        while True:
            data = await websocket.receive_json()
            response = handle_websocket_message(engine, seat, data)
            if response is not None:
                await websocket.send_json(response)
    
    except WebSocketDisconnect:
        game_manager.remove_connection(game_id, seat)
    except Exception as e:
        print(f"实时通道错误：{e}")
        game_manager.remove_connection(game_id, seat)
