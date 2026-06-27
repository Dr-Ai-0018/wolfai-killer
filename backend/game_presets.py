"""game_presets.py 的兼容 shim；正式实现已迁至 app.domain.presets。新代码请直接 import 新路径。"""

from app.domain.presets import (
    GAME_PRESETS,
    build_game_preset_catalog,
    get_game_preset,
    apply_game_preset_to_request,
)
