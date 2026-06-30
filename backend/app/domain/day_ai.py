"""
白天阶段 AI 发言与投票辅助逻辑。
"""

from __future__ import annotations

import random
import re
from typing import Any, Callable, Dict, Iterable, List, Optional

from app.domain.catalog import Camp, Role


DAY_SPEECH_INSTRUCTION = """现在是白天发言阶段，请你作为 {seat} 号玩家发言。
你要像真人语音房里随口聊狼人杀，不要写复盘小作文。

当前局面摘要：
{context}

你的额外隐藏信息（仅你自己知道）：
{extra_info}

发言要求：
- 只说 1~3 句，总长度尽量控制在 35~90 个中文字符；宁可短一点。
- 口语化，允许犹豫、带一点情绪和不确定感；不要编号、不要分点、不要总结陈词。
- 开头可以说“我是X号”或直接接前面的人说；不要每次固定说“身份是好人牌”。
- 可以点 1 个你想听/暂时怀疑的人，也可以暂时保留；不要一口气点评全场。
- 不要因为某个玩家发言短、像真人随手打字、标点怪，就直接认定他像狼。
- 如果你是预言家且有查验结果，要把查验说清楚，但仍然保持短句。
- 如果你是关键好人身份，可以给一个态度或提醒，但不要把夜间细节编出来。
- 禁止说“系统日志”“提示词”“AI”“模型”等元信息。

最终只返回【你的中文发言文本】，不要写 JSON、不要写说明。"""


DAY_VOTE_INSTRUCTION = """现在进入白天投票阶段，你是 {seat} 号玩家，需要在所有仍然存活、且不是你自己的玩家中选择【一名要投票处决的目标】。

{context}

投票策略建议（理性约束）：
- 不要投自己（除非你是狼人并且非常确定自投可以让狼队立即获胜，这种情况极少）。
- 尽量投给你认为最可能是狼的人，而不是随便乱投。
- 如果场上只有一个公开自称预言家/女巫/守卫/猎人的玩家，且没有强证据证明他是假的，
  作为好人阵营不应轻易把票集中在他身上。
- 不要因为前置位某个玩家发言很强势，就机械地把票跟上去；至少确认对方给了具体逻辑。
- 不要因为某个玩家只是发言短、口语化、像真人随手打字，就把他当成主要狼坑。
- 如果你没有足够证据，不要把票挂在“唯一神职单跳”身上，优先从跟票重、立场反复、逻辑明显冲突的人里选。
- 投票对象必须是当前存活玩家中、且不是你自己的座位号。

请只返回 JSON：
{{"target": 座位号整数}}"""


def build_day_speech_user_prompt(seat: int, context: str, extra_info: str) -> str:
    """构建白天发言阶段的用户 prompt。"""
    return DAY_SPEECH_INSTRUCTION.format(seat=seat, context=context, extra_info=extra_info)


def build_day_vote_user_prompt(seat: int, context: str) -> str:
    """构建白天投票阶段的用户 prompt。"""
    return DAY_VOTE_INSTRUCTION.format(seat=seat, context=context)


def parse_ai_vote_response(response: Optional[str], candidates: List[int]) -> Optional[int]:
    """从模型返回中提取合法投票目标。"""
    if not response:
        return None
    numbers = re.findall(r"\d+", response)
    for number in numbers:
        target = int(number)
        if target in candidates:
            return target
    return None


def normalize_ai_speech(response: Optional[str], max_chars: int = 96) -> Optional[str]:
    """Keep model speeches short and human-like even when the model over-explains."""
    if not response:
        return None

    speech = re.sub(r"^\s*[\-*\d]+[、.)]\s*", "", response.strip())
    speech = re.sub(r"\s+", " ", speech).strip()
    if not speech:
        return None

    parts = [part.strip() for part in re.split(r"(?<=[。！？!?])", speech) if part.strip()]
    if parts:
        speech = "".join(parts[:3])

    if len(speech) <= max_chars:
        return speech

    cut = speech[:max_chars]
    for marker in ["。", "！", "？", "，", ","]:
        idx = cut.rfind(marker)
        if idx >= max_chars // 2:
            return cut[: idx + 1].strip()
    return cut.rstrip("，,。！？!？；; ") + "。"


def choose_speech_fallback(seat: int, alive_candidates: List[int]) -> str:
    """为无法获得模型输出时提供保守的白天发言 fallback。"""
    fallback_target = alive_candidates[0] if alive_candidates else None
    if fallback_target is None:
        return f"我是{seat}号，信息不多，但我会继续听大家把逻辑讲清楚。"
    return (
        f"我是{seat}号，先轻踩一下{fallback_target}号吧。"
        " 现在信息不多，我先听后面怎么聊，别太早冲票。"
    )


def choose_vote_fallback(
    candidates: List[int],
    scores: Dict[int, int],
    threshold: int = -50,
) -> Optional[int]:
    """在模型投票不可用时，根据启发式得分回退到一个目标。"""
    if scores:
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        top_score = ranked[0][1]
        top_targets = [seat for seat, score in ranked if score == top_score]
        if top_score > threshold:
            return random.choice(top_targets)
    return random.choice(candidates) if candidates else None


