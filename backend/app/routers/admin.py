"""
管理员认证、配置入口与响应辅助。
"""

import os
import logging
import secrets
import time
from datetime import UTC, date, datetime
from typing import Any, Dict, List, Optional

import httpx
from dotenv import set_key
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.services.admin_config import (
    build_gateway_payload,
    delete_fallback_gateway,
    ensure_gateway_config,
    fetch_remote_model_ids,
    resolve_api_key,
    resolve_endpoint_base_url,
    update_admin_config_state,
    update_primary_gateway,
    upsert_fallback_gateway,
)
from app.core.auth import create_admin_token, get_admin_password, verify_token
from app.core.runtime import get_game_manager, get_normalize_model_ids
from app.services.lookups import build_admin_config_payload
from app.schemas.requests import (
    AdminConfigUpdate,
    AdminLoginRequest,
    ArchiveCleanupRequest,
    ArchiveDeleteRequest,
    ArchiveTagRequest,
    FetchModelsRequest,
    GatewayDiscoveryRequest,
    GatewayEndpointModelsUpdate,
    GatewayFallbackUpsert,
    GatewayModelCatalogUpdate,
    GatewayModelChannelsUpdate,
    GatewayPrimaryUpdate,
    PresetCreateRequest,
    PresetUpdateRequest,
    PortraitDeleteRequest,
    PortraitGenerateRequest,
    PortraitSelectRequest,
    RecoveryBatchRequest,
    RecoveryMutationRequest,
    RoleCreateRequest,
    RolePromptUpdateRequest,
    RoleUpdateRequest,
    RulesUpdateRequest,
    TacticCreateRequest,
    TacticPreviewRequest,
    TacticUpdateRequest,
    TemperCreateRequest,
    TemperPreviewRequest,
    TemperUpdateRequest,
)
from app.domain.presets import (
    build_game_preset_catalog,
    create_game_preset,
    delete_game_preset,
    update_game_preset,
)
from app.services.archives_service import (
    cleanup_archives,
    delete_archive,
    export_archive,
    get_archive_dashboard,
    tag_archive,
)
from app.services import catalog_admin, portrait_service, prompt_repo
from app.services.lookups import build_stats_overview_payload, get_stats_game_detail_or_404
from app.services.llm_client import LLMError, extract_response_text
from app.services.llm_registry import (
    check_registry_version,
    ensure_llm_registry,
    record_discovery,
    set_endpoint_models,
    set_model_channels,
    soft_delete_model,
    upsert_models,
    write_llm_registry_config,
)
from app.services.prompt_repo import PromptRenderError
from app.services.recovery_admin import (
    apply_recovery_action,
    build_recovery_dashboard,
    manage_recovery_batch,
)
from app.services.rules import ensure_rules_config, update_rules_config
from app.services.stats_facade import stats_manager
from app.services.telemetry_service import (
    build_health_payload,
    build_usage_report,
    tail_game_logs,
    usage_report_csv,
)


logger = logging.getLogger(__name__)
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
    """构建不包含上游正文、URL 或凭据的远程模型拉取失败响应。"""
    if isinstance(error, ValueError):
        message = str(error)
    elif isinstance(error, httpx.HTTPStatusError):
        status_code = error.response.status_code
        if status_code in (401, 403):
            category = "上游认证失败"
        elif status_code in (408, 425, 429):
            category = "上游暂时限流"
        elif status_code >= 500:
            category = "上游服务暂时不可用"
        else:
            category = "上游请求被拒绝"
        message = f"HTTP {status_code}: {category}"
    elif isinstance(error, httpx.TimeoutException):
        message = "请求超时"
    elif isinstance(error, httpx.RequestError):
        message = "网络连接失败"
    else:
        message = "远程模型获取失败"
    return {"success": False, "message": message}


def get_gateway_paths() -> tuple[str, str]:
    return os.path.join(BACKEND_DIR, ".env"), os.path.join(BACKEND_DIR, "config.yaml")


