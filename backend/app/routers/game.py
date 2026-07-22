"""
游戏 REST 路由。
"""

from fastapi import APIRouter, Depends, HTTPException, Header
from fastapi.responses import JSONResponse

from app.routers.admin import build_god_mode_verify_response
from app.core.runtime import get_game_manager
from app.services.game_creation import build_create_game_response, build_game_setup_kwargs, resolve_god_mode_password
from app.services.game_control import (
    pause_game_response,
    resume_game_response,
    start_game_response,
    submit_action_response,
    terminate_game_response,
)
from app.services.game_read import (
    get_game_log_response,
    get_game_player_view_response,
    get_game_players_response,
    get_game_status_response,
)
from app.schemas.requests import (
    ActionRequest,
    CreateGameRequest,
    GodModeVerifyRequest,
    ReleaseRequest,
    TakeoverRequest,
    validate_role_balance,
)
from app.domain.presets import apply_game_preset_to_request, get_game_preset
from app.services.god_mode import build_phantom_actions_payload, get_engine_or_404, verify_god_mode_access
from app.services.takeover_service import build_takeover_log_payload, release_seat, takeover_seat
from app.services.seat_access import verify_player_view_access
from app.domain.action_pipeline import ActionSource


router = APIRouter(prefix="/api/game")


@router.post("/create")
async def create_game(request: CreateGameRequest, game_manager = Depends(get_game_manager)):
    """Create a new game"""
    preset = get_game_preset(request.preset_id)
    if request.preset_id and not preset:
        raise HTTPException(status_code=400, detail="预设板子不存在")
    apply_game_preset_to_request(request, preset)
    validate_role_balance(request.total_players, request.role_config, request.num_wolves)
    god_mode_password = resolve_god_mode_password(request.god_mode)
    
    engine = game_manager.create_game(
        human_seats=request.human_seats,
        total_players=request.total_players,
        num_wolves=request.num_wolves,
        role_config=request.role_config,
        god_mode_password=god_mode_password
    )
    
    avatars = game_manager.get_avatars()
    await engine.setup(**build_game_setup_kwargs(request, avatars))

    return build_create_game_response(engine, preset)


@router.get("/{game_id}/status")
async def get_game_status(game_id: str, game_manager = Depends(get_game_manager)):
    """Get game status"""
    return get_game_status_response(game_manager, game_id)


@router.get("/{game_id}/players")
async def get_players(game_id: str, game_manager = Depends(get_game_manager)):
    """Get players list"""
    return get_game_players_response(game_manager, game_id)


@router.get("/{game_id}/player/{seat}")
async def get_player_view(
    game_id: str,
    seat: int,
    x_seat_secret: str = Header(default="", alias="X-Seat-Secret"),
    x_god_password: str = Header(default="", alias="X-God-Password"),
    game_manager = Depends(get_game_manager),
):
    """Get player's private view"""
    return get_game_player_view_response(game_manager, game_id, seat, x_seat_secret, x_god_password)


@router.get("/{game_id}/log")
async def get_game_log(game_id: str, offset: int = 0, limit: int = 100, game_manager = Depends(get_game_manager)):
    """Get game logs"""
    return get_game_log_response(game_manager, game_id, offset, limit)


@router.post("/{game_id}/start")
async def start_game(game_id: str, game_manager = Depends(get_game_manager)):
    """Start the game"""
    return await start_game_response(game_manager, game_id)


@router.post("/{game_id}/pause")
async def pause_game(game_id: str, game_manager = Depends(get_game_manager)):
    """Pause the game"""
    return pause_game_response(game_manager, game_id)


@router.post("/{game_id}/resume")
async def resume_game(game_id: str, game_manager = Depends(get_game_manager)):
    """Resume the game"""
    return resume_game_response(game_manager, game_id)


@router.post("/{game_id}/terminate")
async def terminate_game(game_id: str, game_manager = Depends(get_game_manager)):
    """Terminate the game manually"""
    return await terminate_game_response(game_manager, game_id)


