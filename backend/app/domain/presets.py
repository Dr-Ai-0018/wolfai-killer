"""
官方风格预设板子定义与解析。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


FALLBACK_GAME_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "standard_6p",
        "name": "标准六人局",
        "description": "2狼 + 预言家 + 女巫 + 守卫 + 村民，适合快速验证核心昼夜流程。",
        "total_players": 6,
        "num_wolves": 2,
        "role_config": {"WOLF": 2, "SEER": 1, "WITCH": 1, "GUARD": 1, "VILLAGER": 1},
        "builtin": True,
        "updated_at": "",
    },
    {
        "id": "lovers_7p",
        "name": "情侣七人局",
        "description": "在核心板子中加入丘比特，用于验证情侣链和第三方压力。",
        "total_players": 7,
        "num_wolves": 2,
        "role_config": {"WOLF": 2, "CUPID": 1, "SEER": 1, "WITCH": 1, "GUARD": 1, "VILLAGER": 1},
        "builtin": True,
        "updated_at": "",
    },
    {
        "id": "advanced_8p",
        "name": "进阶八人局",
        "description": "加入白痴、长老、替罪羊与狐狸中的低耦合扩展角色，用于评估信息与投票平衡。",
        "total_players": 8,
        "num_wolves": 2,
        "role_config": {"WOLF": 2, "SEER": 1, "WITCH": 1, "IDIOT": 1, "ELDER": 1, "FOX": 1, "VILLAGER": 1},
        "builtin": True,
        "updated_at": "",
    },
]
GAME_PRESETS = FALLBACK_GAME_PRESETS
PRESETS_PATH = Path(__file__).resolve().parents[2] / "data" / "presets.json"


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def normalize_preset(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(item.get("id") or "").strip(),
        "name": str(item.get("name") or ""),
        "description": str(item.get("description") or ""),
        "total_players": int(item.get("total_players") or 0),
        "num_wolves": int(item.get("num_wolves") or 0),
        "role_config": dict(item.get("role_config") or {}),
        "builtin": bool(item.get("builtin", False)),
        "updated_at": str(item.get("updated_at") or ""),
    }


def load_game_presets() -> List[Dict[str, Any]]:
    try:
        with PRESETS_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
        items = data.get("presets", []) if isinstance(data, dict) else data
        presets = [normalize_preset(item) for item in items if isinstance(item, dict)]
        return [preset for preset in presets if preset["id"]]
    except Exception:
        return [dict(preset) for preset in FALLBACK_GAME_PRESETS]


def write_game_presets(presets: List[Dict[str, Any]]) -> None:
    with PRESETS_PATH.open("w", encoding="utf-8", newline="\n") as f:
        json.dump({"presets": presets}, f, ensure_ascii=False, indent=2)
        f.write("\n")


def build_game_preset_catalog() -> List[Dict[str, Any]]:
    return [dict(preset) for preset in load_game_presets()]


def get_game_preset(preset_id: Optional[str]) -> Optional[Dict[str, Any]]:
    if not preset_id:
        return None
    for preset in load_game_presets():
        if preset["id"] == preset_id:
            return dict(preset)
    return None


def create_game_preset(data: Dict[str, Any]) -> Dict[str, Any]:
    presets = load_game_presets()
    preset_id = str(data.get("id") or "").strip()
    if not preset_id:
        raise ValueError("preset id 不能为空")
    if any(preset["id"] == preset_id for preset in presets):
        raise ValueError("preset id 已存在")
    preset = normalize_preset({**data, "id": preset_id, "builtin": bool(data.get("builtin", False)), "updated_at": utc_now_iso()})
    presets.append(preset)
    write_game_presets(presets)
    return preset


def update_game_preset(preset_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
    presets = load_game_presets()
    for index, preset in enumerate(presets):
        if preset["id"] == preset_id:
            updated = normalize_preset({**preset, **{k: v for k, v in data.items() if k != "id" and v is not None}, "id": preset_id, "updated_at": utc_now_iso()})
            presets[index] = updated
            write_game_presets(presets)
            return updated
    raise KeyError(preset_id)


def delete_game_preset(preset_id: str) -> None:
    presets = load_game_presets()
    for preset in presets:
        if preset["id"] == preset_id:
            if preset.get("builtin"):
                raise PermissionError("builtin=true 的预设不能删除")
            write_game_presets([item for item in presets if item["id"] != preset_id])
            return
    raise KeyError(preset_id)


def apply_game_preset_to_request(request: Any, preset: Optional[Dict[str, Any]]) -> Any:
    if not preset:
        return request

    request.total_players = int(preset["total_players"])
    request.num_wolves = int(preset["num_wolves"])
    request.role_config = dict(preset["role_config"])
    return request