async def probe_gateway_endpoint(
    api_config: Dict[str, Any],
    endpoint: Dict[str, Any],
    configured_model_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    base_url = str(endpoint.get("base_url") or "").rstrip("/")
    api_key = resolve_api_key(api_config, endpoint)
    if not base_url:
        raise ValueError("API 地址不能为空")
    if not api_key:
        raise ValueError("API Key 未配置")
    url = base_url if base_url.endswith("/v1") else f"{base_url}/v1"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            f"{url}/models",
            headers=headers,
        )
        resp.raise_for_status()
        data = resp.json()
        model_ids = []
        if isinstance(data, dict) and isinstance(data.get("data"), list):
            model_ids = [item.get("id") for item in data["data"] if isinstance(item, dict) and item.get("id")]
        configured_models = list(dict.fromkeys(configured_model_ids or []))
        unsupported_models = [model for model in configured_models if model not in model_ids]
        completion_probes = []
        for model in configured_models:
            if model in unsupported_models:
                completion_probes.append({
                    "model": model,
                    "success": False,
                    "category": "model_not_listed",
                    "status_code": None,
                    "content_nonempty": False,
                })
                continue
            completion_probes.append(
                await probe_gateway_completion(client, url, headers, model)
            )
    completion_failed_models = [
        item["model"] for item in completion_probes if not item["success"]
    ]
    gateway_valid = not unsupported_models and not completion_failed_models
    if unsupported_models:
        message = f"配置模型不受支持：{', '.join(unsupported_models)}"
    elif completion_failed_models:
        message = f"真实生成探测失败：{', '.join(completion_failed_models)}"
    else:
        message = "模型目录与真实生成探测通过"
    return {
        "success": gateway_valid,
        "message": message,
        "catalog_reachable": True,
        "endpoint": endpoint.get("id", "primary"),
        "model_ids": model_ids,
        "total": len(model_ids),
        "configured_model_ids": configured_models,
        "unsupported_configured_model_ids": unsupported_models,
        "configuration_valid": not unsupported_models,
        "completion_probes": completion_probes,
        "completion_successful_models": [
            item["model"] for item in completion_probes if item["success"]
        ],
        "completion_failed_models": completion_failed_models,
        "generation_valid": not completion_failed_models,
        "gateway_valid": gateway_valid,
    }


def get_gateway_endpoint_config(api_config: Dict[str, Any], endpoint_id: str) -> Dict[str, Any]:
    if endpoint_id == "primary":
        endpoint = dict(api_config["primary"])
        endpoint["id"] = "primary"
        endpoint.setdefault("label", "主渠道")
        endpoint.setdefault("priority", 0)
        endpoint.setdefault("active", True)
        return endpoint
    endpoint = next(
        (dict(item) for item in api_config.get("fallbacks", []) if item.get("id") == endpoint_id),
        None,
    )
    if endpoint is None:
        raise KeyError(endpoint_id)
    return endpoint


async def probe_gateway_completion(
    client: httpx.AsyncClient,
    api_v1_url: str,
    headers: Dict[str, str],
    model: str,
) -> Dict[str, Any]:
    """Run one minimal real Responses probe without exposing prompt or error body."""

    base_result = {
        "model": model,
        "success": False,
        "category": "unknown_error",
        "status_code": None,
        "content_nonempty": False,
    }
    try:
        response = await client.post(
            f"{api_v1_url}/responses",
            headers=headers,
            json={
                "model": model,
                "instructions": "Return exactly OK.",
                "input": [{"role": "user", "content": "Health check."}],
                "temperature": 0,
                "max_output_tokens": 8,
                "stream": False,
                "store": False,
            },
            timeout=20,
        )
    except httpx.TimeoutException:
        return {**base_result, "category": "timeout"}
    except httpx.RequestError:
        return {**base_result, "category": "network_error"}

    status_code = response.status_code
    if status_code in (401, 403):
        return {**base_result, "category": "authentication_error", "status_code": status_code}
    if status_code in (408, 425, 429):
        return {**base_result, "category": "retryable_client_error", "status_code": status_code}
    if status_code >= 500:
        return {**base_result, "category": "retryable_server_error", "status_code": status_code}
    if status_code >= 400:
        return {**base_result, "category": "request_rejected", "status_code": status_code}

    try:
        payload = response.json()
    except (TypeError, ValueError):
        return {**base_result, "category": "invalid_response", "status_code": status_code}
    content_nonempty = bool(
        extract_response_text(payload) if isinstance(payload, dict) else ""
    )
    return {
        **base_result,
        "success": content_nonempty,
        "category": "ok" if content_nonempty else "empty_response",
        "status_code": status_code,
        "content_nonempty": content_nonempty,
    }


def build_god_mode_verify_response(password: str, expected_password: Optional[str]) -> Dict[str, Any]:
    """构建上帝模式密码验证响应。"""
    if not expected_password:
        return {"success": False, "message": "本局游戏未启用上帝模式"}
    if password == expected_password:
        return {"success": True, "message": "验证成功"}
    return {"success": False, "message": "密码错误"}


def get_set_key():
    return set_key


def _admin_catalog_error(error: Exception) -> HTTPException:
    if isinstance(error, KeyError):
        return HTTPException(status_code=404, detail="资源不存在")
    if isinstance(error, ValueError):
        return HTTPException(status_code=409, detail=str(error))
    return HTTPException(status_code=400, detail=str(error))


