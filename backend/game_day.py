"""game_day.py 的兼容 shim；正式实现已迁至 app.domain.day。新代码请直接 import 新路径。"""

from app.domain.day import (
    build_human_speech_options,
    resolve_human_speech,
    build_speech_log,
)
