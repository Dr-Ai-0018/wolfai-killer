"""game_night_flow.py 的兼容 shim；正式实现已迁至 app.domain.night.flow。新代码请直接 import 新路径。"""

from app.domain.night.flow import (
    prepare_night_phase,
    run_night_role_sequence,
    execute_night_phase,
)
