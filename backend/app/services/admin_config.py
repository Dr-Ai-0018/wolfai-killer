"""
管理员配置写盘与模型拉取辅助逻辑。
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

import httpx
import yaml

from app.services.llm_registry import build_model_catalog_payload, ensure_llm_registry


DEFAULT_PRIMARY_API_KEY_REF = "WEREWOLF_API_KEY"
DEFAULT_API_BASE_URL = "https://api.killerbest.com/v1"
DEFAULT_RETRY_POLICY = {
    "max_attempts_per_endpoint": 3,
    "realtime_max_attempts_per_endpoint": 3,
    "background_max_attempts_per_endpoint": 1,
    "backoff_seconds": [0.6, 1.8],
    "jitter_ratio": 0.2,
    "retryable_http": [408, 425, 429, 500, 502, 503, 504],
}
DEFAULT_MAX_CONCURRENT_REQUESTS = 4
DEFAULT_CIRCUIT_BREAKER = {
    "failure_threshold": 2,
    "cooldown_seconds": 30.0,
    "half_open_max_probes": 1,
    "endpoint_failure_model_threshold": 2,
    "endpoint_failure_window_seconds": 15.0,
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def normalize_openai_v1_base_url(api_url: str) -> str:
    """接受 root URL 或 /v1 URL，并统一成 /v1 base。"""
    normalized = (api_url or "").strip().rstrip("/")
    if not normalized:
        return normalized
    return normalized if normalized.endswith("/v1") else f"{normalized}/v1"


def mask_api_key(api_key: str) -> str:
    return "***" + api_key[-4:] if api_key else ""


def fallback_api_key_ref(fallback_id: str) -> str:
    key = re.sub(r"[^A-Za-z0-9]+", "_", fallback_id).strip("_").upper()
    return f"WEREWOLF_API_FALLBACK_{key or 'ENDPOINT'}_KEY"


def normalize_gateway_id(value: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9_-]+", "-", (value or "").strip().lower()).strip("-_")
    return normalized or "fallback"


def unique_gateway_id(raw_id: str, fallbacks: List[Dict[str, Any]]) -> str:
    base = normalize_gateway_id(raw_id)
    existing = {str(item.get("id", "")) for item in fallbacks}
    if base not in existing:
        return base
    index = 2
    while f"{base}-{index}" in existing:
        index += 1
    return f"{base}-{index}"


def normalize_retry_policy(raw: Any) -> Dict[str, Any]:
    source = raw if isinstance(raw, dict) else {}
    policy = dict(DEFAULT_RETRY_POLICY)

    try:
        policy["max_attempts_per_endpoint"] = max(1, int(source.get("max_attempts_per_endpoint", policy["max_attempts_per_endpoint"])))
    except (TypeError, ValueError):
        pass
    for key, fallback in (
        ("realtime_max_attempts_per_endpoint", policy["max_attempts_per_endpoint"]),
        ("background_max_attempts_per_endpoint", 1),
    ):
        try:
            policy[key] = max(1, int(source.get(key, fallback)))
        except (TypeError, ValueError):
            policy[key] = fallback

    try:
        policy["jitter_ratio"] = max(0.0, float(source.get("jitter_ratio", policy["jitter_ratio"])))
    except (TypeError, ValueError):
        pass

    raw_backoff = source.get("backoff_seconds", policy["backoff_seconds"])
    if isinstance(raw_backoff, (int, float)):
        policy["backoff_seconds"] = [float(raw_backoff)]
    elif isinstance(raw_backoff, list):
        values: List[float] = []
        for item in raw_backoff:
            try:
                values.append(float(item))
            except (TypeError, ValueError):
                continue
        policy["backoff_seconds"] = values or list(DEFAULT_RETRY_POLICY["backoff_seconds"])

    raw_statuses = source.get("retryable_http", policy["retryable_http"])
    if isinstance(raw_statuses, list):
        statuses: List[int] = []
        for item in raw_statuses:
            try:
                statuses.append(int(item))
            except (TypeError, ValueError):
                continue
        policy["retryable_http"] = statuses or list(DEFAULT_RETRY_POLICY["retryable_http"])

    return policy


def normalize_circuit_breaker(raw: Any) -> Dict[str, Any]:
    source = raw if isinstance(raw, dict) else {}
    policy = dict(DEFAULT_CIRCUIT_BREAKER)
    try:
        policy["failure_threshold"] = max(1, int(source.get("failure_threshold", policy["failure_threshold"])))
    except (TypeError, ValueError):
        pass
    try:
        policy["cooldown_seconds"] = max(0.0, float(source.get("cooldown_seconds", policy["cooldown_seconds"])))
    except (TypeError, ValueError):
        pass
    try:
        policy["half_open_max_probes"] = max(1, int(source.get("half_open_max_probes", policy["half_open_max_probes"])))
    except (TypeError, ValueError):
        pass
    try:
        policy["endpoint_failure_model_threshold"] = max(
            2,
            int(source.get("endpoint_failure_model_threshold", policy["endpoint_failure_model_threshold"])),
        )
    except (TypeError, ValueError):
        pass
    try:
        policy["endpoint_failure_window_seconds"] = max(
            1.0,
            float(source.get("endpoint_failure_window_seconds", policy["endpoint_failure_window_seconds"])),
        )
    except (TypeError, ValueError):
        pass
    return policy


def ensure_gateway_config(config: Dict[str, Any]) -> Dict[str, Any]:
    """Migrate old api config in memory and return the normalized api section."""
    api_config = config.setdefault("api", {})
    if not isinstance(api_config, dict):
        api_config = {}
        config["api"] = api_config

    old_base_url = api_config.get("base_url") or DEFAULT_API_BASE_URL
    primary = api_config.get("primary")
    if not isinstance(primary, dict):
        primary = {}
        api_config["primary"] = primary
    primary["base_url"] = normalize_openai_v1_base_url(primary.get("base_url") or old_base_url)
    primary["api_key_ref"] = primary.get("api_key_ref") or DEFAULT_PRIMARY_API_KEY_REF

    fallbacks = api_config.get("fallbacks")
    if not isinstance(fallbacks, list):
        fallbacks = []
    normalized_fallbacks: List[Dict[str, Any]] = []
    for item in fallbacks:
        if not isinstance(item, dict):
            continue
        fallback_id = normalize_gateway_id(str(item.get("id") or item.get("label") or f"fallback-{len(normalized_fallbacks) + 1}"))
        normalized = {
            "id": fallback_id,
            "label": str(item.get("label") or fallback_id),
            "base_url": normalize_openai_v1_base_url(str(item.get("base_url") or "")),
            "base_url_ref": str(item.get("base_url_ref") or ""),
            "api_key_ref": item.get("api_key_ref") or fallback_api_key_ref(fallback_id),
            "priority": int(item.get("priority", len(normalized_fallbacks) + 1) or 0),
            "active": bool(item.get("active", True)),
            "updated_at": item.get("updated_at") or api_config.get("updated_at") or utc_now_iso(),
        }
        if normalized["base_url"] or normalized["base_url_ref"]:
            normalized_fallbacks.append(normalized)
    api_config["fallbacks"] = normalized_fallbacks

    api_config["retry_policy"] = normalize_retry_policy(api_config.get("retry_policy"))
    try:
        api_config["max_concurrent_requests"] = max(
            1,
            int(api_config.get("max_concurrent_requests", DEFAULT_MAX_CONCURRENT_REQUESTS)),
        )
    except (TypeError, ValueError):
        api_config["max_concurrent_requests"] = DEFAULT_MAX_CONCURRENT_REQUESTS
    api_config["circuit_breaker"] = normalize_circuit_breaker(api_config.get("circuit_breaker"))
    api_config["updated_at"] = api_config.get("updated_at") or utc_now_iso()

    # Keep legacy fields populated for old call sites and tests.
    api_config["base_url"] = primary["base_url"]
    if "api_key" not in api_config:
        api_config["api_key"] = ""
    api_config.setdefault("default_timeout", 60)
    api_config.setdefault("model_timeout_map", {})
    return api_config


def resolve_api_key(api_config: Dict[str, Any], endpoint: Dict[str, Any]) -> str:
    ref = str(endpoint.get("api_key_ref") or "")
    if ref == DEFAULT_PRIMARY_API_KEY_REF and "api_key" in api_config:
        legacy_key = str(api_config.get("api_key") or "")
        if legacy_key:
            return legacy_key
    if ref:
        value = os.getenv(ref, "")
        if value:
            return value
    return str(endpoint.get("api_key") or "")


def resolve_endpoint_base_url(endpoint: Dict[str, Any]) -> str:
    ref = str(endpoint.get("base_url_ref") or "")
    if ref:
        value = os.getenv(ref, "").strip()
        if value:
            return normalize_openai_v1_base_url(value)
    return normalize_openai_v1_base_url(str(endpoint.get("base_url") or ""))


def gateway_endpoint_payload(api_config: Dict[str, Any], endpoint: Dict[str, Any]) -> Dict[str, Any]:
    api_key = resolve_api_key(api_config, endpoint)
    payload = {key: endpoint.get(key) for key in endpoint.keys() if key != "api_key"}
    resolved_base_url = resolve_endpoint_base_url(endpoint)
    if resolved_base_url:
        payload["base_url"] = resolved_base_url
    payload["base_url_configured"] = bool(resolved_base_url)
    payload["api_key_masked"] = mask_api_key(api_key)
    payload["api_key_configured"] = bool(api_key)
    return payload


def build_gateway_payload(game_config: Dict[str, Any], models: List[str]) -> Dict[str, Any]:
    api_config = ensure_gateway_config(game_config)
    registry = ensure_llm_registry(game_config)
    timeouts = {
        "default_timeout": api_config.get("default_timeout", 60),
        "model_timeout_map": api_config.get("model_timeout_map", {}),
    }
    primary_payload = gateway_endpoint_payload(api_config, api_config["primary"])
    primary_payload.update({
        "id": "primary",
        "kind": "primary",
        "label": str(api_config["primary"].get("label") or "主渠道"),
        "priority": int(api_config["primary"].get("priority", 0) or 0),
        "active": bool(api_config["primary"].get("active", True)),
    })
    fallback_payloads = []
    for item in api_config.get("fallbacks", []):
        payload = gateway_endpoint_payload(api_config, item)
        payload["kind"] = "fallback"
        payload["active"] = bool(item.get("active", True))
        payload["priority"] = int(item.get("priority", 0) or 0)
        fallback_payloads.append(payload)
    channels = sorted(
        [primary_payload, *fallback_payloads],
        key=lambda item: (int(item.get("priority", 0) or 0), str(item.get("id") or "")),
    )
    discoveries = registry.get("discoveries", {})
    for channel in channels:
        supported_ids = list(registry.get("endpoint_models", {}).get(channel["id"], []))
        snapshot = discoveries.get(channel["id"], {})
        channel["supported_model_ids"] = supported_ids
        channel["model_count"] = len(supported_ids)
        channel["last_catalog_sync_at"] = snapshot.get("fetched_at")
        channel["last_catalog_sync_status"] = (
            snapshot.get("category") if snapshot else None
        )
    model_catalog = build_model_catalog_payload(game_config, channels=channels)
    return {
        "primary": primary_payload,
        "fallbacks": fallback_payloads,
        "channels": channels,
        "endpoints": channels,
        "models": models,
        "model_catalog": model_catalog,
        "bindings": registry.get("endpoint_models", {}),
        "priority_overrides": registry.get("priority_overrides", {}),
        "discovery_snapshots": discoveries,
        "timeouts": timeouts,
        "retry_policy": api_config["retry_policy"],
        "max_concurrent_requests": api_config["max_concurrent_requests"],
        "circuit_breaker": api_config["circuit_breaker"],
        "updated_at": api_config["updated_at"],
        "registry_updated_at": registry.get("updated_at"),
    }


def write_gateway_config(config_path: str, api_config: Dict[str, Any], models: Optional[List[str]] = None) -> None:
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            yaml_config = yaml.safe_load(f) or {}
    except FileNotFoundError:
        yaml_config = {}

    yaml_api = dict(yaml_config.get("api") or {})
    for key in (
        "primary",
        "fallbacks",
        "retry_policy",
        "max_concurrent_requests",
        "circuit_breaker",
        "updated_at",
        "base_url",
        "default_timeout",
        "model_timeout_map",
    ):
        if key in api_config:
            yaml_api[key] = api_config[key]
    yaml_api["api_key"] = yaml_api.get("api_key", "")
    yaml_config["api"] = yaml_api
    if models is not None:
        yaml_config["models"] = models

    with open(config_path, "w", encoding="utf-8") as f:
        yaml.dump(yaml_config, f, allow_unicode=True, default_flow_style=False)


def check_gateway_version(api_config: Dict[str, Any], if_updated_at: Optional[str]) -> None:
    if if_updated_at and if_updated_at != api_config.get("updated_at"):
        raise ValueError("配置已被更新，请刷新后重试")


def update_primary_gateway(
    *,
    game_config: Dict[str, Any],
    env_path: str,
    config_path: str,
    base_url: Optional[str],
    api_key: Optional[str],
    if_updated_at: Optional[str],
    set_key_fn: Callable[[str, str, str], Any],
) -> Dict[str, Any]:
    api_config = ensure_gateway_config(game_config)
    check_gateway_version(api_config, if_updated_at)
    primary = api_config["primary"]
    if base_url is not None and base_url.strip():
        normalized_base_url = normalize_openai_v1_base_url(base_url)
        primary["base_url"] = normalized_base_url
        api_config["base_url"] = primary["base_url"]
        set_key_fn(env_path, "WEREWOLF_API_BASE_URL", normalized_base_url)
        os.environ["WEREWOLF_API_BASE_URL"] = normalized_base_url
    if api_key:
        ref = primary.get("api_key_ref") or DEFAULT_PRIMARY_API_KEY_REF
        primary["api_key_ref"] = ref
        set_key_fn(env_path, ref, api_key)
        os.environ[ref] = api_key
        if ref == DEFAULT_PRIMARY_API_KEY_REF:
            api_config["api_key"] = api_key
    api_config["updated_at"] = utc_now_iso()
    write_gateway_config(config_path, api_config, game_config.get("models"))
    return api_config


def upsert_fallback_gateway(
    *,
    game_config: Dict[str, Any],
    env_path: str,
    config_path: str,
    fallback_id: Optional[str],
    label: str,
    base_url: str,
    api_key: Optional[str],
    priority: int,
    active: bool,
    if_updated_at: Optional[str],
    set_key_fn: Callable[[str, str, str], Any],
) -> Dict[str, Any]:
    api_config = ensure_gateway_config(game_config)
    check_gateway_version(api_config, if_updated_at)
    fallbacks = api_config.setdefault("fallbacks", [])
    target: Optional[Dict[str, Any]] = None
    if fallback_id:
        normalized_id = normalize_gateway_id(fallback_id)
        target = next((item for item in fallbacks if item.get("id") == normalized_id), None)
    else:
        normalized_id = unique_gateway_id(label, fallbacks)

    if target is None:
        target = {"id": normalized_id, "api_key_ref": fallback_api_key_ref(normalized_id)}
        fallbacks.append(target)

    target.update(
        {
            "label": label,
            "base_url": normalize_openai_v1_base_url(base_url),
            "priority": int(priority),
            "active": bool(active),
            "updated_at": utc_now_iso(),
        }
    )
    target.pop("base_url_ref", None)
    target["api_key_ref"] = target.get("api_key_ref") or fallback_api_key_ref(str(target["id"]))
    if api_key:
        set_key_fn(env_path, target["api_key_ref"], api_key)
        os.environ[target["api_key_ref"]] = api_key

    api_config["fallbacks"] = sorted(fallbacks, key=lambda item: int(item.get("priority", 0) or 0))
    api_config["updated_at"] = utc_now_iso()
    write_gateway_config(config_path, api_config, game_config.get("models"))
    return target


def delete_fallback_gateway(*, game_config: Dict[str, Any], config_path: str, fallback_id: str) -> bool:
    api_config = ensure_gateway_config(game_config)
    before = len(api_config.get("fallbacks", []))
    api_config["fallbacks"] = [item for item in api_config.get("fallbacks", []) if item.get("id") != fallback_id]
    deleted = len(api_config["fallbacks"]) != before
    if deleted:
        api_config["updated_at"] = utc_now_iso()
        write_gateway_config(config_path, api_config, game_config.get("models"))
    return deleted


def update_admin_config_state(
    *,
    game_config: Dict[str, Any],
    env_path: str,
    config_path: str,
    api_url: Optional[str],
    api_key: Optional[str],
    requested_model_ids: Optional[List[str]],
    normalize_model_ids: Callable[[Any], List[str]],
    set_key_fn: Callable[[str, str, str], Any],
) -> None:
    """同步更新内存配置、.env 与 config.yaml。"""
    api_config = ensure_gateway_config(game_config)
    if api_url:
        update_primary_gateway(
            game_config=game_config,
            env_path=env_path,
            config_path=config_path,
            base_url=api_url,
            api_key=None,
            if_updated_at=None,
            set_key_fn=set_key_fn,
        )

    if api_key:
        update_primary_gateway(
            game_config=game_config,
            env_path=env_path,
            config_path=config_path,
            base_url=None,
            api_key=api_key,
            if_updated_at=None,
            set_key_fn=set_key_fn,
        )

    if requested_model_ids is not None:
        model_ids = normalize_model_ids(requested_model_ids)
        game_config["models"] = model_ids
        try:
            write_gateway_config(config_path, api_config, model_ids)
        except Exception as e:
            print(f"更新配置文件失败：{e}")


def extract_model_ids_from_payload(data: Any) -> List[str]:
    """从兼容 OpenAI 风格或自定义 payload 中提取模型 ID。"""
    models_array: List[Any] = []
    if isinstance(data, dict):
        if "data" in data:
            inner_data = data["data"]
            if isinstance(inner_data, dict) and "data" in inner_data and isinstance(inner_data["data"], list):
                models_array = inner_data["data"]
            elif isinstance(inner_data, list):
                models_array = inner_data
        elif isinstance(data.get("models"), list):
            models_array = data["models"]
    elif isinstance(data, list):
        models_array = data

    model_ids: List[str] = []
    for model in models_array:
        if isinstance(model, dict) and "id" in model:
            model_ids.append(model["id"])
        elif isinstance(model, str):
            model_ids.append(model)
    return model_ids


async def fetch_remote_model_ids(
    *,
    api_config: Dict[str, Any],
    api_url: str,
    api_key: str,
    async_client_cls: type[httpx.AsyncClient],
) -> List[str]:
    """从远程接口拉取并解析模型 ID。"""
    ensure_gateway_config({"api": api_config})
    primary = api_config.get("primary", {})
    resolved_api_url = api_url.strip() if api_url else primary.get("base_url") or api_config.get("base_url", "")
    resolved_api_key = api_key.strip() if api_key else ""
    if resolved_api_key == "use_existing":
        resolved_api_key = resolve_api_key(api_config, primary)

    if not resolved_api_url:
        raise ValueError("API 地址不能为空")
    if not resolved_api_key:
        raise ValueError("API Key 未配置")

    models_url = normalize_openai_v1_base_url(resolved_api_url) + "/models"
    async with async_client_cls(timeout=30) as client:
        resp = await client.get(
            models_url,
            headers={
                "Authorization": f"Bearer {resolved_api_key}",
                "Content-Type": "application/json",
            },
        )
        resp.raise_for_status()
        data = resp.json()

    return extract_model_ids_from_payload(data)
