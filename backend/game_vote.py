"""game_vote.py 的兼容 shim；正式实现已迁至 app.domain.vote。新代码请直接 import 新路径。"""

from app.domain.vote import (
    VoteRoundResolution,
    apply_vote_rights,
    build_valid_vote_targets,
    build_human_vote_options,
    record_vote_choice,
    count_votes,
    resolve_vote_round,
    build_vote_eliminate_log,
    build_vote_result_log,
    build_skipped_vote_log,
    build_cast_vote_log,
    build_scapegoat_tie_log,
    build_vote_tie_log,
)
