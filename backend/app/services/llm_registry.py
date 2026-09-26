"""LLM 模型目录、渠道绑定与发现快照。

注册表暂存于 config.yaml 的 ``llm_registry`` 节点；旧 ``models`` 与
``api.primary/fallbacks`` 仍作为兼容入口。只读规范化不会写文件，
只有管理员明确保存时才持久化。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Dict, Iterable, List, Mapping, Optional

import yaml


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def normalize_model_ids(values: Any) -> List[str]:
    if not isinstance(values, list):
        return []
    result: List[str] = []
    for value in values:
        if isinstance(value, str):
            model_id = value.strip()
        elif isinstance(value, Mapping):
            model_id = str(value.get("id") or value.get("model") or value.get("name") or "").strip()
        else:
            model_id = ""
        if model_id and model_id not in result:
            result.append(model_id)
    return result


def infer_model_group(model_id: str) -> str:
    lowered = model_id.lower()
    if lowered.startswith(("gpt-", "o1", "o3", "o4", "codex")):
        return "OpenAI"
    if lowered.startswith("claude"):
        return "Anthropic"
    if lowered.startswith("gemini"):
        return "Google"
    if lowered.startswith("grok"):
        return "xAI"
    if lowered.startswith(("deepseek", "deep-seek")):
        return "DeepSeek"
    return "Other"


def channel_ids_from_api(api_config: Mapping[str, Any]) -> List[str]:
    channel_ids = ["primary"]
    fallbacks = api_config.get("fallbacks")
    if isinstance(fallbacks, list):
        for item in fallbacks:
            if not isinstance(item, Mapping):
                continue
            channel_id = str(item.get("id") or "").strip()
            if channel_id and channel_id not in channel_ids:
                channel_ids.append(channel_id)
    return channel_ids


def _normalize_model_entry(raw: Mapping[str, Any], now: str) -> Optional[Dict[str, Any]]:
    model_id = str(raw.get("id") or raw.get("model") or raw.get("name") or "").strip()
    if not model_id:
        return None
    return {
        "id": model_id,
        "label": str(raw.get("label") or model_id),
        "group": str(raw.get("group") or raw.get("provider") or infer_model_group(model_id)),
        "enabled": bool(raw.get("enabled", raw.get("published", True))),
        "deleted": bool(raw.get("deleted", False)),
        "source": str(raw.get("source") or "legacy"),
        "created_at": str(raw.get("created_at") or now),
        "updated_at": str(raw.get("updated_at") or now),
    }


def ensure_llm_registry(game_config: Dict[str, Any]) -> Dict[str, Any]:
    """返回规范化注册表；首次从旧配置迁移仅发生在内存中。"""

    now = utc_now_iso()
    existing = game_config.get("llm_registry")
    registry_was_missing = not isinstance(existing, dict)
    registry = existing if isinstance(existing, dict) else {}

    raw_models = registry.get("models")
    entries: List[Dict[str, Any]] = []
    seen = set()
    if isinstance(raw_models, list):
        for raw in raw_models:
            if not isinstance(raw, Mapping):
                continue
            entry = _normalize_model_entry(raw, now)
            if entry is None or entry["id"] in seen:
                continue
            entries.append(entry)
            seen.add(entry["id"])

    for model_id in normalize_model_ids(game_config.get("models", [])):
        if model_id in seen:
            continue
        entries.append(
            {
                "id": model_id,
                "label": model_id,
                "group": infer_model_group(model_id),
                "enabled": True,
                "deleted": False,
                "source": "legacy",
                "created_at": now,
                "updated_at": now,
            }
        )
        seen.add(model_id)

    api_config = game_config.get("api") if isinstance(game_config.get("api"), dict) else {}
    channel_ids = channel_ids_from_api(api_config)
    raw_bindings = registry.get("endpoint_models")
    endpoint_models: Dict[str, List[str]] = {}
    if isinstance(raw_bindings, Mapping):
        for channel_id, model_ids in raw_bindings.items():
            normalized_channel_id = str(channel_id).strip()
            if normalized_channel_id:
                endpoint_models[normalized_channel_id] = normalize_model_ids(model_ids)

    # 旧配置原本会让所有配置完整的渠道尝试全部模型；首次迁移保持该行为。
    if registry_was_missing:
        legacy_model_ids = [item["id"] for item in entries if not item["deleted"]]
        endpoint_models = {channel_id: list(legacy_model_ids) for channel_id in channel_ids}
    else:
        for channel_id in channel_ids:
            endpoint_models.setdefault(channel_id, [])

    discoveries = registry.get("discoveries")
    if not isinstance(discoveries, dict):
        discoveries = {}

    priority_overrides = registry.get("priority_overrides")
    if not isinstance(priority_overrides, dict):
        priority_overrides = {}

    normalized = {
        "models": entries,
        "endpoint_models": endpoint_models,
        "priority_overrides": priority_overrides,
        "discoveries": discoveries,
        "updated_at": str(registry.get("updated_at") or now),
    }
    game_config["llm_registry"] = normalized
    _sync_legacy_models(game_config, normalized)
    return normalized


def _sync_legacy_models(game_config: Dict[str, Any], registry: Mapping[str, Any]) -> None:
    game_config["models"] = [
        item["id"]
        for item in registry.get("models", [])
        if isinstance(item, Mapping) and item.get("enabled") and not item.get("deleted")
    ]


def check_registry_version(registry: Mapping[str, Any], if_updated_at: Optional[str]) -> None:
    if if_updated_at and if_updated_at != registry.get("updated_at"):
        raise ValueError("配置已被其他会话更新，请刷新后重试")


def build_model_catalog_payload(
    game_config: Dict[str, Any],
    *,
    channels: Iterable[Mapping[str, Any]],
) -> Dict[str, Any]:
    registry = ensure_llm_registry(game_config)
    channel_rows = list(channels)
    active_channel_ids = {
        str(item.get("id"))
        for item in channel_rows
        if item.get("active")
        and item.get("base_url_configured", bool(item.get("base_url")))
        and item.get("api_key_configured", True)
    }
    endpoint_models = registry["endpoint_models"]
    entries = []
    for item in registry["models"]:
        model_id = item["id"]
        endpoint_ids = [
            channel_id
            for channel_id, model_ids in endpoint_models.items()
            if model_id in model_ids
        ]
        active_endpoint_ids = [
            channel_id for channel_id in endpoint_ids if channel_id in active_channel_ids
        ]
        entries.append(
            {
                **item,
                "published": bool(item["enabled"] and not item["deleted"]),
                "endpoint_ids": endpoint_ids,
                "active_endpoint_ids": active_endpoint_ids,
                "routable": bool(item["enabled"] and not item["deleted"] and active_endpoint_ids),
            }
        )
    return {
        "published_model_ids": [
            item["id"] for item in entries if item["published"]
        ],
        "entries": entries,
        "updated_at": registry["updated_at"],
    }


def set_endpoint_models(
    game_config: Dict[str, Any],
    *,
    endpoint_id: str,
    model_ids: List[str],
    if_updated_at: Optional[str],
    publish_new: bool = True,
) -> Dict[str, Any]:
    registry = ensure_llm_registry(game_config)
    check_registry_version(registry, if_updated_at)
    normalized_ids = normalize_model_ids(model_ids)
    now = utc_now_iso()
    by_id = {item["id"]: item for item in registry["models"]}
    for model_id in normalized_ids:
        if model_id in by_id:
            if by_id[model_id]["deleted"]:
                by_id[model_id]["deleted"] = False
                by_id[model_id]["enabled"] = False
                by_id[model_id]["updated_at"] = now
            continue
        entry = {
            "id": model_id,
            "label": model_id,
            "group": infer_model_group(model_id),
            "enabled": bool(publish_new),
            "deleted": False,
            "source": f"discovered:{endpoint_id}",
            "created_at": now,
            "updated_at": now,
        }
        registry["models"].append(entry)
        by_id[model_id] = entry
    registry["endpoint_models"][endpoint_id] = normalized_ids
    registry["updated_at"] = now
    _sync_legacy_models(game_config, registry)
    return registry


def upsert_models(
    game_config: Dict[str, Any],
    *,
    models: List[Mapping[str, Any]],
    if_updated_at: Optional[str],
) -> Dict[str, Any]:
    registry = ensure_llm_registry(game_config)
    check_registry_version(registry, if_updated_at)
    now = utc_now_iso()
    by_id = {item["id"]: item for item in registry["models"]}
    for patch in models:
        model_id = str(patch.get("id") or "").strip()
        if not model_id:
            continue
        current = by_id.get(model_id)
        if current is None:
            current = {
                "id": model_id,
                "label": model_id,
                "group": infer_model_group(model_id),
                "enabled": True,
                "deleted": False,
                "source": str(patch.get("source") or "manual"),
                "created_at": now,
                "updated_at": now,
            }
            registry["models"].append(current)
            by_id[model_id] = current
        for key in ("label", "group", "enabled"):
            if key in patch and patch[key] is not None:
                current[key] = patch[key]
        if patch.get("deleted") is False:
            current["deleted"] = False
        current["updated_at"] = now
    registry["updated_at"] = now
    _sync_legacy_models(game_config, registry)
    return registry


def soft_delete_model(
    game_config: Dict[str, Any],
    *,
    model_id: str,
    if_updated_at: Optional[str],
) -> Dict[str, Any]:
    registry = ensure_llm_registry(game_config)
    check_registry_version(registry, if_updated_at)
    target = next((item for item in registry["models"] if item["id"] == model_id), None)
    if target is None:
        raise KeyError(model_id)
    now = utc_now_iso()
    target["enabled"] = False
    target["deleted"] = True
    target["updated_at"] = now
    for endpoint_id, model_ids in registry["endpoint_models"].items():
        registry["endpoint_models"][endpoint_id] = [
            item for item in model_ids if item != model_id
        ]
    registry["priority_overrides"].pop(model_id, None)
    registry["updated_at"] = now
    _sync_legacy_models(game_config, registry)
    return registry


def set_model_channels(
    game_config: Dict[str, Any],
    *,
    model_id: str,
    channels: List[Mapping[str, Any]],
    if_updated_at: Optional[str],
) -> Dict[str, Any]:
    registry = ensure_llm_registry(game_config)
    check_registry_version(registry, if_updated_at)
    if not any(item["id"] == model_id and not item["deleted"] for item in registry["models"]):
        raise KeyError(model_id)

    overrides: Dict[str, int] = {}
    enabled_channel_ids = set()
    for item in channels:
        channel_id = str(item.get("channel_id") or "").strip()
        if not channel_id or not item.get("enabled", True):
            continue
        enabled_channel_ids.add(channel_id)
        override = item.get("priority_override")
        if override is not None:
            overrides[channel_id] = int(override)

    for channel_id, model_ids in registry["endpoint_models"].items():
        if channel_id in enabled_channel_ids:
            next_ids = model_ids if model_id in model_ids else [*model_ids, model_id]
        else:
            next_ids = [item for item in model_ids if item != model_id]
        registry["endpoint_models"][channel_id] = normalize_model_ids(next_ids)

    if overrides:
        registry["priority_overrides"][model_id] = overrides
    else:
        registry["priority_overrides"].pop(model_id, None)
    registry["updated_at"] = utc_now_iso()
    _sync_legacy_models(game_config, registry)
    return registry


def record_discovery(
    game_config: Dict[str, Any],
    *,
    endpoint_id: str,
    success: bool,
    model_ids: List[str],
    duration_ms: float,
    category: str,
    if_updated_at: Optional[str],
) -> Dict[str, Any]:
    registry = ensure_llm_registry(game_config)
    check_registry_version(registry, if_updated_at)
    normalized_ids = normalize_model_ids(model_ids)
    previous = registry["discoveries"].get(endpoint_id)
    previous_ids = set(
        normalize_model_ids(previous.get("model_ids", []))
        if isinstance(previous, Mapping)
        else []
    )
    current_ids = set(normalized_ids)
    configured_ids = set(registry["endpoint_models"].get(endpoint_id, []))
    if success:
        new_since_previous = sorted(current_ids - previous_ids)
        missing_since_previous = sorted(previous_ids - current_ids)
        new_model_ids = sorted(current_ids - configured_ids)
        existing_model_ids = sorted(current_ids & configured_ids)
        missing_upstream_model_ids = sorted(configured_ids - current_ids)
    else:
        new_since_previous = []
        missing_since_previous = []
        new_model_ids = []
        existing_model_ids = []
        missing_upstream_model_ids = []
    snapshot = {
        "endpoint_id": endpoint_id,
        "fetched_at": utc_now_iso(),
        "success": bool(success),
        "category": str(category),
        "model_ids": normalized_ids,
        "total": len(normalized_ids),
        "duration_ms": round(max(0.0, float(duration_ms)), 1),
        "new_since_previous_model_ids": new_since_previous,
        "missing_since_previous_model_ids": missing_since_previous,
        "new_model_ids": new_model_ids,
        "existing_model_ids": existing_model_ids,
        "missing_upstream_model_ids": missing_upstream_model_ids,
    }
    registry["discoveries"][endpoint_id] = snapshot
    registry["updated_at"] = snapshot["fetched_at"]
    _sync_legacy_models(game_config, registry)
    return snapshot


def route_config_for_model(
    game_config: Dict[str, Any],
    model_id: str,
) -> tuple[set[str], Dict[str, int]]:
    registry = ensure_llm_registry(game_config)
    endpoint_ids = {
        endpoint_id
        for endpoint_id, model_ids in registry["endpoint_models"].items()
        if model_id in model_ids
    }
    raw_overrides = registry["priority_overrides"].get(model_id)
    overrides = {
        str(endpoint_id): int(priority)
        for endpoint_id, priority in raw_overrides.items()
    } if isinstance(raw_overrides, Mapping) else {}
    return endpoint_ids, overrides


def write_llm_registry_config(config_path: str, game_config: Dict[str, Any]) -> None:
    registry = ensure_llm_registry(game_config)
    try:
        with open(config_path, "r", encoding="utf-8") as handle:
            yaml_config = yaml.safe_load(handle) or {}
    except FileNotFoundError:
        yaml_config = {}
    yaml_config["llm_registry"] = registry
    yaml_config["models"] = list(game_config.get("models", []))
    with open(config_path, "w", encoding="utf-8") as handle:
        yaml.dump(yaml_config, handle, allow_unicode=True, default_flow_style=False, sort_keys=False)
