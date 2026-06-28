"""运行期单例：GameManager + 工具函数注入入口。
统一替代各 router 里"模块级 None + configure_xxx_router 后填充"的旧模式。
"""

from typing import Optional

from app.services.game_manager import GameManager, normalize_model_ids as _normalize_model_ids

_game_manager: Optional[GameManager] = None


def init_runtime(game_manager: GameManager) -> None:
    global _game_manager
    _game_manager = game_manager


def get_game_manager() -> GameManager:
    if _game_manager is None:
        raise RuntimeError("runtime 尚未初始化，请先在 app/main.py 里调 init_runtime")
    return _game_manager


def get_normalize_model_ids():
    return _normalize_model_ids
