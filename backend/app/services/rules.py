"""
Rule configuration defaults, merge helpers, and dotted-path lookup.
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from typing import Any, Dict, Mapping

import yaml


DEFAULT_RULES: Dict[str, Any] = {
    "defaults": {
        "total_players": 12,
        "num_wolves": 3,
        "human_action_timeout": 120,
        "ai_action_timeout_upper": 90,
    },
    "first_night": {
        "protect_all": True,
        "angel_can_win": True,
    },
    "vote": {
        "tie_resolution": "scapegoat_or_skip",
        "allow_abstain": True,
        "revote_max_rounds": 2,
    },
    "lovers": {
        "can_vote_each_other": True,
        "know_each_other_seat": True,
        "reveal_role_to_each_other": False,
        "mixed_camp_becomes_third_party": True,
    },
    "wolf_team": {
        "decision_rule": "majority",
        "tie_breaker": "leader",
        "leader_policy": "lowest_seat",
        "human_final_confirm": True,
        "allow_skip": True,
        "random_fallback": False,
    },
    "beauty_chain_causes": ["vote", "hunter_shot", "wolf_king_shot"],
    "wolf_king_shoot_causes": ["vote", "wolf_kill", "hunter_shot", "wolf_king_shot", "white_wolf_explode"],
    "elder_powers_lost_causes": ["vote", "poison", "hunter_shot", "wolf_king_shot", "white_wolf_explode", "scapegoat", "super_saint"],
    "wolf_explode": True,
    "presets_editable": True,
}


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> Dict[str, Any]:
    result = copy.deepcopy(dict(base))
    for key, value in dict(override or {}).items():
        if isinstance(value, Mapping) and isinstance(result.get(key), Mapping):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def normalize_rules(raw: Any) -> Dict[str, Any]:
    source = raw if isinstance(raw, Mapping) else {}
    merged = deep_merge(DEFAULT_RULES, source)
    merged["updated_at"] = str(source.get("updated_at") or merged.get("updated_at") or utc_now_iso())
    return merged


def ensure_rules_config(config: Dict[str, Any]) -> Dict[str, Any]:
    rules = normalize_rules(config.get("rules"))
    config["rules"] = rules
    return rules


def get_rule_from_config(config: Mapping[str, Any], path: str, default: Any = None) -> Any:
    current: Any = config.get("rules") if isinstance(config, Mapping) else None
    if current is None:
        current = DEFAULT_RULES
    for part in path.split("."):
        if isinstance(current, Mapping) and part in current:
            current = current[part]
        else:
            return default
    return current


def get_rule(path: str, default: Any = None, config: Mapping[str, Any] | None = None) -> Any:
    return get_rule_from_config(config or {"rules": DEFAULT_RULES}, path, default)


def check_updated_at(rules: Mapping[str, Any], if_updated_at: str | None) -> None:
    if if_updated_at and if_updated_at != rules.get("updated_at"):
        raise ValueError("规则已被更新，请刷新后重试")


def write_rules_config(config_path: str, rules: Mapping[str, Any]) -> None:
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            yaml_config = yaml.safe_load(f) or {}
    except FileNotFoundError:
        yaml_config = {}
    yaml_config["rules"] = dict(rules)
    with open(config_path, "w", encoding="utf-8") as f:
        yaml.dump(yaml_config, f, allow_unicode=True, default_flow_style=False)


def update_rules_config(
    *,
    game_config: Dict[str, Any],
    config_path: str,
    patch: Mapping[str, Any],
    if_updated_at: str | None,
) -> Dict[str, Any]:
    current = ensure_rules_config(game_config)
    check_updated_at(current, if_updated_at)
    updated = deep_merge(current, {key: value for key, value in dict(patch or {}).items() if key != "if_updated_at"})
    updated["updated_at"] = utc_now_iso()
    game_config["rules"] = updated
    write_rules_config(config_path, updated)
    return updated
