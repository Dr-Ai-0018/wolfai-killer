"""
白天阶段 AI 发言与投票辅助逻辑。
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional

from app.domain.catalog import Camp, Role
from app.services.prompt_repo import render


@dataclass(frozen=True)
class SpeechGeneration:
    """AI 发言结果，以及公开展示所需的安全生成状态。"""

    content: str
    source: str = "llm"
    degraded: bool = False
    degraded_reason: Optional[str] = None
    fallback_template_id: Optional[str] = None
    fallback_target: Optional[int] = None

    def to_log_meta(self) -> Dict[str, Any]:
        meta: Dict[str, Any] = {
            "speaker_kind": "ai",
            "generation_status": "degraded" if self.degraded else "normal",
            "generation_source": self.source,
            "degraded": self.degraded,
        }
        if self.degraded_reason:
            meta["degraded_reason"] = self.degraded_reason
        if self.fallback_template_id:
            meta["fallback_template_id"] = self.fallback_template_id
        if self.fallback_target is not None:
            meta["fallback_target"] = self.fallback_target
        return meta


_TARGETED_SPEECH_FALLBACKS = (
    (
        "observe_viewpoint",
        "我是{seat}号，这轮信息还不完整，我先记一下{target}号的视角，等他后续补充再判断。",
    ),
    (
        "request_reasoning",
        "我是{seat}号，暂时不站死边。{target}号可以把自己的怀疑链和准备怎么投讲完整一点。",
    ),
    (
        "avoid_rush_vote",
        "我是{seat}号，前置位信息还薄，我不会因为一句短发言就冲票；先听完{target}号再比较。",
    ),
    (
        "soft_watch",
        "我是{seat}号，先把{target}号放在观察位，但这只是留意，不是现在就认定他有问题。",
    ),
    (
        "check_consistency",
        "我是{seat}号，这轮更想看大家前后逻辑是否一致，{target}号后面发言时可以回应一下前面的观点。",
    ),
    (
        "ask_vote_plan",
        "我是{seat}号，目前没有足够证据出人。{target}号可以说清楚自己最想听谁、最后可能投谁。",
    ),
    (
        "resist_bandwagon",
        "我是{seat}号，先别形成惯性票，我会把{target}号和其他人的逻辑横向比较后再决定。",
    ),
    (
        "wait_independent_read",
        "我是{seat}号，我更看重后置位有没有独立判断；等{target}号聊完，我再给更明确的倾向。",
    ),
)

_TARGETLESS_SPEECH_FALLBACKS = (
    ("listen_first", "我是{seat}号，现在公开信息有限，我先听大家把各自的判断依据讲清楚。"),
    ("compare_logic", "我是{seat}号，这轮先不急着定人，我会重点比较每个人前后说法是否一致。"),
    ("avoid_bandwagon", "我是{seat}号，场上暂时没有足够线索，先避免跟风，等更多信息出来再投。"),
    ("request_detail", "我是{seat}号，我目前没有明确怀疑对象，后面发言尽量带上理由和票型。"),
)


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
    # 圆桌已有座位标识；移除模型惯用的空洞报号开场，但保留“我是3号预言家”等有效声明。
    speech = re.sub(r"^我是\s*\d+\s*号[，,：:]\s*", "", speech)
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


def build_speech_fallback(
    seat: int,
    alive_candidates: List[int],
    *,
    day_count: int = 0,
    degraded_reason: str = "llm_unavailable",
) -> SpeechGeneration:
    """构建确定性但分散的保守发言，避免整桌复读或集中踩最低座位。"""

    normalized_seat = max(1, int(seat))
    normalized_day = max(0, int(day_count))
    candidates: List[int] = []
    for candidate in alive_candidates:
        try:
            normalized_candidate = int(candidate)
        except (TypeError, ValueError):
            continue
        if normalized_candidate > 0 and normalized_candidate != normalized_seat:
            candidates.append(normalized_candidate)
    candidates = sorted(set(candidates))

    if candidates:
        template_index = ((normalized_seat - 1) * 3 + normalized_day * 5) % len(_TARGETED_SPEECH_FALLBACKS)
        template_id, template = _TARGETED_SPEECH_FALLBACKS[template_index]
        target = candidates[(normalized_seat + normalized_day - 1) % len(candidates)]
        content = template.format(seat=normalized_seat, target=target)
    else:
        template_index = ((normalized_seat - 1) * 3 + normalized_day) % len(_TARGETLESS_SPEECH_FALLBACKS)
        template_id, template = _TARGETLESS_SPEECH_FALLBACKS[template_index]
        target = None
        content = template.format(seat=normalized_seat)

    return SpeechGeneration(
        content=content,
        source="fallback_template",
        degraded=True,
        degraded_reason=degraded_reason,
        fallback_template_id=template_id,
        fallback_target=target,
    )


def choose_speech_fallback(seat: int, alive_candidates: List[int], *, day_count: int = 0) -> str:
    """兼容旧调用方：只返回降级发言文本。"""

    return build_speech_fallback(seat, alive_candidates, day_count=day_count).content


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
