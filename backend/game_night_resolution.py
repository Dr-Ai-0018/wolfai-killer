"""game_night_resolution.py 的兼容 shim；正式实现已迁至 app.domain.night.resolution。新代码请直接 import 新路径。"""

from app.domain.night.resolution import (
    should_apply_wolf_kill,
    append_unique_deaths,
    build_night_announcement,
)
