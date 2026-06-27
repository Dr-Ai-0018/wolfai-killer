"""game_views.py 的兼容 shim；正式实现已迁至 app.services.god_mode。新代码请直接 import 新路径。"""

from app.services.god_mode import (
    get_engine_or_404,
    get_player_or_404,
    verify_god_mode_access,
    build_game_status_payload,
    build_public_logs_payload,
    build_phantom_actions_payload,
)
