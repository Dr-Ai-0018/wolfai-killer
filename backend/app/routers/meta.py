"""
元信息与配置查询路由。
"""

import json
import os

from fastapi import APIRouter, Depends

from app.core.runtime import get_game_manager, get_normalize_model_ids
from app.services.lookups import build_model_catalog
from app.domain.presets import build_game_preset_catalog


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
            # 返回 roles 数组
            return data.get("roles", data) if isinstance(data, dict) else data
    except:
        return []


@router.get("/api/config/personalities")
async def get_personalities():
    """Get available personalities"""
    from app.domain.engine import PERSONALITIES
    return [{"code": p.code, "name": p.name, "description": p.description} for p in PERSONALITIES]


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
