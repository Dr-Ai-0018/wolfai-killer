"""app_readonly.py 的兼容 shim；正式实现已迁至 app.services.lookups。新代码请直接 import 新路径。"""

from app.services.lookups import (
    build_model_catalog,
    count_active_games,
    build_stats_overview_payload,
    get_stats_game_detail_or_404,
    build_admin_config_payload,
)
