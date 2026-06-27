"""
夜间 AI 决策辅助逻辑。
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional


def describe_personality(player: Any) -> str:
    """安全描述玩家人格；测试或缺失人格时退回中性描述。"""
    personality = getattr(player, "personality", None)
    if not personality:
        return "中性理性型 - 遵守阵营利益，按局面信息做最优决策。"
    return f"{personality.name} - {personality.description}"


def build_recent_public_night_context(prefix_lines: List[str], logs: Iterable[Dict[str, Any]]) -> str:
    """构建夜间决策时可见的最近公开上下文。"""
    context_lines = list(prefix_lines)
    for log in list(logs)[-30:]:
        if log.get("is_public") and log.get("type") in ["speech", "vote", "eliminate"]:
            if log.get("type") == "speech":
                context_lines.append(f"{log['seat']}号发言：{log['content']}")
            else:
                context_lines.append(str(log["content"]))
    return "\n".join(context_lines)


def build_night_llm_messages(system_prompt: str, user_prompt: str) -> List[Dict[str, Any]]:
    """统一构建夜间 AI 调用消息。"""
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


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


def build_guard_messages(guard: Any, night_count: int, alive_seats: List[int], candidates: List[int], logs: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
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
    )
    system_prompt = f"""你是狼人杀游戏中的守卫，座位号{guard.seat}。
你的性格是：{guard.personality.name} - {guard.personality.description}

现在是夜晚，你需要选择一个玩家守护。被守护的玩家今晚不会被狼人杀死。
分析场上局势，选择你认为最可能被狼人袭击的重要玩家守护。

请直接回复一个数字，表示你要守护的座位号。只回复数字。"""
    return build_night_llm_messages(system_prompt, user_prompt)


def build_wolf_messages(leader: Any, wolves: List[Any], night_count: int, candidates: List[int], logs: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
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
    )
    system_prompt = f"""你是狼人杀游戏中的狼人，座位号{leader.seat}。
你的性格是：{leader.personality.name} - {leader.personality.description}

现在是夜晚，狼人需要选择一个好人击杀。
分析场上局势，优先击杀对狼人威胁最大的玩家（如预言家、女巫等神职）。

请直接回复一个数字，表示你们要击杀的座位号。只回复数字。"""
    return build_night_llm_messages(system_prompt, user_prompt)


def build_seer_messages(seer: Any, night_count: int, candidates: List[int], logs: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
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
    )
    system_prompt = f"""你是狼人杀游戏中的预言家，座位号{seer.seat}。
你的性格是：{seer.personality.name} - {seer.personality.description}

现在是夜晚，你需要选择一个玩家查验其身份（狼人或好人）。
分析场上局势，选择你最怀疑或最需要确认身份的玩家。

请直接回复一个数字，表示你要查验的座位号。只回复数字。"""
    return build_night_llm_messages(system_prompt, user_prompt)


def build_witch_heal_messages(witch: Any, night_count: int, victim: int, sole_seer_claim: List[int], logs: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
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
    )
    system_prompt = f"""你是狼人杀游戏中的女巫，座位号{witch.seat}。
你的性格是：{witch.personality.name} - {witch.personality.description}

今晚{victim}号被狼人袭击。你需要决定是否使用解药救人。
解药只有一瓶，用完就没有了。

考虑因素：
- 被刀的人是否是重要角色（如预言家）
- 是否是第一晚
- 场上局势如何
- 如果是5人单狼小局，不要机械地“第一晚必救”。
- 在5人单狼小局里，更适合救的情况是：
  1. 刀口落在你自己
  2. 刀口落在场上唯一可信的预言家
  3. 刀口落在你强认的关键好人，且不救会让狼直接滚起节奏
- 如果只是普通民牌且信息还没明朗，保留解药往往比首夜直接交掉更稳。

请回复"是"或"否"，表示是否使用解药。只回复一个字。"""
    return build_night_llm_messages(system_prompt, user_prompt)


def build_beauty_messages(
    beauty: Any,
    night_count: int,
    alive_seats: List[int],
    candidates: List[int],
    last_charm: Optional[int],
    logs: Iterable[Dict[str, Any]],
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
    )
    system_prompt = f"""你是狼人杀里的狼美人，座位号{beauty.seat}。
你的性格：{describe_personality(beauty)}

机制：
- 每晚可魅惑一名玩家（不能与上一夜相同）。
- 若你白天被【投票出局】或【被猎人开枪带走】，被魅惑的玩家会随你陪葬，且对方无技能、无遗言。
- 被毒/被殉情链/作为最后一只狼出局时不触发陪葬。

策略：
- 优先魅惑威胁最大的好人神职（明牌或自跳的预言家/女巫/守卫/猎人），陪葬价值最高。
- 在小局/狼队劣势时倾向魅惑被怀疑的好人神职。
- 避免魅惑队友（你能识别狼队），队友被你陪葬属于自损。

请直接回复一个整数，表示你今晚要魅惑的座位号。只回复数字。"""
    return build_night_llm_messages(system_prompt, user_prompt)


def build_wolf_king_shoot_messages(
    wolf_king: Any,
    candidates: List[int],
    trigger_cause: str,
    logs: Iterable[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    user_prompt = build_recent_public_night_context(
        [
            f"你是{wolf_king.seat}号狼王，刚刚因【{trigger_cause}】出局，需要选择开枪带走谁。",
            f"可带走的存活玩家：{', '.join(str(c) for c in candidates)}",
            "",
            "最近公开发言/投票：",
        ],
        logs,
    )
    system_prompt = f"""你是狼人杀里的狼王，座位号{wolf_king.seat}。
