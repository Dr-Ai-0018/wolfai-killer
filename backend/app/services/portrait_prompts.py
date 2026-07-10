"""Role portrait style loading and prompt assembly."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.services import catalog_admin


DATA_DIR = Path(__file__).resolve().parents[2] / "data"
PORTRAIT_STYLES_PATH = DATA_DIR / "portrait-styles.json"


def load_portrait_styles(path: Path = PORTRAIT_STYLES_PATH) -> List[Dict[str, Any]]:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    styles = data.get("styles", []) if isinstance(data, dict) else data
    return [dict(style) for style in styles if isinstance(style, dict) and style.get("id")]


def get_portrait_style(style_id: str, path: Path = PORTRAIT_STYLES_PATH) -> Dict[str, Any]:
    for style in load_portrait_styles(path):
        if style.get("id") == style_id:
            return style
    raise KeyError(style_id)


def default_subject_for(role: Dict[str, Any]) -> str:
    abilities = role.get("abilities")
    first_ability = ""
    if isinstance(abilities, list) and abilities:
        first_ability = str(abilities[0])
    description = str(role.get("description") or "")[:120]
    ability_text = first_ability or "no special ability"
    return f"a {role.get('name', '')} figure, {description}, {ability_text}".strip()


def build_final_prompt(
    style: Dict[str, Any],
    role: Dict[str, Any],
    subject_override: Optional[str] = None,
    accent: Optional[str] = None,
) -> str:
    subject = (subject_override or "").strip()
    if style.get("id") == "custom":
        return subject

    accent_text = accent or (style.get("accent_by_camp") or {}).get(role.get("camp"), "")
    prompt_lock = str(style.get("prompt_lock") or "").replace("{{accent}}", accent_text)
    negative_lock = str(style.get("negative_lock") or "")
    subject = subject or default_subject_for(role)
    return "\n\n".join(part for part in [prompt_lock, negative_lock, f"SUBJECT: {subject}"] if part)


def build_role_prompt(
    role_code: str,
    style_variant: str,
    *,
    subject_override: Optional[str] = None,
    accent: Optional[str] = None,
    styles_path: Path = PORTRAIT_STYLES_PATH,
) -> str:
    role = catalog_admin.get_role(role_code)
    style = get_portrait_style(style_variant, styles_path)
    return build_final_prompt(style, role, subject_override=subject_override, accent=accent)
