"""game_night_ai.py 的兼容 shim；正式实现已迁至 app.domain.night.ai。新代码请直接 import 新路径。"""

from app.domain.night.ai import (
    describe_personality,
    build_recent_public_night_context,
    build_night_llm_messages,
    parse_night_target_response,
    should_use_heal_response,
    parse_witch_poison_response,
    should_witch_heal_fallback,
    build_guard_messages,
    build_wolf_messages,
    build_seer_messages,
    build_witch_heal_messages,
    build_beauty_messages,
    build_wolf_king_shoot_messages,
    build_hunter_shoot_messages,
    build_fox_target_messages,
    build_white_wolf_explode_messages,
    parse_white_wolf_explode_response,
    build_witch_poison_messages,
)