def _admin_tactic_error(error: Exception) -> HTTPException:
    if isinstance(error, KeyError):
        return HTTPException(status_code=404, detail="模板不存在")
    if isinstance(error, PromptRenderError):
        return HTTPException(status_code=400, detail=str(error))
    if isinstance(error, ValueError):
        return HTTPException(status_code=409, detail=str(error))
    if isinstance(error, LLMError):
        logger.warning(
            "tactic_preview_upstream_failed error_type=%s upstream_status=%s",
            type(error).__name__,
            getattr(error, "status_code", None),
        )
        return HTTPException(status_code=502, detail="预览模型请求失败，请检查主渠道与上游模型状态")
    return HTTPException(status_code=400, detail=str(error))


def _admin_portrait_error(error: Exception) -> HTTPException:
    if isinstance(error, KeyError):
        return HTTPException(status_code=404, detail="资源不存在")
    if isinstance(error, PermissionError):
        return HTTPException(status_code=409, detail=str(error))
    if isinstance(error, ValueError):
        return HTTPException(status_code=400, detail=str(error))
    return HTTPException(status_code=400, detail=str(error))


def _admin_rules_error(error: Exception) -> HTTPException:
    if isinstance(error, KeyError):
        return HTTPException(status_code=404, detail="资源不存在")
    if isinstance(error, PermissionError):
        return HTTPException(status_code=403, detail=str(error))
    if isinstance(error, ValueError):
        return HTTPException(status_code=409, detail=str(error))
    return HTTPException(status_code=400, detail=str(error))


def _admin_recovery_error(error: Exception) -> HTTPException:
    if isinstance(error, KeyError):
        return HTTPException(status_code=404, detail=str(error).strip("'"))
    if isinstance(error, ValueError):
        return HTTPException(status_code=409, detail=str(error))
    return HTTPException(status_code=400, detail=str(error))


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
    ensure_gateway_config(game_manager.config)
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
        ensure_gateway_config(game_manager.config)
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


@router.get("/gateway")
async def get_gateway_config(
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
    normalize_model_ids = Depends(get_normalize_model_ids),
):
    ensure_gateway_config(game_manager.config)
    return build_gateway_payload(game_manager.config, normalize_model_ids(game_manager.config.get("models", [])))


@router.post("/gateway/primary")
async def update_gateway_primary(
    request: GatewayPrimaryUpdate,
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
    normalize_model_ids = Depends(get_normalize_model_ids),
    set_key_fn = Depends(get_set_key),
):
    env_path, config_path = get_gateway_paths()
    try:
        update_primary_gateway(
            game_config=game_manager.config,
            env_path=env_path,
            config_path=config_path,
            base_url=request.base_url,
            api_key=request.api_key,
            if_updated_at=request.if_updated_at,
            set_key_fn=set_key_fn,
        )
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return build_gateway_payload(game_manager.config, normalize_model_ids(game_manager.config.get("models", [])))


@router.post("/gateway/fallback")
async def upsert_gateway_fallback(
    request: GatewayFallbackUpsert,
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
    normalize_model_ids = Depends(get_normalize_model_ids),
    set_key_fn = Depends(get_set_key),
):
    env_path, config_path = get_gateway_paths()
    try:
        upsert_fallback_gateway(
            game_config=game_manager.config,
            env_path=env_path,
            config_path=config_path,
            fallback_id=request.id,
            label=request.label,
            base_url=request.base_url,
            api_key=request.api_key,
            priority=request.priority,
            active=request.active,
            if_updated_at=request.if_updated_at,
            set_key_fn=set_key_fn,
        )
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return build_gateway_payload(game_manager.config, normalize_model_ids(game_manager.config.get("models", [])))


@router.delete("/gateway/fallback/{fallback_id}")
async def delete_gateway_fallback(
    fallback_id: str,
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
    normalize_model_ids = Depends(get_normalize_model_ids),
):
    _, config_path = get_gateway_paths()
    if not delete_fallback_gateway(game_config=game_manager.config, config_path=config_path, fallback_id=fallback_id):
        raise HTTPException(status_code=404, detail="备用渠道不存在")
    return build_gateway_payload(game_manager.config, normalize_model_ids(game_manager.config.get("models", [])))


@router.post("/gateway/test/{endpoint_id}")
async def test_gateway(
    endpoint_id: str,
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
    normalize_model_ids = Depends(get_normalize_model_ids),
):
    api_config = ensure_gateway_config(game_manager.config)
    try:
        endpoint = get_gateway_endpoint_config(api_config, endpoint_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail="渠道不存在") from error
    try:
        return await probe_gateway_endpoint(
            api_config,
            endpoint,
            normalize_model_ids(game_manager.config.get("models", [])),
        )
    except ValueError as e:
        return {"success": False, "message": str(e)}
    except httpx.TimeoutException:
        return {"success": False, "message": "请求超时"}
    except httpx.HTTPStatusError as e:
        return build_fetch_models_error_response(e)
    except httpx.RequestError:
        return {"success": False, "message": "网络连接失败"}
    except Exception:
        return {"success": False, "message": "渠道试通失败"}


