"""app_manager.py 的兼容 shim；正式实现已迁至 app.services.game_manager。新代码请直接 import 新路径。"""

from app.services.game_manager import (
    normalize_model_ids,
    parse_model_timeout_overrides,
    load_game_manager_config,
    list_avatar_files,
    GameManager,
)
