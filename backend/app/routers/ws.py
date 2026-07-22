"""
WebSocket 路由。
"""

import asyncio

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect

from app.core.runtime import get_game_manager
from app.services.ws_messages import (
    build_authentication_required_payload,
    build_connected_payload,
    build_invalid_seat_secret_payload,
    build_missing_game_payload,
    extract_authentication_secret,
    handle_websocket_message,
)
from app.services.seat_access import verify_player_view_access


router = APIRouter()
WS_AUTH_TIMEOUT_SECONDS = 5.0


async def _send_terminal_error(websocket: WebSocket, payload: dict) -> None:
    await websocket.send_json(payload)
    await websocket.close(code=1008)


@router.websocket("/ws/{game_id}/{seat}")
async def websocket_endpoint(websocket: WebSocket, game_id: str, seat: int, game_manager = Depends(get_game_manager)):
    """WebSocket connection for real-time game updates"""
    await websocket.accept()
    
    engine = game_manager.get_game(game_id)
    if not engine:
        await websocket.send_json(build_missing_game_payload())
        await websocket.close()
        return

    # 迁移窗口：旧前端仍可使用 query；新前端应在无凭据 URL 上发送首帧
    # {"type":"authenticate","seat_secret":"..."}，避免 secret 进入 access log。
    seat_secret = websocket.query_params.get("seat_secret", "")
    if not seat_secret:
        try:
            auth_frame = await asyncio.wait_for(
                websocket.receive_json(),
                timeout=WS_AUTH_TIMEOUT_SECONDS,
            )
        except WebSocketDisconnect:
            return
        except asyncio.TimeoutError:
            await _send_terminal_error(websocket, build_authentication_required_payload())
            return
        except (ValueError, RuntimeError):
            await _send_terminal_error(websocket, build_authentication_required_payload())
            return
        seat_secret = extract_authentication_secret(auth_frame) or ""
        if not seat_secret:
            await _send_terminal_error(websocket, build_authentication_required_payload())
            return

    try:
        verify_player_view_access(engine, seat, seat_secret)
    except HTTPException:
        await _send_terminal_error(websocket, build_invalid_seat_secret_payload())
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
