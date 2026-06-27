"""game_loop.py 的兼容 shim；正式实现已迁至 app.domain.loop。新代码请直接 import 新路径。"""

from app.domain.loop import (
    emit_initial_roles,
    wait_if_paused,
    run_game_round,
)
