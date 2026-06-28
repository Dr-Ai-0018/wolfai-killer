"""game_engine.py 的兼容 shim；正式实现已迁至 app.domain.engine。新代码请直接 import 新路径。"""

from app.domain.engine import (
    Camp,
    GameEngine,
    GameEngineBase,
    GamePhase,
    PERSONALITIES,
    Personality,
    Player,
    Role,
    WOLF_ROLES,
    asyncio,
)
