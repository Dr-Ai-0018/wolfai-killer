"""
夜间 AI 决策辅助逻辑。
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional

from app.services.prompt_repo import render


def describe_personality(player: Any) -> str:
    """安全描述玩家人格；测试或缺失人格时退回中性描述。"""
    personality = getattr(player, "personality", None)
    if not personality:
        return "中性理性型 - 遵守阵营利益，按局面信息做最优决策。"
    return f"{personality.name} - {personality.description}"


def build_recent_public_night_context(
    prefix_lines: List[str],
    logs: Iterable[Dict[str, Any]],
    objective: str = "",
) -> str:
    """构建夜间决策时可见的最近公开上下文。"""
    context_lines = list(prefix_lines)
    if objective:
        context_lines.insert(1, f"你的当前有效胜利目标：{objective}")
    for log in list(logs)[-30:]:
        if log.get("is_public") and log.get("type") in ["speech", "vote", "eliminate"]:
            if log.get("type") == "speech":
                context_lines.append(f"{log['seat']}号发言：{log['content']}")
            else:
                context_lines.append(str(log["content"]))
    return "\n".join(context_lines)


def build_night_llm_messages(system_prompt: str, user_prompt: str, llm_params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """统一构建夜间 AI 调用消息。"""
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    if llm_params:
        messages.append({"role": "_meta", "llm_params": dict(llm_params)})
    return messages


def build_template_messages(template_id: str, variables: Dict[str, Any]) -> List[Dict[str, Any]]:
    system_prompt, user_prompt, llm_params = render(template_id, variables)
    return build_night_llm_messages(system_prompt, user_prompt, llm_params)


def parse_night_target_response(response: Optional[str], candidates: List[int]) -> Optional[int]:
    """从夜间模型回复中提取合法座位号。"""
    if not response:
        return None
    numbers = re.findall(r"\d+", response)
    for number in numbers:
        target = int(number)
        if target in candidates:
            return target
    return None


def should_use_heal_response(response: Optional[str]) -> bool:
    """解析女巫是否决定使用解药。"""
    if not response:
        return False
    return "是" in response or "救" in response or "yes" in response.lower()


def parse_witch_poison_response(response: Optional[str], candidates: List[int]) -> Optional[int]:
    """解析女巫是否决定用毒以及目标。"""
    if not response:
        return None
    lowered = response.lower()
    if "不" in response or "跳" in response or "no" in lowered:
        return None
    return parse_night_target_response(response, candidates)


def should_witch_heal_fallback(
    night_count: int,
    victim: int,
    witch_seat: int,
    sole_seer_claim: List[int],
    small_lobby_single_wolf: bool,
) -> bool:
    """在模型无回复时决定女巫是否默认使用解药。"""
    if small_lobby_single_wolf:
        if victim == witch_seat:
            return True
        if sole_seer_claim and victim in sole_seer_claim:
            return True
        return False
    return night_count == 1


def build_guard_messages(guard: Any, night_count: int, alive_seats: List[int], candidates: List[int], logs: Iterable[Dict[str, Any]], objective: str = "") -> List[Dict[str, Any]]:
    user_prompt = build_recent_public_night_context(
        [
            f"当前是第{night_count}夜",
            f"你是{guard.seat}号守卫",
            f"存活玩家：{', '.join(str(seat) for seat in sorted(alive_seats))}",
            f"可守护目标：{', '.join(str(candidate) for candidate in candidates)}",
            "",
            "昨天的发言和投票情况：",
        ],
        logs,
        objective,
    )
    return build_template_messages(
        "night.guard.protect",
        {
            "seat": guard.seat,
            "personality_name": guard.personality.name,
            "personality_description": guard.personality.description,
            "context": user_prompt,
        },
    )


def build_wolf_messages(leader: Any, wolves: List[Any], night_count: int, candidates: List[int], logs: Iterable[Dict[str, Any]], objective: str = "") -> List[Dict[str, Any]]:
    wolf_seats = [wolf.seat for wolf in wolves]
    user_prompt = build_recent_public_night_context(
        [
            f"当前是第{night_count}夜",
            f"你是{leader.seat}号狼人",
            f"你的狼队友：{', '.join(str(seat) for seat in wolf_seats if seat != leader.seat) or '无'}",
            f"存活的好人：{', '.join(str(candidate) for candidate in candidates)}",
            "",
            "昨天的发言和投票情况：",
        ],
        logs,
        objective,
    )
    return build_template_messages(
        "night.wolf.discuss",
        {
            "seat": leader.seat,
            "personality_name": leader.personality.name,
            "personality_description": leader.personality.description,
            "context": user_prompt,
        },
    )


def build_seer_messages(seer: Any, night_count: int, candidates: List[int], logs: Iterable[Dict[str, Any]], objective: str = "") -> List[Dict[str, Any]]:
    user_prompt = build_recent_public_night_context(
        [
            f"当前是第{night_count}夜",
            f"你是{seer.seat}号预言家",
            f"已查验结果：{seer.seer_results if seer.seer_results else '无'}",
            f"可查验目标：{', '.join(str(candidate) for candidate in candidates)}",
            "",
            "昨天的发言和投票情况：",
        ],
        logs,
        objective,
    )
    return build_template_messages(
        "night.seer.inspect",
        {
            "seat": seer.seat,
            "personality_name": seer.personality.name,
            "personality_description": seer.personality.description,
            "context": user_prompt,
        },
    )


def build_witch_heal_messages(witch: Any, night_count: int, victim: int, sole_seer_claim: List[int], logs: Iterable[Dict[str, Any]], objective: str = "") -> List[Dict[str, Any]]:
    user_prompt = build_recent_public_night_context(
        [
            f"当前是第{night_count}夜",
            f"你是{witch.seat}号女巫",
            f"今晚{victim}号被狼人袭击",
            f"你还有解药：{'是' if witch.has_heal else '否'}",
            f"你还有毒药：{'是' if witch.has_poison else '否'}",
            f"当前公开预言家声明：{sole_seer_claim if sole_seer_claim else '无'}",
            "",
            "昨天的发言和投票情况：",
        ],
        logs,
        objective,
    )
    return build_template_messages(
        "night.witch.heal",
        {
            "seat": witch.seat,
            "personality_name": witch.personality.name,
            "personality_description": witch.personality.description,
            "victim": victim,
            "context": user_prompt,
        },
    )


def build_beauty_messages(
    beauty: Any,
    night_count: int,
    alive_seats: List[int],
    candidates: List[int],
    last_charm: Optional[int],
    logs: Iterable[Dict[str, Any]],
    objective: str = "",
) -> List[Dict[str, Any]]:
    user_prompt = build_recent_public_night_context(
        [
            f"当前是第{night_count}夜",
            f"你是{beauty.seat}号狼美人（狼人阵营）",
            f"存活玩家：{', '.join(str(seat) for seat in sorted(alive_seats))}",
            f"上一夜魅惑的玩家：{last_charm if last_charm else '无'}（今晚不能再选）",
            f"今晚可魅惑的目标：{', '.join(str(c) for c in candidates)}",
            "",
            "最近公开发言/投票：",
        ],
        logs,
        objective,
    )
    return build_template_messages(
        "night.beauty.charm",
        {"seat": beauty.seat, "personality_description": describe_personality(beauty), "context": user_prompt},
    )


def build_wolf_king_shoot_messages(
    wolf_king: Any,
    candidates: List[int],
    trigger_cause: str,
    logs: Iterable[Dict[str, Any]],
    objective: str = "",
) -> List[Dict[str, Any]]:
    user_prompt = build_recent_public_night_context(
        [
            f"你是{wolf_king.seat}号狼王，刚刚因【{trigger_cause}】出局，需要选择开枪带走谁。",
            f"可带走的存活玩家：{', '.join(str(c) for c in candidates)}",
            "",
            "最近公开发言/投票：",
        ],
        logs,
        objective,
    )
    return build_template_messages(
        "night.wolf_king.shoot",
        {"seat": wolf_king.seat, "personality_description": describe_personality(wolf_king), "context": user_prompt},
    )


def build_hunter_shoot_messages(
    hunter: Any,
    candidates: List[int],
    logs: Iterable[Dict[str, Any]],
    objective: str = "",
) -> List[Dict[str, Any]]:
    user_prompt = build_recent_public_night_context(
        [
            f"你是{hunter.seat}号猎人，刚刚死亡，可以开枪带走一名玩家。",
            f"可带走的存活玩家：{', '.join(str(c) for c in candidates)}",
            "",
            "最近公开发言/投票：",
        ],
        logs,
        objective,
    )
    return build_template_messages(
        "night.hunter.shoot",
        {"seat": hunter.seat, "personality_description": describe_personality(hunter), "context": user_prompt},
    )


def build_fox_target_messages(
    fox: Any,
    night_count: int,
    candidates: List[int],
    known_results: Dict[int, str],
    logs: Iterable[Dict[str, Any]],
    objective: str = "",
) -> List[Dict[str, Any]]:
    user_prompt = build_recent_public_night_context(
        [
            f"当前是第{night_count}夜",
            f"你是{fox.seat}号狐狸",
            f"已嗅探结果：{known_results if known_results else '无'}",
            f"可嗅探目标：{', '.join(str(c) for c in candidates)}",
            "",
            "最近公开发言/投票：",
        ],
        logs,
        objective,
    )
    return build_template_messages(
        "night.fox.inspect",
        {"seat": fox.seat, "personality_description": describe_personality(fox), "context": user_prompt},
    )


def build_white_wolf_explode_messages(
    white_wolf: Any,
    candidates: List[int],
    wolves_alive: int,
    goods_alive: int,
    logs: Iterable[Dict[str, Any]],
    objective: str = "",
) -> List[Dict[str, Any]]:
    user_prompt = build_recent_public_night_context(
        [
            f"你是{white_wolf.seat}号白狼王（狼人阵营），现在是白天发言阶段。",
            f"狼队存活数：{wolves_alive}，好人存活数：{goods_alive}",
            f"可自爆带走的玩家：{', '.join(str(c) for c in candidates)}",
            "",
            "最近公开发言/投票：",
        ],
        logs,
        objective,
    )
    return build_template_messages(
        "night.white_wolf.explode",
        {"seat": white_wolf.seat, "personality_description": describe_personality(white_wolf), "context": user_prompt},
    )


def parse_white_wolf_explode_response(response: Optional[str], candidates: List[int]) -> Optional[int]:
    """解析白狼王是否自爆 + 目标。返回 None 表示不自爆。"""
    if not response:
        return None
    if "不自爆" in response or "不爆" in response or "保留" in response or "no" in response.lower():
        return None
    return parse_night_target_response(response, candidates)


def build_witch_poison_messages(witch: Any, night_count: int, candidates: List[int], logs: Iterable[Dict[str, Any]], objective: str = "") -> List[Dict[str, Any]]:
    user_prompt = build_recent_public_night_context(
        [
            f"当前是第{night_count}夜",
            f"你是{witch.seat}号女巫",
            f"可毒杀目标：{', '.join(str(candidate) for candidate in candidates)}",
            "",
            "昨天的发言和投票情况：",
        ],
        logs,
        objective,
    )
    return build_template_messages(
        "night.witch.poison",
        {
            "seat": witch.seat,
            "personality_name": witch.personality.name,
            "personality_description": witch.personality.description,
            "context": user_prompt,
        },
    )
