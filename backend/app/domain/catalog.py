"""
Catalog of roles, camps, personalities, and static game configuration helpers.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional


def normalize_model_ids(raw_models: Any) -> List[str]:
    """Normalize config models into a unique list of ids."""
    if not isinstance(raw_models, list):
        return []

    model_ids: List[str] = []
    for item in raw_models:
        model_id = ""
        if isinstance(item, str):
            model_id = item.strip()
        elif isinstance(item, dict):
            candidate = item.get("id") or item.get("name") or item.get("model") or item.get("value")
            if isinstance(candidate, str):
                model_id = candidate.strip()

        if model_id and model_id not in model_ids:
            model_ids.append(model_id)

    return model_ids


class Role(Enum):
    VILLAGER = "村民"
    WOLF = "狼人"
    SEER = "预言家"
    WITCH = "女巫"
    HUNTER = "猎人"
    GUARD = "守卫"
    FOX = "狐狸"
    ANGEL = "天使"
    SCAPEGOAT = "替罪羊"
    MASON = "共济会"
    SUPER_SAINT = "圣徒"
    CUPID = "丘比特"
    IDIOT = "白痴"
    ELDER = "长老"
    WILD_CHILD = "野孩子"
    CURSED = "被诅咒者"
    BLESSED = "受祝福者"
    WOLF_KING = "狼王"
    WHITE_WOLF = "白狼王"
    BEAUTY = "狼美人"


class Camp(Enum):
    GOOD = "好人阵营"
    WOLF = "狼人阵营"


@dataclass
class Personality:
    code: str
    name: str
    description: str
    traits: List[str] = field(default_factory=list)
    speech_style: str = ""
    active: bool = True
    weight: int = 100
    updated_at: str = ""


BACKEND_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BACKEND_DIR / "data"
ROLES_PATH = DATA_DIR / "roles.json"
PERSONALITIES_PATH = DATA_DIR / "personalities.json"


ROLE_NIGHT_ACTIONS = {
    "WOLF": "target_one",
    "WOLF_KING": "target_one",
    "WHITE_WOLF": "target_one",
    "BEAUTY": "mark",
    "SEER": "inspect",
    "WITCH": "target_two",
    "GUARD": "protect",
    "HUNTER": "shoot",
    "FOX": "inspect",
    "CUPID": "target_two",
    "WILD_CHILD": "mark",
}


def _load_json(path: Path, root_key: str) -> List[Dict[str, Any]]:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        items = data.get(root_key, [])
    else:
        items = data
    return [dict(item) for item in items if isinstance(item, dict)]


def normalize_role_item(item: Dict[str, Any]) -> Dict[str, Any]:
    normalized = dict(item)
    code = str(normalized.get("code") or "").strip()
    camp = str(normalized.get("camp") or "")
    normalized["code"] = code
    normalized["active"] = bool(normalized.get("active", True))
    normalized["show_on_home"] = bool(normalized.get("show_on_home", True))
    normalized["is_wolf_camp"] = bool(normalized.get("is_wolf_camp", camp == Camp.WOLF.value))
    normalized["night_action"] = str(normalized.get("night_action") or ROLE_NIGHT_ACTIONS.get(code, "none"))
    normalized["updated_at"] = str(normalized.get("updated_at") or "")
    normalized["prompt_template"] = str(normalized.get("prompt_template") or "")
    return normalized


def load_role_catalog(path: Path = ROLES_PATH) -> List[Dict[str, Any]]:
    return [normalize_role_item(item) for item in _load_json(path, "roles")]


def validate_role_catalog_covers_enum(roles: List[Dict[str, Any]]) -> None:
    role_codes = {str(item.get("code") or "") for item in roles}
    enum_codes = {role.name for role in Role}
    missing = sorted(enum_codes - role_codes)
    if missing:
        raise RuntimeError(f"roles.json 缺少 Role Enum 成员: {', '.join(missing)}")


def normalize_personality_item(item: Dict[str, Any]) -> Dict[str, Any]:
    normalized = dict(item)
    normalized["code"] = str(normalized.get("code") or "").strip()
    normalized["name"] = str(normalized.get("name") or "")
    normalized["description"] = str(normalized.get("description") or "")
    traits = normalized.get("traits")
    normalized["traits"] = [str(trait) for trait in traits] if isinstance(traits, list) else []
    normalized["speech_style"] = str(normalized.get("speech_style") or "")
    normalized["active"] = bool(normalized.get("active", True))
    try:
        normalized["weight"] = max(0, int(normalized.get("weight", 100)))
    except (TypeError, ValueError):
        normalized["weight"] = 100
    normalized["updated_at"] = str(normalized.get("updated_at") or "")
    return normalized


def load_personality_catalog(path: Path = PERSONALITIES_PATH) -> List[Dict[str, Any]]:
    return [normalize_personality_item(item) for item in _load_json(path, "personalities")]


def build_personalities_from_catalog(items: List[Dict[str, Any]]) -> List[Personality]:
    return [
        Personality(
            code=item["code"],
            name=item["name"],
            description=item["description"],
            traits=list(item.get("traits") or []),
            speech_style=str(item.get("speech_style") or ""),
            active=bool(item.get("active", True)),
            weight=int(item.get("weight", 100) or 0),
            updated_at=str(item.get("updated_at") or ""),
        )
        for item in items
        if item.get("code")
    ]


ROLE_CATALOG = load_role_catalog()
validate_role_catalog_covers_enum(ROLE_CATALOG)
PERSONALITY_CATALOG = load_personality_catalog()


PERSONALITIES = build_personalities_from_catalog(PERSONALITY_CATALOG)
PERSONALITY_MAP = {p.code: p for p in PERSONALITIES}
DEFAULT_MODEL_POOL = [
    "bl-DeepSeek-V3-250324",
    "bl-DeepSeek-V3.1-Terminus",
]
ROLE_CODE_MAP = {role.name: role for role in Role}
WOLF_ROLES = {
    ROLE_CODE_MAP[item["code"]]
    for item in ROLE_CATALOG
    if item.get("is_wolf_camp") and item.get("code") in ROLE_CODE_MAP
}


def refresh_catalogs() -> None:
    global ROLE_CATALOG, PERSONALITY_CATALOG, PERSONALITIES, PERSONALITY_MAP
    ROLE_CATALOG = load_role_catalog()
    validate_role_catalog_covers_enum(ROLE_CATALOG)
    PERSONALITY_CATALOG = load_personality_catalog()
    PERSONALITIES[:] = build_personalities_from_catalog(PERSONALITY_CATALOG)
    PERSONALITY_MAP.clear()
    PERSONALITY_MAP.update({p.code: p for p in PERSONALITIES})
    WOLF_ROLES.clear()
    WOLF_ROLES.update({
        ROLE_CODE_MAP[item["code"]]
        for item in ROLE_CATALOG
        if item.get("is_wolf_camp") and item.get("code") in ROLE_CODE_MAP
    })


def get_role_camp(role: Role) -> Camp:
    return Camp.WOLF if role in WOLF_ROLES else Camp.GOOD


def build_roles_from_config(
    total_players: int,
    num_wolves: int,
    role_config: Optional[Dict[str, int]] = None,
) -> List[Role]:
    if role_config:
        roles: List[Role] = []
        for role_code, count in role_config.items():
            if role_code in ROLE_CODE_MAP and count > 0:
                roles.extend([ROLE_CODE_MAP[role_code]] * count)
        while len(roles) < total_players:
            roles.append(Role.VILLAGER)
        return roles[:total_players]

    roles = [Role.WOLF] * num_wolves + [Role.SEER, Role.WITCH, Role.GUARD, Role.HUNTER, Role.FOX]
    while len(roles) < total_players:
        roles.append(Role.VILLAGER)
    return roles
