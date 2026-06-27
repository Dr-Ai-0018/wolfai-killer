"""game_first_night.py 的兼容 shim；正式实现已迁至 app.domain.first_night。新代码请直接 import 新路径。"""

from app.domain.first_night import (
    run_cupid_action,
    run_wild_child_action,
)
