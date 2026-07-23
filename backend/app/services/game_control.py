"""
app.py 普通对局控制接口辅助。
"""

from typing import Any, Dict

from app.domain.action_pipeline import ActionSource
from app.domain.end import END_REASON_MANUAL_TERMINATION
from app.services.control import build_success_response, submit_waiting_human_action
from app.services.god_mode import get_engine_or_404


async def start_game_response(game_manager: Any, game_id: str) -> Dict[str, Any]:
    """启动对局并返回统一响应。"""
    engine = get_engine_or_404(game_manager, game_id)
    created = game_manager.start_engine(engine)
    return build_success_response("Game started" if created else "对局已启动或当前状态不可重复启动")


async def terminate_game_response(game_manager: Any, game_id: str) -> Dict[str, Any]:
    """手动终止对局并走统一结束广播/归档路径。"""
    engine = get_engine_or_404(game_manager, game_id)
    if getattr(engine.phase, "value", engine.phase) == "ended":
        await game_manager.stop_engine_task(game_id)
        return build_success_response("对局已结束")
    engine.waiting_for_human = None
    engine.human_action_type = None
    engine.human_action_options = {}
    engine.human_action_phase_id = None
    engine.human_response_event.set()
    await game_manager.stop_engine_task(game_id)
    await engine.end_game(None, end_reason=END_REASON_MANUAL_TERMINATION)
    return build_success_response("对局已终止")


def pause_game_response(game_manager: Any, game_id: str) -> Dict[str, Any]:
    """暂停对局并返回统一响应。"""
    engine = get_engine_or_404(game_manager, game_id)
    engine.pause()
    return build_success_response("Game paused")


def resume_game_response(game_manager: Any, game_id: str) -> Dict[str, Any]:
    """继续对局并返回统一响应。"""
    engine = get_engine_or_404(game_manager, game_id)
    game_manager.resume_engine(engine)
    return build_success_response("对局已继续")


def submit_action_response(
    game_manager: Any,
    game_id: str,
    action_data: Any,
    *,
    actor_seat: int | None = None,
    action_type: str | None = None,
    source: ActionSource = ActionSource.HUMAN_REST,
    phase_id: str | None = None,
) -> Dict[str, Any]:
    """提交真人操作并返回统一响应。"""
    engine = get_engine_or_404(game_manager, game_id)
    return submit_waiting_human_action(
        engine,
        action_data,
        actor_seat=actor_seat,
        action_type=action_type,
        source=source,
        phase_id=phase_id,
    )
