"""game_stats.py 的兼容 shim；正式实现已迁至 app.services.stats_facade。新代码请直接 import 新路径。"""

from app.services.stats_facade import (
    GameStatsManager,
    stats_manager,
)
