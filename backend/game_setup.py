"""game_setup.py 的兼容 shim；正式实现已迁至 app.domain.setup。新代码请直接 import 新路径。"""

from app.domain.setup import (
    build_shuffled_roles,
    build_shuffled_avatars,
    resolve_ai_model_name,
    build_player_specs,
    assign_mason_peers,
)
