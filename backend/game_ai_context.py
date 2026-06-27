"""game_ai_context.py 的兼容 shim；正式实现已迁至 app.domain.ai_context。新代码请直接 import 新路径。"""

from app.domain.ai_context import (
    build_system_prompt,
    build_extra_role_info,
    build_context_for_player,
    build_vote_context,
)
