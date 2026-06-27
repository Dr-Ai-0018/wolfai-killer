"""app_create.py 的兼容 shim；正式实现已迁至 app.services.game_creation。新代码请直接 import 新路径。"""

from app.services.game_creation import (
    resolve_god_mode_password,
    build_game_setup_kwargs,
    build_preset_response_payload,
    build_create_game_response,
)
