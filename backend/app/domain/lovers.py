"""情侣关系的规则读取、私密投影与投票限制。"""

from __future__ import annotations

from typing import Any, Dict, Mapping, Optional, Set

from app.services.rules import get_rule_from_config


def get_reciprocal_lover(player: Any, players: Mapping[int, Any]) -> Optional[Any]:
    """只承认双方互指的有效情侣关系。"""

    lover_seat = getattr(player, "lover", None)
    lover = players.get(lover_seat) if lover_seat else None
    if lover is None or getattr(lover, "lover", None) != getattr(player, "seat", None):
        return None
    return lover


def lovers_can_vote_each_other(config: Mapping[str, Any] | None) -> bool:
    return bool(get_rule_from_config(config or {}, "lovers.can_vote_each_other", True))


def lovers_know_each_other_seat(config: Mapping[str, Any] | None) -> bool:
    return bool(get_rule_from_config(config or {}, "lovers.know_each_other_seat", True))


def lovers_reveal_role_to_each_other(config: Mapping[str, Any] | None) -> bool:
    return bool(get_rule_from_config(config or {}, "lovers.reveal_role_to_each_other", False))


def build_lover_private_payload(
    player: Any,
    players: Mapping[int, Any],
    config: Mapping[str, Any] | None,
) -> Dict[str, Any]:
    """构建只发给情侣本人、且服从当前规则的关系字段。"""

    lover = get_reciprocal_lover(player, players)
    if lover is None:
        return {}
    if not lovers_know_each_other_seat(config):
        return {"lover_hidden": True}

    payload: Dict[str, Any] = {"lover": lover.seat}
    if lovers_reveal_role_to_each_other(config):
        payload["lover_role"] = lover.role.value
    return payload


def describe_lover_knowledge(
    player: Any,
    players: Mapping[int, Any],
    config: Mapping[str, Any] | None,
) -> Optional[str]:
    """生成可安全放进该玩家 AI prompt 的情侣私密知识。"""

    lover = get_reciprocal_lover(player, players)
    if lover is None:
        return None
    if not lovers_know_each_other_seat(config):
        return "你已成为情侣，但当前规则不会告诉你对方的座位或身份。"

    description = f"你的情侣是{lover.seat}号"
    if lovers_reveal_role_to_each_other(config):
        description += f"，对方真实身份是{lover.role.value}"
    else:
        description += "，但你不知道对方的真实身份"
    return description + "。"


def build_lover_link_content(
    first: Any,
    second: Any,
    config: Mapping[str, Any] | None,
) -> str:
    """构建不会绕过情侣知识规则的历史日志文案。"""

    if not lovers_know_each_other_seat(config):
        return "情侣关系已建立；双方知道自己已成为情侣，但不会获知对方座位或身份。"
    if lovers_reveal_role_to_each_other(config):
        return (
            f"情侣关系已建立：{first.seat}号（{first.role.value}）"
            f"与{second.seat}号（{second.role.value}）。"
        )
    return f"情侣关系已建立：{first.seat}号与{second.seat}号。"


def forbidden_lover_vote_targets(
    player: Any,
    players: Mapping[int, Any],
    config: Mapping[str, Any] | None,
) -> Set[int]:
    """返回不可投的情侣座位；隐藏伴侣身份时以不泄漏座位为最高优先级。"""

    if not lovers_know_each_other_seat(config) or lovers_can_vote_each_other(config):
        return set()
    lover = get_reciprocal_lover(player, players)
    return {lover.seat} if lover is not None else set()
