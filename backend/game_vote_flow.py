"""game_vote_flow.py 的兼容 shim；正式实现已迁至 app.domain.vote_flow。新代码请直接 import 新路径。"""

from app.domain.vote_flow import (
    collect_vote_round,
    resolve_vote_outcome,
)
