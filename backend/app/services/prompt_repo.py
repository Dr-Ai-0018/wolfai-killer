"""
Prompt template loading and rendering.
"""

from __future__ import annotations

import json
import string
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from app.domain.catalog import DEFAULT_MODEL_POOL, normalize_model_ids
from app.services.admin_config import ensure_gateway_config, resolve_api_key
from app.services.llm_client import Endpoint, LLMClient


DATA_DIR = Path(__file__).resolve().parents[2] / "data"
PROMPT_TEMPLATES_PATH = DATA_DIR / "prompt_templates.json"


class PromptRenderError(ValueError):
    """Raised when a template cannot be rendered from the provided variables."""


@dataclass(frozen=True)
class PromptTemplate:
    id: str
    phase: str
    role_code: str = ""
    active: bool = True
    updated_at: str = ""
    system_template: str = ""
    user_template: str = ""
    llm_params: Dict[str, Any] = field(default_factory=dict)


_CACHE: Dict[str, PromptTemplate] | None = None
_ALLOWED_LLM_PARAMS = {"temperature", "max_output_tokens", "response_format", "json_schema_name"}


def _template_from_dict(item: Mapping[str, Any]) -> PromptTemplate:
    return PromptTemplate(
        id=str(item.get("id") or ""),
        phase=str(item.get("phase") or ""),
        role_code=str(item.get("role_code") or ""),
        active=bool(item.get("active", True)),
        updated_at=str(item.get("updated_at") or ""),
        system_template=str(item.get("system_template") or ""),
        user_template=str(item.get("user_template") or ""),
        llm_params=_normalize_llm_params(item.get("llm_params")),
    )


def load_all(*, refresh: bool = False) -> Dict[str, PromptTemplate]:
    global _CACHE
    if _CACHE is not None and not refresh:
        return _CACHE
    with PROMPT_TEMPLATES_PATH.open("r", encoding="utf-8") as f:
        data = json.load(f)
    items = data.get("templates", []) if isinstance(data, dict) else data
    templates = [_template_from_dict(item) for item in items if isinstance(item, dict)]
    _CACHE = {template.id: template for template in templates if template.id}
    return _CACHE


def list_templates(*, include_inactive: bool = True, refresh: bool = False) -> List[PromptTemplate]:
    templates = list(load_all(refresh=refresh).values())
    if include_inactive:
        return sorted(templates, key=lambda item: item.id)
    return sorted([template for template in templates if template.active], key=lambda item: item.id)


def get(template_id: str) -> PromptTemplate:
    templates = load_all()
    if template_id not in templates:
        raise KeyError(f"prompt template not found: {template_id}")
    return templates[template_id]


def template_to_dict(template: PromptTemplate, *, detail: bool = True) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "id": template.id,
        "phase": template.phase,
        "role_code": template.role_code,
        "active": template.active,
        "updated_at": template.updated_at,
    }
    if detail:
        payload.update(
            {
                "system_template": template.system_template,
                "user_template": template.user_template,
                "llm_params": dict(template.llm_params),
            }
        )
    return payload


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _read_template_items() -> List[Dict[str, Any]]:
    with PROMPT_TEMPLATES_PATH.open("r", encoding="utf-8") as f:
        data = json.load(f)
    items = data.get("templates", []) if isinstance(data, dict) else data
    return [dict(item) for item in items if isinstance(item, dict)]


def _write_template_items(items: List[Dict[str, Any]]) -> None:
    global _CACHE
    with PROMPT_TEMPLATES_PATH.open("w", encoding="utf-8", newline="\n") as f:
        json.dump({"templates": items}, f, ensure_ascii=False, indent=2)
        f.write("\n")
    _CACHE = None