@router.post("/gateway/endpoints/{endpoint_id}/models/discover")
async def discover_gateway_models(
    endpoint_id: str,
    request: GatewayDiscoveryRequest = Body(default_factory=GatewayDiscoveryRequest),
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
):
    """从已保存渠道获取模型并保存最新安全快照。"""

    api_config = ensure_gateway_config(game_manager.config)
    registry = ensure_llm_registry(game_manager.config)
    try:
        check_registry_version(registry, request.if_updated_at)
        endpoint = get_gateway_endpoint_config(api_config, endpoint_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail="渠道不存在") from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    base_url = resolve_endpoint_base_url(endpoint)
    api_key = resolve_api_key(api_config, endpoint)
    started = time.monotonic()
    success = False
    category = "unknown_error"
    model_ids: List[str] = []
    status_code: Optional[int] = None
    try:
        model_ids = await fetch_remote_model_ids(
            api_config=api_config,
            api_url=base_url,
            api_key=api_key,
            async_client_cls=httpx.AsyncClient,
        )
        success = True
        category = "success"
    except ValueError:
        category = "configuration_error"
    except httpx.TimeoutException:
        category = "timeout"
    except httpx.RequestError:
        category = "network_error"
    except httpx.HTTPStatusError as error:
        status_code = error.response.status_code
        category = (
            "authentication_error"
            if status_code in (401, 403)
            else "upstream_error"
        )
    except Exception:
        category = "unknown_error"

    try:
        snapshot = record_discovery(
            game_manager.config,
            endpoint_id=endpoint_id,
            success=success,
            model_ids=model_ids,
            duration_ms=(time.monotonic() - started) * 1000,
            category=category,
            if_updated_at=request.if_updated_at,
        )
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    _, config_path = get_gateway_paths()
    write_llm_registry_config(config_path, game_manager.config)
    return {
        **snapshot,
        "endpoint_label": endpoint.get("label") or endpoint_id,
        "status_code": status_code,
        "configured_model_ids": list(
            ensure_llm_registry(game_manager.config)["endpoint_models"].get(endpoint_id, [])
        ),
    }


@router.put("/gateway/endpoints/{endpoint_id}/models")
async def update_gateway_endpoint_models(
    endpoint_id: str,
    request: GatewayEndpointModelsUpdate,
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
    normalize_model_ids = Depends(get_normalize_model_ids),
):
    api_config = ensure_gateway_config(game_manager.config)
    try:
        get_gateway_endpoint_config(api_config, endpoint_id)
        set_endpoint_models(
            game_manager.config,
            endpoint_id=endpoint_id,
            model_ids=request.model_ids,
            if_updated_at=request.if_updated_at,
            publish_new=request.publish_new,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail="渠道不存在") from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    _, config_path = get_gateway_paths()
    write_llm_registry_config(config_path, game_manager.config)
    return build_gateway_payload(
        game_manager.config,
        normalize_model_ids(game_manager.config.get("models", [])),
    )


@router.put("/gateway/model-catalog")
async def update_gateway_model_catalog(
    request: GatewayModelCatalogUpdate,
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
    normalize_model_ids = Depends(get_normalize_model_ids),
):
    try:
        upsert_models(
            game_manager.config,
            models=request.models,
            if_updated_at=request.if_updated_at,
        )
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    _, config_path = get_gateway_paths()
    write_llm_registry_config(config_path, game_manager.config)
    return build_gateway_payload(
        game_manager.config,
        normalize_model_ids(game_manager.config.get("models", [])),
    )


@router.delete("/gateway/models/{model_id}")
async def delete_gateway_model(
    model_id: str,
    if_updated_at: Optional[str] = Query(default=None),
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
    normalize_model_ids = Depends(get_normalize_model_ids),
):
    try:
        soft_delete_model(
            game_manager.config,
            model_id=model_id,
            if_updated_at=if_updated_at,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail="模型不存在") from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    _, config_path = get_gateway_paths()
    write_llm_registry_config(config_path, game_manager.config)
    return build_gateway_payload(
        game_manager.config,
        normalize_model_ids(game_manager.config.get("models", [])),
    )


