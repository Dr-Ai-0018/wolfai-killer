"""
统计查询路由。
"""

from fastapi import APIRouter, Depends

from app.core.runtime import get_game_manager
from app.services.lookups import build_stats_overview_payload, get_stats_game_detail_or_404
from app.services.stats_facade import stats_manager


router = APIRouter(prefix="/api/stats")


@router.get("/overview")
async def get_stats(game_manager = Depends(get_game_manager)):
    """获取总览统计"""
    return build_stats_overview_payload(stats_manager.get_overview(), game_manager.games.values())


@router.get("/detailed")
async def get_detailed_stats():
    """获取详细统计数据"""
    return stats_manager.get_detailed_stats()


@router.get("/roles")
async def get_role_stats():
    """获取角色统计"""
    return stats_manager.get_role_stats()


@router.get("/personalities")
async def get_personality_stats():
    """获取人格统计"""
    return stats_manager.get_personality_stats()


@router.get("/models")
async def get_model_stats():
    """获取模型统计"""
    return stats_manager.get_model_stats()


@router.get("/history")
async def get_history(page: int = 1, per_page: int = 20):
    """获取历史记录"""
    return stats_manager.get_history(page, per_page)


@router.get("/game/{game_id}")
async def get_game_detail(game_id: str):
    """获取单局游戏详情"""
    return get_stats_game_detail_or_404(stats_manager, game_id)
