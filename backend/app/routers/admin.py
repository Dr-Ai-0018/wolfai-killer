"""
管理员认证、配置入口与响应辅助。
"""

import os
import secrets
from datetime import UTC, datetime
from typing import Any, Dict, List, Optional

import httpx
from dotenv import set_key
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.services.admin_config import fetch_remote_model_ids, update_admin_config_state
from app.core.auth import create_admin_token, get_admin_password, verify_token
from app.core.runtime import get_game_manager, get_normalize_model_ids
from app.services.lookups import build_admin_config_payload
from app.schemas.requests import AdminConfigUpdate, AdminLoginRequest, FetchModelsRequest


router = APIRouter(prefix="/api/admin")
security = HTTPBearer(auto_error=False)
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))


def build_admin_check_payload(admin_password: str | None) -> Dict[str, Any]:
    """构建管理员是否已配置的响应。"""
    configured = bool(admin_password)
    return {
        "configured": configured,
        "message": "管理员密码已配置" if configured else "请在.env中设置WEREWOLF_ADMIN_PASSWORD",
    }


def build_admin_login_success_payload(token_data: Dict[str, Any]) -> Dict[str, Any]:
    """构建管理员登录成功响应。"""
    return {
        "success": True,
        "message": "登录成功",
        **token_data,
    }


def build_admin_refresh_payload(token_data: Dict[str, Any]) -> Dict[str, Any]:
    """构建管理员凭证刷新成功响应。"""
    return {
        "success": True,
        "message": "登录凭证已刷新",
        **token_data,
    }


def build_admin_verify_payload(admin: Dict[str, Any]) -> Dict[str, Any]:
    """构建管理员 token 校验成功响应。"""
    return {
        "valid": True,
        "admin": admin.get("sub"),
        "expires_at": datetime.fromtimestamp(admin.get("exp", 0), tz=UTC).isoformat().replace("+00:00", "Z"),
    }


def build_admin_config_updated_response() -> Dict[str, Any]:
    """构建管理员配置更新成功响应。"""
    return {"success": True, "message": "配置已更新"}


def build_fetch_models_success_response(model_ids: List[str]) -> Dict[str, Any]:
    """构建远程模型拉取成功响应。"""
    return {
        "success": True,
        "models": model_ids,
        "model_ids": model_ids,
        "total": len(model_ids),
    }


def build_fetch_models_error_response(error: Exception) -> Dict[str, Any]:
    """构建远程模型拉取失败响应。"""
    if isinstance(error, ValueError):
        message = str(error)
    elif isinstance(error, httpx.HTTPStatusError):
        message = f"HTTP {error.response.status_code}: {error.response.text[:200]}"
    else:
        message = str(error)
    return {"success": False, "message": message}


def build_god_mode_verify_response(password: str, expected_password: Optional[str]) -> Dict[str, Any]:
    """构建上帝模式密码验证响应。"""
    if not expected_password:
        return {"success": False, "message": "本局游戏未启用上帝模式"}
    if password == expected_password:
        return {"success": True, "message": "验证成功"}
    return {"success": False, "message": "密码错误"}


def get_set_key():
    return set_key


async def get_current_admin(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """Dependency to verify admin JWT token"""
    if not credentials:
        raise HTTPException(status_code=401, detail="需要登录认证")

    payload = verify_token(credentials.credentials)
    if payload.get("role") != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")

    return payload


@router.get("/check")
async def check_admin_status():
    """Check if admin password is configured"""
    return build_admin_check_payload(get_admin_password())


@router.post("/login")
async def admin_login(request: AdminLoginRequest):
    """Admin login - returns JWT token"""
    admin_pwd = get_admin_password()
    if not admin_pwd:
        raise HTTPException(status_code=503, detail="管理员密码未配置，请在.env中设置WEREWOLF_ADMIN_PASSWORD")

    if secrets.compare_digest(request.password, admin_pwd):
        return build_admin_login_success_payload(create_admin_token())

    raise HTTPException(status_code=403, detail="密码错误")


@router.post("/refresh")
async def refresh_admin_token(admin: dict = Depends(get_current_admin)):
    """Refresh JWT token"""
    return build_admin_refresh_payload(create_admin_token())


@router.get("/verify")
async def verify_admin_token(admin: dict = Depends(get_current_admin)):
    """Verify current token is valid"""
    return build_admin_verify_payload(admin)


@router.get("/config")
async def get_admin_config(
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
    normalize_model_ids = Depends(get_normalize_model_ids),
):
    """获取当前配置（脱敏）"""
    return build_admin_config_payload(game_manager.config, normalize_model_ids)


@router.post("/config")
async def update_admin_config(
    request: AdminConfigUpdate,
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
    normalize_model_ids = Depends(get_normalize_model_ids),
    set_key_fn = Depends(get_set_key),
):
    """更新配置"""
    env_path = os.path.join(BACKEND_DIR, ".env")
    config_path = os.path.join(BACKEND_DIR, "config.yaml")
    requested_model_ids = request.model_ids if request.model_ids is not None else request.models
    update_admin_config_state(
        game_config=game_manager.config,
        env_path=env_path,
        config_path=config_path,
        api_url=request.api_url,
        api_key=request.api_key,
        requested_model_ids=requested_model_ids,
        normalize_model_ids=normalize_model_ids,
        set_key_fn=set_key_fn,
    )

    return build_admin_config_updated_response()


@router.post("/fetch-models")
async def fetch_remote_models(
    request: FetchModelsRequest,
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
):
    """从远程API获取模型列表"""
    try:
        model_ids = await fetch_remote_model_ids(
            api_config=game_manager.config.get("api", {}),
            api_url=request.api_url,
            api_key=request.api_key,
            async_client_cls=httpx.AsyncClient,
        )
        return build_fetch_models_success_response(model_ids)
    except ValueError as e:
        return build_fetch_models_error_response(e)
    except httpx.HTTPStatusError as e:
        return build_fetch_models_error_response(e)
    except Exception as e:
        return build_fetch_models_error_response(e)
