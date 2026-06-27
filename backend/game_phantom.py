"""game_phantom.py 的兼容 shim；正式实现已迁至 app.domain.phantom。新代码请直接 import 新路径。"""

from app.domain.phantom import (
    asyncio,
    sleep_for_missing_role,
    sleep_for_dead_human,
    run_phantom_role_action,
    pick_random_candidate,
)
