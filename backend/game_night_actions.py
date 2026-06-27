"""game_night_actions.py 的兼容 shim；正式实现已迁至 app.domain.night.actions。新代码请直接 import 新路径。"""

from app.domain.night.actions import (
    parse_human_target_response,
    parse_human_witch_heal_response,
    build_fox_action_log,
    build_fox_result_payload,
    build_guard_action_log,
    build_guard_phantom_summary,
    build_fox_lose_power_log,
    build_fox_phantom_summary,
    build_seer_action_log,
    build_seer_result_payload,
    build_seer_phantom_summary,
    build_witch_heal_log,
    build_witch_poison_log,
    build_witch_phantom_summary,
    build_wolf_action_log,
    build_beauty_action_log,
    build_beauty_phantom_summary,
)
