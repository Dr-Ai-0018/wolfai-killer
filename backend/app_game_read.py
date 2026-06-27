"""app_game_read.py 的兼容 shim；正式实现已迁至 app.services.game_read。新代码请直接 import 新路径。"""

from app.services.game_read import (
    get_game_status_response,
    get_game_players_response,
    get_game_player_view_response,
    get_game_log_response,
)