def _normalize_llm_params(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    return {key: value for key, value in raw.items() if key in _ALLOWED_LLM_PARAMS and value is not None}


def _normalize_template_item(item: Mapping[str, Any]) -> Dict[str, Any]:
    normalized = dict(item)
    normalized["id"] = str(normalized.get("id") or "").strip()
    normalized["phase"] = str(normalized.get("phase") or "")
    normalized["role_code"] = str(normalized.get("role_code") or "")
    normalized["active"] = bool(normalized.get("active", True))
    normalized["updated_at"] = str(normalized.get("updated_at") or "")
    normalized["system_template"] = str(normalized.get("system_template") or "")
    normalized["user_template"] = str(normalized.get("user_template") or "")
    normalized["llm_params"] = _normalize_llm_params(normalized.get("llm_params"))
    return normalized


def _check_updated_at(item: Mapping[str, Any], if_updated_at: Optional[str]) -> None:
    if if_updated_at and if_updated_at != item.get("updated_at", ""):
        raise ValueError("模板已被更新，请刷新后重试")


def create_template(data: Mapping[str, Any]) -> Dict[str, Any]:
    items = [_normalize_template_item(item) for item in _read_template_items()]
    template_id = str(data.get("id") or "").strip()
    if not template_id:
        raise ValueError("模板 id 不能为空")
    if any(item.get("id") == template_id for item in items):
        raise ValueError("模板 id 已存在")
    item = _normalize_template_item({**dict(data), "id": template_id, "updated_at": _utc_now_iso()})
    items.append(item)
    _write_template_items(items)
    return item


def update_template(template_id: str, data: Mapping[str, Any], if_updated_at: Optional[str]) -> Dict[str, Any]:
    items = [_normalize_template_item(item) for item in _read_template_items()]
    for index, item in enumerate(items):
        if item.get("id") == template_id:
            _check_updated_at(item, if_updated_at)
            updates = {key: value for key, value in dict(data).items() if key not in {"id", "if_updated_at"} and value is not None}
            updated = _normalize_template_item({**item, **updates, "id": template_id, "updated_at": _utc_now_iso()})
            items[index] = updated
            _write_template_items(items)
            return updated
    raise KeyError(template_id)


def soft_delete_template(template_id: str) -> Dict[str, Any]:
    return update_template(template_id, {"active": False}, None)


def _render_text(template_id: str, template_text: str, variables: Mapping[str, Any]) -> str:
    try:
        return template_text.format_map(dict(variables))
    except KeyError as e:
        missing = str(e).strip("'")
        raise PromptRenderError(f"prompt template {template_id} 缺少变量: {missing}") from e


def render(template: PromptTemplate | str, variables: Mapping[str, Any]) -> Tuple[str, str, Dict[str, Any]]:
    prompt_template = get(template) if isinstance(template, str) else template
    system = _render_text(prompt_template.id, prompt_template.system_template, variables)
    user = _render_text(prompt_template.id, prompt_template.user_template, variables)
    return system, user, dict(prompt_template.llm_params)


def variables_for(template: PromptTemplate | str) -> List[str]:
    prompt_template = get(template) if isinstance(template, str) else template
    names = set()
    formatter = string.Formatter()
    for text in (prompt_template.system_template, prompt_template.user_template):
        for _, field_name, _, _ in formatter.parse(text):
            if field_name:
                names.add(field_name.split(".", 1)[0].split("[", 1)[0])
    return sorted(names)


def variables_payload(template_id: str) -> Dict[str, Any]:
    names = variables_for(template_id)
    return {
        "id": template_id,
        "variables": [
            {"name": name, "sample": sample_context().get(name, f"<{name}>")}
            for name in names
        ],
    }


def matrix_payload() -> Dict[str, Any]:
    rows: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    for template in list_templates(include_inactive=True):
        phase = template.phase or "unknown"
        role = template.role_code or "*"
        rows.setdefault(phase, {}).setdefault(role, []).append(template_to_dict(template, detail=False))
    return {"matrix": rows}


def sample_context() -> Dict[str, Any]:
    return {
        "seat": 3,
        "context": "当前存活玩家：1, 2, 3, 4。2号刚刚强势发言，4号被多人怀疑。",
        "extra_info": "你没有额外的隐藏信息。",
        "personality_name": "理性分析型",
        "personality_description": "理性分析型 - 条理清晰，偏好列举信息、分析票型和概率。",
        "victim": 2,
        "candidates": "1, 2, 4",
        "alive_count": 4,
        "day_count": 1,
        "night_count": 1,
    }


def _primary_preview_client(game_config: Dict[str, Any]) -> tuple[LLMClient, str]:
    api_config = ensure_gateway_config(game_config)
    primary = api_config.get("primary", {})
    endpoint = Endpoint(
        id="primary",
        label="Primary",
        base_url=str(primary.get("base_url") or api_config.get("base_url") or ""),
        api_key=resolve_api_key(api_config, primary),
        priority=0,
        active=True,
    )
    models = normalize_model_ids(game_config.get("models", []))
    model = models[0] if models else DEFAULT_MODEL_POOL[0]
    return LLMClient(endpoints=[endpoint], max_attempts_per_endpoint=1), model


async def preview_template(
    *,
    game_config: Dict[str, Any],
    template_id: str,
    mock_context: Mapping[str, Any],
    model: Optional[str] = None,
) -> Dict[str, Any]:
    template = get(template_id)
    variables = dict(mock_context or {})
    system, user, llm_params = render(template, variables)
    client, default_model = _primary_preview_client(game_config)
    selected_model = model or default_model
    start = time.perf_counter()
    result = await client.complete(
        model=selected_model,
        instructions=system,
        input_messages=[{"role": "user", "content": user}],
        prompt_cache_key=f"tactic-preview-{template_id}",
        **llm_params,
    )
    latency_ms = int((time.perf_counter() - start) * 1000)
    return {"system": system, "user": user, "response": result.text, "latency_ms": latency_ms}
