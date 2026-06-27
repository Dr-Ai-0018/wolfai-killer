"""game_special_roles.py 的兼容 shim；正式实现已迁至 app.domain.special_roles。新代码请直接 import 新路径。"""

from app.domain.special_roles import (
    choose_cupid_pair,
    choose_wild_child_idol,
    parse_cupid_pair_response,
    parse_wild_child_target_response,
    build_cupid_phantom_decision,
    build_cupid_action_log,
    build_lover_info_payload,
    build_wild_child_phantom_decision,
    build_wild_child_action_log,
    build_wild_child_info_payload,
    apply_cupid_pair,
    apply_wild_child_idol,
)
