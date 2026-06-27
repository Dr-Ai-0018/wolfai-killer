"""game_end.py 的兼容 shim；正式实现已迁至 app.domain.end。新代码请直接 import 新路径。"""

from app.domain.end import (
    build_end_game_logs,
    build_players_info,
    split_logs_by_visibility,
    count_logs_by_type,
    summarize_llm_usage,
    build_game_record,
)