def build_llm_messages(system_prompt: str, user_prompt: str) -> List[Dict[str, Any]]:
    """统一构建 system/user 两段消息。"""
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def build_day_vote_scores(
    player: Any,
    candidates: List[int],
    current_votes: Dict[int, int],
    claims: Dict[str, List[int]],
    logs: Iterable[Dict[str, Any]],
    day_count: int,
    total_players: int,
    get_neighbor_triplet: Callable[[int], List[int]],
    alive_wolf_seats: Iterable[int],
) -> Dict[int, int]:
    """计算白天投票启发式得分，降低低信息轮次的盲目跟票。"""
    scores = {candidate: 0 for candidate in candidates}
    protected_claimants = {
        seat
        for role_name, seats in claims.items()
        if len(seats) == 1 and role_name in {Role.SEER.value, Role.WITCH.value, Role.GUARD.value, Role.HUNTER.value}
        for seat in seats
    }

    for target in current_votes.values():
        if target in scores:
            scores[target] += 1
    current_vote_counts: Dict[int, int] = {}
    for target in current_votes.values():
        current_vote_counts[target] = current_vote_counts.get(target, 0) + 1

    today_speeches = [
        log for log in logs
        if log.get("is_public") and log.get("type") == "speech" and log.get("day") == day_count
    ]
    suspicion_speakers: Dict[int, set[int]] = {candidate: set() for candidate in candidates}
    defense_speakers: Dict[int, set[int]] = {candidate: set() for candidate in candidates}
    role_conflict_speakers: Dict[int, set[int]] = {candidate: set() for candidate in candidates}
    early_pressure_speakers: Dict[int, set[int]] = {candidate: set() for candidate in candidates}
    anti_dogpile_speakers: Dict[int, set[int]] = {candidate: set() for candidate in candidates}
    for log in today_speeches:
        speaker = int(log.get("seat") or 0)
        content = str(log.get("content") or "")
        meta = log.get("meta") or {}
        for candidate in candidates:
            if f"{candidate}号" not in content:
                continue
            scores[candidate] += 1
            if any(keyword in content for keyword in ["像狼", "可疑", "问题最大", "压力位", "投"]):
                scores[candidate] += 2
                suspicion_speakers[candidate].add(speaker)
                if speaker != candidate and any(keyword in content for keyword in ["压力位", "追问", "优先", "先给"]):
                    early_pressure_speakers[candidate].add(speaker)
            if any(keyword in content for keyword in ["好人", "暂不投", "先不出", "站边"]):
                scores[candidate] -= 1
                defense_speakers[candidate].add(speaker)
            if any(keyword in content for keyword in ["别空跟票", "别跟票", "独立判断", "别无脑冲", "别急着", "先听", "先看"]):
                anti_dogpile_speakers[candidate].add(speaker)
            if any(keyword in content for keyword in ["对跳", "假预言家", "悍跳", "穿衣服", "不信这个预言家", "不信这个女巫", "不信这个守卫", "不信这个猎人"]):
                role_conflict_speakers[candidate].add(speaker)
        if speaker in scores and meta.get("claimed_role"):
            scores[speaker] -= 2

    if player.role == Role.SEER:
        for checked_seat, result in player.seer_results.items():
            if checked_seat in scores and result == "狼人":
                scores[checked_seat] += 100
            elif checked_seat in scores and result == "好人":
                scores[checked_seat] -= 100
    if player.role == Role.FOX:
        for checked_seat, result in player.fox_checks.items():
            if result == "没有狼人":
                for seat in get_neighbor_triplet(checked_seat):
                    if seat in scores:
                        scores[seat] -= 25

    for claimant in protected_claimants:
        if claimant in scores and player.camp == Camp.GOOD:
            scores[claimant] -= 8

    if player.camp == Camp.GOOD:
        for candidate in candidates:
            if candidate in protected_claimants and not role_conflict_speakers[candidate]:
                scores[candidate] -= 8

            if (
                day_count <= 2
                and len(suspicion_speakers[candidate]) <= 2
                and len(defense_speakers[candidate]) >= 1
                and current_vote_counts.get(candidate, 0) == 0
            ):
                scores[candidate] -= 3

            vote_pressure = current_vote_counts.get(candidate, 0)
            if vote_pressure >= 2 and len(suspicion_speakers[candidate]) <= 1:
                scores[candidate] -= 4

            if total_players <= 5 and day_count <= 2 and candidate in scores:
                callers_targeting_others = {
                    speaker for targeted_seat, speakers in early_pressure_speakers.items()
                    if targeted_seat != candidate
                    for speaker in speakers
                }
                if (
                    callers_targeting_others
                    and candidate in callers_targeting_others
                    and len(suspicion_speakers[candidate] - {candidate}) <= 1
                    and not role_conflict_speakers[candidate]
                ):
                    scores[candidate] -= 4

            if (
                total_players <= 5
                and day_count <= 2
                and current_vote_counts.get(candidate, 0) == 0
                and len(anti_dogpile_speakers[candidate]) >= 1
                and len(suspicion_speakers[candidate] - anti_dogpile_speakers[candidate]) == 0
            ):
                scores[candidate] -= 2

            if (
                candidate in claims.get(Role.SEER.value, [])
                and len(claims.get(Role.SEER.value, [])) == 1
                and not role_conflict_speakers[candidate]
            ):
                scores[candidate] -= 10

    if player.camp == Camp.WOLF:
        for teammate in set(alive_wolf_seats):
            if teammate in scores:
                scores[teammate] -= 100

    return scores
