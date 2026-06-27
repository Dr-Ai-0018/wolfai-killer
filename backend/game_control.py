"""game_control.py 的兼容 shim；正式实现已迁至 app.services.control。新代码请直接 import 新路径。"""

from app.services.control import (
    build_success_response,
    submit_waiting_human_action,
)
