"""game_night_roles.py 的兼容 shim；正式实现已迁至 app.domain.night.roles。新代码请直接 import 新路径。"""

from app.domain.night.roles import (
    run_guard_action,
    run_wolf_action,
    run_beauty_action,
    run_fox_action,
    run_seer_action,
    run_witch_action,
)