@router.put("/gateway/models/{model_id}/channels")
async def update_gateway_model_channels(
    model_id: str,
    request: GatewayModelChannelsUpdate,
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
    normalize_model_ids = Depends(get_normalize_model_ids),
):
    try:
        known_channel_ids = {
            item["id"]
            for item in build_gateway_payload(
                game_manager.config,
                normalize_model_ids(game_manager.config.get("models", [])),
            )["channels"]
        }
        requested_channel_ids = {
            str(item.get("channel_id") or "")
            for item in request.channels
            if item.get("enabled", True)
        }
        unknown = sorted(requested_channel_ids - known_channel_ids)
        if unknown:
            raise KeyError(", ".join(unknown))
        set_model_channels(
            game_manager.config,
            model_id=model_id,
            channels=request.channels,
            if_updated_at=request.if_updated_at,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail=f"模型或渠道不存在：{str(error).strip(chr(39))}") from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    _, config_path = get_gateway_paths()
    write_llm_registry_config(config_path, game_manager.config)
    return build_gateway_payload(
        game_manager.config,
        normalize_model_ids(game_manager.config.get("models", [])),
    )


# ---------- 司二 · roles / 司三 · tempers ----------


@router.get("/roles")
async def get_admin_roles(_: dict = Depends(get_current_admin)):
    return catalog_admin.list_roles_with_prompt_overview()


@router.get("/roles/{code}")
async def get_admin_role(code: str, _: dict = Depends(get_current_admin)):
    try:
        return catalog_admin.get_role(code)
    except KeyError as e:
        raise _admin_catalog_error(e) from e


@router.put("/roles/{code}")
async def update_admin_role(
    code: str,
    request: RoleUpdateRequest,
    _: dict = Depends(get_current_admin),
):
    try:
        return catalog_admin.update_role(
            code,
            request.model_dump(exclude_none=True),
            request.if_updated_at,
        )
    except (KeyError, ValueError) as e:
        raise _admin_catalog_error(e) from e


@router.post("/roles")
async def create_admin_role(
    request: RoleCreateRequest,
    _: dict = Depends(get_current_admin),
):
    try:
        return catalog_admin.create_role(request.model_dump(exclude_none=True))
    except ValueError as e:
        raise _admin_catalog_error(e) from e


@router.delete("/roles/{code}")
async def delete_admin_role(
    code: str,
    if_updated_at: str = Query(...),
    _: dict = Depends(get_current_admin),
):
    try:
        return catalog_admin.soft_delete_role(code, if_updated_at)
    except (KeyError, ValueError) as e:
        raise _admin_catalog_error(e) from e


@router.get("/roles/{code}/prompt")
async def get_admin_role_prompt(code: str, _: dict = Depends(get_current_admin)):
    try:
        return catalog_admin.get_role_prompt(code)
    except KeyError as e:
        raise _admin_catalog_error(e) from e


@router.put("/roles/{code}/prompt")
async def update_admin_role_prompt(
    code: str,
    request: RolePromptUpdateRequest,
    _: dict = Depends(get_current_admin),
):
    try:
        return catalog_admin.update_role_prompt(code, request.prompt_template, request.if_updated_at)
    except (KeyError, ValueError) as e:
        raise _admin_catalog_error(e) from e


@router.get("/roles/{code}/portraits")
async def get_admin_role_portraits(code: str, _: dict = Depends(get_current_admin)):
    try:
        return portrait_service.list_role_portraits(stats_manager.engine, code)
    except (KeyError, ValueError) as e:
        raise _admin_portrait_error(e) from e


@router.post("/roles/{code}/portraits/{portrait_id}/select")
async def select_admin_role_portrait(
    code: str,
    portrait_id: int,
    request: PortraitSelectRequest,
    _: dict = Depends(get_current_admin),
):
    try:
        return portrait_service.select_portrait(
            stats_manager.engine,
            role_code=code,
            portrait_id=portrait_id,
            use_tag=request.use_tag,
        )
    except (KeyError, ValueError, PermissionError) as e:
        raise _admin_portrait_error(e) from e


@router.delete("/roles/{code}/portraits/{portrait_id}")
async def delete_admin_role_portrait(
    code: str,
    portrait_id: int,
    request: PortraitDeleteRequest = Body(default_factory=PortraitDeleteRequest),
    _: dict = Depends(get_current_admin),
):
    try:
        return portrait_service.delete_portrait(
            stats_manager.engine,
            role_code=code,
            portrait_id=portrait_id,
            confirm_selected=request.confirm_selected,
        )
    except (KeyError, ValueError, PermissionError) as e:
        raise _admin_portrait_error(e) from e


@router.post("/roles/{code}/portraits/generate")
async def generate_admin_role_portrait(
    code: str,
    request: PortraitGenerateRequest,
    admin: dict = Depends(get_current_admin),
):
    try:
        return await portrait_service.submit_generation_job(
            stats_manager.engine,
            role_code=code,
            style_variant=request.style_variant,
            size=request.size,
            quality=request.quality,
            subject_override=request.subject_override,
            target_use_tag=request.target_use_tag,
            created_by=str(admin.get("sub") or "admin"),
        )
    except (KeyError, ValueError) as e:
        raise _admin_portrait_error(e) from e


