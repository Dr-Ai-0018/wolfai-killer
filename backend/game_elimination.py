"""game_elimination.py 的兼容 shim；正式实现已迁至 app.domain.elimination。新代码请直接 import 新路径。"""

from app.domain.elimination import (
    resolve_immediate_elimination,
    apply_primary_elimination,
    resolve_post_elimination_effects,
    resolve_super_saint_revenge,
    HUNTER_SHOOT_BLOCKED_CAUSES,
    resolve_hunter_chain,
    resolve_wolf_king_chain,
)