你的性格：{describe_personality(wolf_king)}

机制：你已死亡，可以开枪带走一名存活玩家（不能带走自己）。

策略：
- 优先带走明牌预言家、女巫、守卫、猎人等关键好人。
- 其次带走压力位最大的好人或与你对刚的玩家。
- 绝不能带走存活的狼队队友。
- 即使没有把握，也应至少给一个高威胁好人，而不是放弃。

请直接回复一个整数，表示你要带走的座位号。只回复数字。"""
    return build_night_llm_messages(system_prompt, user_prompt)


def build_hunter_shoot_messages(
    hunter: Any,
    candidates: List[int],
    logs: Iterable[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    user_prompt = build_recent_public_night_context(
        [
            f"你是{hunter.seat}号猎人，刚刚死亡，可以开枪带走一名玩家。",
            f"可带走的存活玩家：{', '.join(str(c) for c in candidates)}",
            "",
            "最近公开发言/投票：",
        ],
        logs,
    )
    system_prompt = f"""你是狼人杀里的猎人，座位号{hunter.seat}。
你的性格：{describe_personality(hunter)}

机制：你已死亡，可以开枪带走一名存活玩家。被女巫毒死时不能开枪（这里已确认你能开枪）。

策略：
- 优先带走你最怀疑的狼人：发言空、立场飘、刀过你/队友的玩家。
- 如果场上有自跳预言家被悍跳，结合查验和发言判断真假再开。
- 不要乱开伤好人；但若实在没把握，也至少给一个最可疑的目标，而不是放弃。

请直接回复一个整数，表示你要带走的座位号。只回复数字。"""
    return build_night_llm_messages(system_prompt, user_prompt)


def build_fox_target_messages(
    fox: Any,
    night_count: int,
    candidates: List[int],
    known_results: Dict[int, str],
    logs: Iterable[Dict[str, Any]],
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
    )
    system_prompt = f"""你是狼人杀里的狐狸，座位号{fox.seat}。
你的性格：{describe_personality(fox)}

机制：
- 每晚选择一名玩家，嗅探该玩家及其左右邻座三人中是否存在狼人。
- 若某次结果为"没有狼人"，你将永久失去后续嗅探能力。
- 因此选择目标时要尽量挑你认为大概率有狼的三连，避免空嗅。

策略：
- 优先嗅探发言可疑或票型可疑的玩家三连。
- 避开你已经嗅过且为"没有狼人"的三连及其邻居（信息冗余）。
- 不要嗅自己。

请直接回复一个整数，表示你要嗅探的中心座位号。只回复数字。"""
    return build_night_llm_messages(system_prompt, user_prompt)


def build_white_wolf_explode_messages(
    white_wolf: Any,
    candidates: List[int],
    wolves_alive: int,
    goods_alive: int,
    logs: Iterable[Dict[str, Any]],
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
    )
    system_prompt = f"""你是狼人杀里的白狼王，座位号{white_wolf.seat}。
你的性格：{describe_personality(white_wolf)}

机制：
- 你只能在白天发言阶段自爆，自爆必须带走一名玩家，自爆后立刻进入黑夜，跳过当日剩余发言和投票。
- 其他出局方式（被票/被毒/被刀）均不触发任何技能，因此白狼王的核心价值就是关键时刻自爆换血。

策略：
- 自爆是高代价行为：要么换掉关键神职（明牌/自跳预言家、女巫、守卫、猎人），要么打断好人即将形成的高质量投票，要么救场（自己马上要被票出且狼队劣势）。
- 狼队仍有人数优势、且场上没有强威胁好人时，不要自爆，留到关键时刻。
- 如果你不打算自爆，请回复"不自爆"。
- 如果要自爆，请回复要带走的玩家座位号数字。

请按如下格式回复：
- 不自爆：回复"不自爆"。
- 自爆：直接回复要带走的座位号整数。"""
    return build_night_llm_messages(system_prompt, user_prompt)


def parse_white_wolf_explode_response(response: Optional[str], candidates: List[int]) -> Optional[int]:
    """解析白狼王是否自爆 + 目标。返回 None 表示不自爆。"""
    if not response:
        return None
    if "不自爆" in response or "不爆" in response or "保留" in response or "no" in response.lower():
        return None
    return parse_night_target_response(response, candidates)


def build_witch_poison_messages(witch: Any, night_count: int, candidates: List[int], logs: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    user_prompt = build_recent_public_night_context(
        [
            f"当前是第{night_count}夜",
            f"你是{witch.seat}号女巫",
            f"可毒杀目标：{', '.join(str(candidate) for candidate in candidates)}",
            "",
            "昨天的发言和投票情况：",
        ],
        logs,
    )
    system_prompt = f"""你是狼人杀游戏中的女巫，座位号{witch.seat}。
你的性格是：{witch.personality.name} - {witch.personality.description}

你可以选择使用毒药毒死一个玩家，或者不使用。
毒药只有一瓶，用完就没有了。

考虑因素：
- 是否有明确的狼人目标
- 毒错好人的风险
- 通常建议在有把握时再用毒

如果要使用毒药，请回复要毒的座位号数字。
如果不使用毒药，请回复"不用"或"跳过"。"""
    return build_night_llm_messages(system_prompt, user_prompt)