@router.get("/portrait-jobs/{job_id}")
async def get_admin_portrait_job(job_id: str, _: dict = Depends(get_current_admin)):
    try:
        return portrait_service.get_job(stats_manager.engine, job_id)
    except (KeyError, ValueError) as e:
        raise _admin_portrait_error(e) from e


@router.get("/portrait-jobs")
async def list_admin_portrait_jobs(
    status: Optional[str] = Query(default=None),
    role_code: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _: dict = Depends(get_current_admin),
):
    try:
        return portrait_service.list_jobs(
            stats_manager.engine,
            status=status,
            role_code=role_code,
            limit=limit,
            offset=offset,
        )
    except (KeyError, ValueError) as e:
        raise _admin_portrait_error(e) from e


@router.post("/portrait-jobs/{job_id}/cancel")
async def cancel_admin_portrait_job(job_id: str, _: dict = Depends(get_current_admin)):
    try:
        return portrait_service.cancel_job(stats_manager.engine, job_id)
    except (KeyError, ValueError) as e:
        raise _admin_portrait_error(e) from e


@router.get("/tempers")
async def get_admin_tempers(_: dict = Depends(get_current_admin)):
    return catalog_admin.list_tempers()


@router.put("/tempers/{code}")
async def update_admin_temper(
    code: str,
    request: TemperUpdateRequest,
    _: dict = Depends(get_current_admin),
):
    try:
        return catalog_admin.update_temper(
            code,
            request.model_dump(exclude_none=True),
            request.if_updated_at,
        )
    except (KeyError, ValueError) as e:
        raise _admin_catalog_error(e) from e


@router.post("/tempers")
async def create_admin_temper(
    request: TemperCreateRequest,
    _: dict = Depends(get_current_admin),
):
    try:
        return catalog_admin.create_temper(request.model_dump(exclude_none=True))
    except ValueError as e:
        raise _admin_catalog_error(e) from e


@router.delete("/tempers/{code}")
async def delete_admin_temper(
    code: str,
    if_updated_at: str = Query(...),
    _: dict = Depends(get_current_admin),
):
    try:
        return catalog_admin.soft_delete_temper(code, if_updated_at)
    except (KeyError, ValueError) as e:
        raise _admin_catalog_error(e) from e


@router.post("/tempers/{code}/preview")
async def preview_admin_temper(
    code: str,
    request: TemperPreviewRequest,
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
):
    try:
        return await catalog_admin.preview_temper_with_role(
            game_manager.config,
            code,
            request.role_code,
            request.scene,
        )
    except KeyError as e:
        raise _admin_catalog_error(e) from e
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except LLMError as e:
        raise HTTPException(status_code=502, detail="预览模型请求失败，请检查主渠道与上游模型状态") from e


@router.get("/tactics")
async def get_admin_tactics(_: dict = Depends(get_current_admin)):
    return [prompt_repo.template_to_dict(template, detail=False) for template in prompt_repo.list_templates()]


@router.get("/tactics/matrix")
async def get_admin_tactics_matrix(_: dict = Depends(get_current_admin)):
    return prompt_repo.matrix_payload()


@router.get("/tactics/variables/{template_id}")
async def get_admin_tactic_variables(template_id: str, _: dict = Depends(get_current_admin)):
    try:
        return prompt_repo.variables_payload(template_id)
    except KeyError as e:
        raise _admin_tactic_error(e) from e


@router.post("/tactics")
async def create_admin_tactic(
    request: TacticCreateRequest,
    _: dict = Depends(get_current_admin),
):
    try:
        return prompt_repo.create_template(request.model_dump(exclude_none=True))
    except ValueError as e:
        raise _admin_tactic_error(e) from e


@router.get("/tactics/{template_id}")
async def get_admin_tactic(template_id: str, _: dict = Depends(get_current_admin)):
    try:
        return prompt_repo.template_to_dict(prompt_repo.get(template_id), detail=True)
    except KeyError as e:
        raise _admin_tactic_error(e) from e


@router.put("/tactics/{template_id}")
async def update_admin_tactic(
    template_id: str,
    request: TacticUpdateRequest,
    _: dict = Depends(get_current_admin),
):
    try:
        return prompt_repo.update_template(
            template_id,
            request.model_dump(exclude_none=True),
            request.if_updated_at,
        )
    except (KeyError, ValueError) as e:
        raise _admin_tactic_error(e) from e


@router.delete("/tactics/{template_id}")
async def delete_admin_tactic(
    template_id: str,
    if_updated_at: str = Query(...),
    _: dict = Depends(get_current_admin),
):
    try:
        return prompt_repo.soft_delete_template(template_id, if_updated_at)
    except (KeyError, ValueError) as e:
        raise _admin_tactic_error(e) from e


