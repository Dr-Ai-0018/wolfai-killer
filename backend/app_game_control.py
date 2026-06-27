"""app_game_control.py 的兼容 shim；正式实现已迁至 app.services.game_control。新代码请直接 import 新路径。"""

from app.services.game_control import (
    start_game_response,
    pause_game_response,
    resume_game_response,
    submit_action_response,
)
