"""
app.py 只读配置与统计响应辅助。
"""

from typing import Any, Callable, Dict, Iterable, List

from fastapi import HTTPException

from app.services.admin_config import ensure_gateway_config, mask_api_key, resolve_api_key


def build_model_catalog(raw_models: Any, normalize_model_ids: Callable[[Any], List[str]]) -> List[Dict[str, str]]:
    """将模型配置转换为前端可消费的列表结构。"""
    return [{"id": model_id, "label": model_id} for model_id in normalize_model_ids(raw_models)]


def count_active_games(games: Iterable[Any]) -> int:
    """统计当前处于进行中的对局数量。"""
    return len([game for game in games if game.phase.value not in ["ended", "waiting"]])


def build_stats_overview_payload(overview: Dict[str, Any], games: Iterable[Any]) -> Dict[str, Any]:
    """构建包含活跃对局数的统计总览响应。"""
    payload = dict(overview)
    payload["active_games"] = count_active_games(games)
    return payload


def get_stats_game_detail_or_404(stats_manager: Any, game_id: str) -> Dict[str, Any]:
    """获取单局详情，不存在时抛 404。"""
    game = stats_manager.get_game_detail(game_id)
    if not game:
        raise HTTPException(status_code=404, detail="未找到该对局")
    return game


def build_public_game_detail_payload(detail: Dict[str, Any]) -> Dict[str, Any]:
    """Completed game history may reveal roles, but never god-only diagnostics."""
    hidden = {"private_logs", "phantom_actions", "takeover_log", "raw_record_path", "log_counts"}
    return {key: value for key, value in detail.items() if key not in hidden}


def build_public_history_payload(history: Dict[str, Any]) -> Dict[str, Any]:
    return {
        **history,
        "games": [build_public_game_detail_payload(game) for game in history.get("games", [])],
    }


def build_admin_config_payload(game_config: Dict[str, Any], normalize_model_ids: Callable[[Any], List[str]]) -> Dict[str, Any]:
    """构建管理员只读配置响应。"""
    api_config = ensure_gateway_config(game_config)
    primary = api_config.get("primary", {})
    model_ids = normalize_model_ids(game_config.get("models", []))
    api_key = resolve_api_key(api_config, primary)
    return {
        "api_url": primary.get("base_url") or api_config.get("base_url", ""),
        "api_key_masked": mask_api_key(api_key),
        "models": model_ids,
        "model_ids": model_ids,
        "default_timeout": api_config.get("default_timeout", 60),
        "model_timeout_map": api_config.get("model_timeout_map", {}),
        "retry_policy": api_config.get("retry_policy", {}),
    }