@router.post("/tactics/{template_id}/preview")
async def preview_admin_tactic(
    template_id: str,
    request: TacticPreviewRequest,
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
):
    try:
        return await prompt_repo.preview_template(
            game_config=game_manager.config,
            template_id=template_id,
            mock_context=request.mock_context,
            model=request.model,
        )
    except (KeyError, PromptRenderError, LLMError, ValueError) as e:
        raise _admin_tactic_error(e) from e


@router.get("/rules")
async def get_admin_rules(
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
):
    return ensure_rules_config(game_manager.config)


@router.put("/rules")
async def update_admin_rules(
    request: RulesUpdateRequest,
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
):
    _, config_path = get_gateway_paths()
    try:
        return update_rules_config(
            game_config=game_manager.config,
            config_path=config_path,
            patch=request.model_dump(exclude_none=True),
            if_updated_at=request.if_updated_at,
        )
    except ValueError as e:
        raise _admin_rules_error(e) from e


@router.get("/rules/presets")
async def get_admin_rule_presets(_: dict = Depends(get_current_admin)):
    return build_game_preset_catalog()


@router.post("/rules/presets")
async def create_admin_rule_preset(
    request: PresetCreateRequest,
    _: dict = Depends(get_current_admin),
):
    try:
        return create_game_preset(request.model_dump())
    except ValueError as e:
        raise _admin_rules_error(e) from e


@router.put("/rules/presets/{preset_id}")
async def update_admin_rule_preset(
    preset_id: str,
    request: PresetUpdateRequest,
    _: dict = Depends(get_current_admin),
):
    try:
        return update_game_preset(preset_id, request.model_dump(exclude_none=True))
    except (KeyError, ValueError) as e:
        raise _admin_rules_error(e) from e


@router.delete("/rules/presets/{preset_id}")
async def delete_admin_rule_preset(preset_id: str, _: dict = Depends(get_current_admin)):
    try:
        delete_game_preset(preset_id)
        return {"success": True}
    except (KeyError, PermissionError) as e:
        raise _admin_rules_error(e) from e


# ---------- 恢复管理 ----------


@router.get("/recovery")
async def get_admin_recovery_dashboard(
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
):
    return build_recovery_dashboard(game_manager, stats_manager.repo)


async def _apply_admin_recovery_action(
    *,
    game_id: str,
    action: str,
    request: RecoveryMutationRequest,
    admin: dict,
    game_manager: Any,
):
    try:
        return await apply_recovery_action(
            game_manager,
            stats_manager.repo,
            game_id=game_id,
            action=action,
            actor=str(admin.get("sub") or "admin"),
            reason=request.reason,
        )
    except (KeyError, ValueError) as error:
        raise _admin_recovery_error(error) from error


@router.post("/recovery/{game_id}/pause")
async def pause_admin_recovery(
    game_id: str,
    request: RecoveryMutationRequest = Body(default_factory=RecoveryMutationRequest),
    admin: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
):
    return await _apply_admin_recovery_action(
        game_id=game_id,
        action="pause",
        request=request,
        admin=admin,
        game_manager=game_manager,
    )


@router.post("/recovery/{game_id}/resume")
async def resume_admin_recovery(
    game_id: str,
    request: RecoveryMutationRequest = Body(default_factory=RecoveryMutationRequest),
    admin: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
):
    return await _apply_admin_recovery_action(
        game_id=game_id,
        action="resume",
        request=request,
        admin=admin,
        game_manager=game_manager,
    )


@router.post("/recovery/{game_id}/abandon")
async def abandon_admin_recovery(
    game_id: str,
    request: RecoveryMutationRequest,
    admin: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
):
    return await _apply_admin_recovery_action(
        game_id=game_id,
        action="abandon",
        request=request,
        admin=admin,
        game_manager=game_manager,
    )


@router.post("/recovery/batch")
async def batch_admin_recovery(
    request: RecoveryBatchRequest,
    admin: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
):
    try:
        return await manage_recovery_batch(
            game_manager,
            stats_manager.repo,
            game_ids=request.game_ids,
            action=request.action,
            actor=str(admin.get("sub") or "admin"),
            reason=request.reason,
            dry_run=request.dry_run,
            preview_token=request.preview_token,
        )
    except ValueError as error:
        raise _admin_recovery_error(error) from error


# ---------- 司七 · telemetry / admin stats ----------


@router.get("/stats/overview")
async def get_admin_stats_overview(
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
):
    return build_stats_overview_payload(stats_manager.get_overview(), game_manager.games.values())


@router.get("/stats/detailed")
async def get_admin_detailed_stats(_: dict = Depends(get_current_admin)):
    return stats_manager.get_detailed_stats()


