"""
白天阶段 AI 发言与投票辅助逻辑。
"""

from __future__ import annotations

import random
import re
from typing import Any, Callable, Dict, Iterable, List, Optional

from app.domain.catalog import Camp, Role
from app.services.prompt_repo import render


def build_day_speech_user_prompt(seat: int, context: str, extra_info: str) -> str:
    """构建白天发言阶段的用户 prompt。"""
    _, user_prompt, _ = render(
        "day.speech",
        {"seat": seat, "context": context, "extra_info": extra_info},
    )
    return user_prompt


def build_day_vote_user_prompt(seat: int, context: str) -> str:
    """构建白天投票阶段的用户 prompt。"""
    _, user_prompt, _ = render("day.vote", {"seat": seat, "context": context})
    return user_prompt


def build_day_speech_prompt_with_params(seat: int, context: str, extra_info: str) -> tuple[str, Dict[str, Any]]:
    _, user_prompt, llm_params = render(
        "day.speech",
        {"seat": seat, "context": context, "extra_info": extra_info},
    )
    return user_prompt, llm_params


def build_day_vote_prompt_with_params(seat: int, context: str) -> tuple[str, Dict[str, Any]]:
    _, user_prompt, llm_params = render("day.vote", {"seat": seat, "context": context})
    return user_prompt, llm_params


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


def build_llm_messages_with_params(system_prompt: str, user_prompt: str, llm_params: Dict[str, Any]) -> List[Dict[str, Any]]:
    messages = build_llm_messages(system_prompt, user_prompt)
    if llm_params:
        messages.append({"role": "_meta", "llm_params": dict(llm_params)})
    return messages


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
    objective_key: Optional[str] = None,
    allied_seats: Iterable[int] = (),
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

    resolved_objective = objective_key or ("wolves" if player.camp == Camp.WOLF else "goods")

    for claimant in protected_claimants:
        if claimant in scores and resolved_objective == "goods":
            scores[claimant] -= 8

    if resolved_objective == "goods":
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

    if resolved_objective == "wolves":
        for teammate in set(alive_wolf_seats):
            if teammate in scores:
                scores[teammate] -= 100

    if resolved_objective == "lovers":
        for ally in set(allied_seats):
            if ally in scores:
                scores[ally] -= 1000

    return scores
