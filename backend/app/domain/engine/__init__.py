"""装配 GameEngine 类，按 MRO 顺序混入各 mixin。"""

import asyncio

from .state import GameEngineBase, GamePhase, Player
from .controller import Controller
from .runtime import _WsGatewayMixin, _LoggingMixin
from .queries import _QueriesMixin
from .llm import _LLMMixin, _AIGeneratorsMixin
from .actions import _ActionsMixin
from .orchestration import _OrchestrationMixin
from .snapshot import _SnapshotMixin


class GameEngine(
    _OrchestrationMixin,
    _ActionsMixin,
    _AIGeneratorsMixin,
    _LLMMixin,
    _SnapshotMixin,
    _QueriesMixin,
    _LoggingMixin,
    _WsGatewayMixin,
    GameEngineBase,
):
    """月夜狼人杀对局引擎；由各 mixin 组合而成，GameEngineBase 持有状态。"""
    pass


from app.domain.catalog import Camp, Personality, PERSONALITIES, Role, WOLF_ROLES  # noqa: F401
from .state import GameEngineBase  # noqa: F401

__all__ = [
    "GameEngine",
    "Player",
    "GameEngineBase",
    "GamePhase",
    "Controller",
    "Camp",
    "Role",
    "Personality",
    "PERSONALITIES",
    "WOLF_ROLES",
    "asyncio",
]