@router.get("/stats/roles")
@router.get("/stats/role_stats")
async def get_admin_role_stats(_: dict = Depends(get_current_admin)):
    return stats_manager.get_role_stats()


@router.get("/stats/personalities")
@router.get("/stats/personality_stats")
async def get_admin_personality_stats(_: dict = Depends(get_current_admin)):
    return stats_manager.get_personality_stats()


@router.get("/stats/models")
@router.get("/stats/model_stats")
async def get_admin_model_stats(_: dict = Depends(get_current_admin)):
    return stats_manager.get_model_stats()


@router.get("/stats/timeline")
async def get_admin_timeline(
    _: dict = Depends(get_current_admin),
    granularity: str = Query("day", pattern="^(day|game)$", description="day=按 UTC 日期聚合；game=最近 N 局逐局"),
    limit: int = Query(60, ge=1, le=500, description="granularity=game 时返回的最近对局数量"),
):
    return stats_manager.get_timeline(granularity=granularity, limit=limit)


@router.get("/stats/distributions")
async def get_admin_distributions(_: dict = Depends(get_current_admin)):
    return stats_manager.get_distributions()


@router.get("/stats/llm")
@router.get("/stats/llm_stats")
async def get_admin_llm_stats(_: dict = Depends(get_current_admin)):
    return stats_manager.get_llm_stats()


@router.get("/stats/dashboard")
async def get_admin_stats_dashboard(
    _: dict = Depends(get_current_admin),
    game_manager = Depends(get_game_manager),
):
    return {
        "overview": build_stats_overview_payload(stats_manager.get_overview(), game_manager.games.values()),
        "roles": stats_manager.get_role_stats(),
        "personalities": stats_manager.get_personality_stats(),
        "models": stats_manager.get_model_stats(),
        "timeline_recent": stats_manager.get_timeline(granularity="game", limit=60),
        "distributions": stats_manager.get_distributions(),
    }


@router.get("/stats/history")
async def get_admin_history(
    _: dict = Depends(get_current_admin),
    page: int = 1,
    per_page: int = 20,
):
    return stats_manager.get_history(page, per_page)


@router.get("/stats/game/{game_id}")
async def get_admin_game_detail(game_id: str, _: dict = Depends(get_current_admin)):
    return get_stats_game_detail_or_404(stats_manager, game_id)


@router.get("/telemetry/health")
async def get_telemetry_health(_: dict = Depends(get_current_admin)):
    return build_health_payload(stats_manager)


@router.get("/telemetry/logs")
async def get_telemetry_logs(
    _: dict = Depends(get_current_admin),
    log_type: Optional[str] = None,
    seat: Optional[int] = None,
    game_id: Optional[str] = None,
    level: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = Query(200, ge=1, le=500),
):
    return tail_game_logs(
        stats_manager,
        log_type=log_type,
        seat=seat,
        game_id=game_id,
        level=level,
        search=search,
        limit=limit,
    )


@router.get("/telemetry/export")
async def export_telemetry_usage(
    _: dict = Depends(get_current_admin),
    from_: Optional[date] = Query(None, alias="from"),
    to: Optional[date] = None,
    format: str = Query("json", pattern="^(csv|json)$"),
):
    rows = build_usage_report(stats_manager, from_date=from_, to_date=to)
    if format == "csv":
        return Response(
            content=usage_report_csv(rows),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="werewolf-usage-report.csv"'},
        )
    return {"rows": rows, "total": len(rows)}


# ---------- 司六 · archives ----------


@router.get("/archives/dashboard")
async def get_archives_dashboard(_: dict = Depends(get_current_admin)):
    return get_archive_dashboard(stats_manager.repo)


@router.delete("/archives/{game_id}")
async def delete_archived_game(
    game_id: str,
    request: ArchiveDeleteRequest = Body(default_factory=ArchiveDeleteRequest),
    _: dict = Depends(get_current_admin),
):
    return delete_archive(stats_manager.repo, game_id, request.if_updated_at)


@router.post("/archives/{game_id}/tag")
async def tag_archived_game(
    game_id: str,
    request: ArchiveTagRequest,
    _: dict = Depends(get_current_admin),
):
    return tag_archive(stats_manager.repo, game_id, request.tags, request.if_updated_at)


@router.get("/archives/{game_id}/export")
async def export_archived_game(game_id: str, _: dict = Depends(get_current_admin)):
    return export_archive(stats_manager.repo, game_id)


@router.post("/archives/cleanup")
async def cleanup_archived_games(
    request: ArchiveCleanupRequest,
    _: dict = Depends(get_current_admin),
):
    return cleanup_archives(
        stats_manager.repo,
        older_than_days=request.older_than_days,
        keep_last_n=request.keep_last_n,
        dry_run=request.dry_run,
        if_updated_at=request.if_updated_at,
    )
