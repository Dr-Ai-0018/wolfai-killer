"""game_resolution.py 的兼容 shim；正式实现已迁至 app.domain.resolution。新代码请直接 import 新路径。"""

from app.domain.resolution import (
    EliminationRuleEffect,
    determine_winner,
    should_disable_powers_for_elder,
    resolve_immediate_elimination_rule,
    find_lover_chain_target,
    BEAUTY_CHAIN_CAUSES,
    WOLF_KING_SHOOT_CAUSES,
    find_beauty_charm_chain_target,
    awaken_wild_children,
)
