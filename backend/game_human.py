"""game_human.py 的兼容 shim；正式实现已迁至 app.domain.human。新代码请直接 import 新路径。"""

from app.domain.human import (
    wait_for_human_action,
    submit_human_action_response,
)
