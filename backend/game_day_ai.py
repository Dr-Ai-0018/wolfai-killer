"""game_day_ai.py 的兼容 shim；正式实现已迁至 app.domain.day_ai。新代码请直接 import 新路径。"""

from app.domain.day_ai import (
    random,
    DAY_SPEECH_INSTRUCTION,
    DAY_VOTE_INSTRUCTION,
    build_day_speech_user_prompt,
    build_day_vote_user_prompt,
    parse_ai_vote_response,
    choose_speech_fallback,
    choose_vote_fallback,
    build_llm_messages,
    build_day_vote_scores,
)
