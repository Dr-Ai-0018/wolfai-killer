"""game_ws.py 的兼容 shim；正式实现已迁至 app.services.ws_messages。新代码请直接 import 新路径。"""

from app.services.ws_messages import (
    build_connected_payload,
    build_missing_game_payload,
    handle_websocket_message,
)
