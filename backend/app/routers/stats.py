"""
统计查询路由。
"""

from fastapi import APIRouter, Depends, Query

from app.core.runtime import get_game_manager
from app.services.lookups import (
    build_public_game_detail_payload,
    build_public_history_payload,
    build_stats_overview_payload,
    get_stats_game_detail_or_404,
)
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


@router.get("/timeline")
async def get_timeline(
    granularity: str = Query("day", pattern="^(day|game)$", description="day=按 UTC 日期聚合；game=最近 N 局逐局"),
    limit: int = Query(60, ge=1, le=500, description="granularity=game 时返回的最近对局数量"),
):
    """获取对局时间序列。所有 ended_at 为 ISO8601 UTC；duration_s 单位为秒。"""
    return stats_manager.get_timeline(granularity=granularity, limit=limit)


@router.get("/distributions")
async def get_distributions():
    """获取回合数与时长分布。duration.bucket_s / duration_bucket_width_s 单位为秒。"""
    return stats_manager.get_distributions()


@router.get("/llm")
async def get_llm_stats():
    """获取 LLM 调用可靠性统计。failure_rate = failures / calls。"""
    return stats_manager.get_llm_stats()


@router.get("/dashboard")
async def get_dashboard(game_manager = Depends(get_game_manager)):
    """首页看板聚合端点。overview.avg_duration / avg_duration_s 单位为秒。"""
    return {
        "overview": build_stats_overview_payload(stats_manager.get_overview(), game_manager.games.values()),
        "roles": stats_manager.get_role_stats(),
        "personalities": stats_manager.get_personality_stats(),
        "models": stats_manager.get_model_stats(),
        "timeline_recent": stats_manager.get_timeline(granularity="game", limit=60),
        "distributions": stats_manager.get_distributions(),
    }


@router.get("/history")
async def get_history(page: int = 1, per_page: int = 20):
    """获取历史记录"""
    return build_public_history_payload(stats_manager.get_history(page, per_page))


@router.get("/game/{game_id}")
async def get_game_detail(game_id: str):
    """获取单局游戏详情"""
    return build_public_game_detail_payload(get_stats_game_detail_or_404(stats_manager, game_id))
