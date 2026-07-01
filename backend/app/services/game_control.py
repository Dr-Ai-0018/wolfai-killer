"""
app.py 普通对局控制接口辅助。
"""

from typing import Any, Dict

from app.services.control import build_success_response, submit_waiting_human_action
from app.services.god_mode import get_engine_or_404
from app.services.task_runner import spawn_engine_task


async def start_game_response(game_manager: Any, game_id: str) -> Dict[str, Any]:
    """启动对局并返回统一响应。"""
    engine = get_engine_or_404(game_manager, game_id)
    spawn_engine_task(engine.start(), engine, label="game_start")
    return build_success_response("Game started")


async def terminate_game_response(game_manager: Any, game_id: str) -> Dict[str, Any]:
    """手动终止对局并走统一结束广播/归档路径。"""
    engine = get_engine_or_404(game_manager, game_id)
    if getattr(engine.phase, "value", engine.phase) == "ended":
        return build_success_response("对局已结束")
    engine.waiting_for_human = None
    engine.human_action_type = None
    engine.human_action_options = {}
    await engine.end_game("手动终止")
    engine.human_response_event.set()
    return build_success_response("对局已终止")


def pause_game_response(game_manager: Any, game_id: str) -> Dict[str, Any]:
    """暂停对局并返回统一响应。"""
    engine = get_engine_or_404(game_manager, game_id)
    engine.pause()
    return build_success_response("Game paused")


def resume_game_response(game_manager: Any, game_id: str) -> Dict[str, Any]:
    """继续对局并返回统一响应。"""
    engine = get_engine_or_404(game_manager, game_id)
    engine.resume()
    return build_success_response("对局已继续")


def submit_action_response(game_manager: Any, game_id: str, action_data: Any) -> Dict[str, Any]:
    """提交真人操作并返回统一响应。"""
    engine = get_engine_or_404(game_manager, game_id)
    return submit_waiting_human_action(engine, action_data)