@router.post("/{game_id}/action")
async def submit_action(
    game_id: str,
    request: ActionRequest,
    x_seat_secret: str = Header(default="", alias="X-Seat-Secret"),
    game_manager = Depends(get_game_manager),
):
    """Submit human player action (REST fallback)"""
    engine = get_engine_or_404(game_manager, game_id)
    actor_seat = request.actor_seat if request.actor_seat is not None else engine.waiting_for_human
    if actor_seat is None:
        return {"success": False, "code": "no_pending_action", "message": "当前没有待提交的玩家操作"}
    verify_player_view_access(engine, actor_seat, x_seat_secret)
    return submit_action_response(
        game_manager,
        game_id,
        request.data,
        actor_seat=actor_seat,
        action_type=request.action_type,
        source=ActionSource.HUMAN_REST,
        phase_id=request.phase_id,
    )


@router.post("/{game_id}/takeover")
async def takeover_game_seat(
    game_id: str,
    request: TakeoverRequest,
    game_manager = Depends(get_game_manager),
):
    engine = get_engine_or_404(game_manager, game_id)
    status_code, payload = await takeover_seat(
        engine,
        target_seat=request.target_seat,
        password=request.password,
        my_dead_seat=request.my_dead_seat,
    )
    return JSONResponse(status_code=status_code, content=payload)


@router.post("/{game_id}/release")
async def release_game_seat(
    game_id: str,
    request: ReleaseRequest,
    game_manager = Depends(get_game_manager),
):
    engine = get_engine_or_404(game_manager, game_id)
    status_code, payload = await release_seat(engine, request.seat)
    return JSONResponse(status_code=status_code, content=payload)


@router.post("/{game_id}/god-mode/verify")
async def verify_god_mode(game_id: str, request: GodModeVerifyRequest, game_manager = Depends(get_game_manager)):
    """验证上帝模式密码"""
    engine = get_engine_or_404(game_manager, game_id)
    return build_god_mode_verify_response(request.password, engine.god_mode_password)


@router.get("/{game_id}/god-mode/logs")
async def get_god_mode_logs(
    game_id: str,
    offset: int = 0,
    limit: int = 100,
    x_god_password: str = Header(default="", alias="X-God-Password"),
    game_manager = Depends(get_game_manager),
):
    """获取上帝模式日志（含私密）。密码走 X-God-Password header，避免泄漏到 access log / browser history。"""
    engine = get_engine_or_404(game_manager, game_id)
    verify_god_mode_access(engine, x_god_password)
    return {"logs": engine.logs[offset:offset+limit], "total": len(engine.logs)}


@router.get("/{game_id}/god-mode/players")
async def get_god_mode_players(
    game_id: str,
    x_god_password: str = Header(default="", alias="X-God-Password"),
    game_manager = Depends(get_game_manager),
):
    """获取所有玩家完整身份信息。密码走 X-God-Password header。"""
    engine = get_engine_or_404(game_manager, game_id)
    verify_god_mode_access(engine, x_god_password)
    return [p.to_private_dict(engine.players) for p in engine.players.values()]


@router.get("/{game_id}/god-mode/takeover-log")
async def get_god_mode_takeover_log(
    game_id: str,
    offset: int = 0,
    limit: int = 100,
    x_god_password: str = Header(default="", alias="X-God-Password"),
    game_manager = Depends(get_game_manager),
):
    engine = get_engine_or_404(game_manager, game_id)
    verify_god_mode_access(engine, x_god_password)
    return build_takeover_log_payload(engine, offset, limit)


@router.get("/{game_id}/phantom-actions")
async def get_phantom_actions(game_id: str, game_manager = Depends(get_game_manager)):
    """获取冥界复盘数据 - 死亡角色的虚拟行动记录（仅游戏结束后可见）"""
    engine = get_engine_or_404(game_manager, game_id)
    return build_phantom_actions_payload(engine)
