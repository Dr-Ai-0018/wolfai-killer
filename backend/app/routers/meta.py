"""
元信息与配置查询路由。
"""

import json
import os

from fastapi import APIRouter, Depends

from app.core.runtime import get_game_manager, get_normalize_model_ids
from app.domain.catalog import load_personality_catalog, normalize_role_item
from app.services.lookups import build_model_catalog
from app.domain.presets import build_game_preset_catalog
from app.services import portrait_service
from app.services.stats_facade import stats_manager


router = APIRouter()
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))


@router.get("/")
async def root():
    return {"name": "月夜狼人杀接口", "version": "2.0.0"}


@router.get("/api/config/roles")
async def get_roles():
    """Get available roles"""
    roles_path = os.path.join(BACKEND_DIR, "data", "roles.json")
    try:
        with open(roles_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        roles = data.get("roles", data) if isinstance(data, dict) else data
        normalized_roles = [normalize_role_item(item) for item in roles if isinstance(item, dict)]
        return [
            role for role in normalized_roles
            if role.get("active", True) and role.get("show_on_home", True)
        ]
    except:
        return []


@router.get("/api/config/personalities")
async def get_personalities():
    """Get available personalities"""
    return load_personality_catalog()


@router.get("/api/config/role-portraits/manifest")
async def get_role_portraits_manifest():
    """Get selected role portrait manifest."""
    return portrait_service.read_manifest(stats_manager.engine)


@router.get("/api/config/models")
async def get_models(
    game_manager = Depends(get_game_manager),
    normalize_model_ids = Depends(get_normalize_model_ids),
):
    """Get available AI models"""
    return build_model_catalog(game_manager.config.get("models", []), normalize_model_ids)


@router.get("/api/config/presets")
async def get_presets():
    """Get available official-style game presets"""
    return build_game_preset_catalog()
