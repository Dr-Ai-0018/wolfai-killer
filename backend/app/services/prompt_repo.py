"""
Prompt template loading and rendering.
"""

from __future__ import annotations

import json
import string
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Tuple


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


def _template_from_dict(item: Mapping[str, Any]) -> PromptTemplate:
    return PromptTemplate(
        id=str(item.get("id") or ""),
        phase=str(item.get("phase") or ""),
        role_code=str(item.get("role_code") or ""),
        active=bool(item.get("active", True)),
        updated_at=str(item.get("updated_at") or ""),
        system_template=str(item.get("system_template") or ""),
        user_template=str(item.get("user_template") or ""),
        llm_params=dict(item.get("llm_params") or {}),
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


def get(template_id: str) -> PromptTemplate:
    templates = load_all()
    if template_id not in templates:
        raise KeyError(f"prompt template not found: {template_id}")
    return templates[template_id]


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
