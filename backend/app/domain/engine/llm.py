"""LLM 调用与 AI 决策生成 mixin。"""

import hashlib
import json
from typing import Dict, List, Optional

from app.services.llm_client import LLMError, LLMRequestAbortedError, LLMResult, split_instructions
from app.domain.cancellation import wait_if_paused_or_ended
from app.domain.ai_context import build_extra_role_info, build_vote_context
from app.domain.catalog import Camp, Role
from app.domain.lovers import lovers_know_each_other_seat
from app.domain.log_audience import LogAudienceType
from app.domain.day_ai import (
    build_day_speech_prompt_with_params,
    build_day_speech_user_prompt,
    build_day_vote_prompt_with_params,
    build_day_vote_user_prompt,
    build_llm_messages,
    build_llm_messages_with_params,
    build_speech_fallback,
    normalize_ai_speech,
    parse_ai_vote_response,
    SpeechGeneration,
)
from app.domain.special_roles import choose_cupid_pair, choose_wild_child_idol
from app.services.prompt_repo import render
from app.domain.night.ai import (
    build_beauty_messages,
    build_fox_target_messages,
    build_guard_messages,
    build_hunter_shoot_messages,
    build_seer_messages,
    build_white_wolf_explode_messages,
    build_witch_heal_messages,
    build_witch_poison_messages,
    build_wolf_king_shoot_messages,
    build_wolf_messages,
    parse_night_target_response,
    parse_white_wolf_explode_response,
    parse_witch_poison_response,
    should_use_heal_response,
    should_witch_heal_fallback,
)
from .state import Player


class _LLMMixin:
    def build_prompt_cache_key(self, player: Player, cache_namespace: str) -> str:
        """Keep a stable cache key per game, seat, model, and interaction type."""
        raw_key = f"{self.game_id}|seat:{player.seat}|model:{player.model_name}|ns:{cache_namespace}"
        return "wolf-" + hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:32]

    def split_message_payload(self, messages: List[Dict]) -> tuple[List[Dict], Dict]:
        llm_params: Dict = {}
        filtered: List[Dict] = []
        for message in messages:
            if message.get("role") == "_meta":
                llm_params.update(message.get("llm_params") or {})
                continue
            filtered.append(message)
        return filtered, llm_params

    async def call_llm(self, player: Player, messages: List[Dict], cache_namespace: str = "generic") -> Optional[str]:
        """走 LLMClient 调真模型；失败时记 llm_failure 日志，返回 None 让上层自行决定降级。"""
        await wait_if_paused_or_ended(self)
        if not self.llm_client.is_configured:
            return None

        filtered_messages, llm_params = self.split_message_payload(messages)
        instructions, input_messages = split_instructions(filtered_messages)
        prompt_cache_key = self.build_prompt_cache_key(player, cache_namespace)

        while True:
            try:
                result: LLMResult = await self.llm_client.complete_with_retry(
                    model=player.model_name,
                    instructions=instructions,
                    input_messages=input_messages,
                    prompt_cache_key=prompt_cache_key,
                    cache_namespace=cache_namespace,
                    **llm_params,
                )
                break
            except LLMRequestAbortedError:
                # 排队/退避期间遇到暂停时不把整局误判为失败；恢复后重新发起。
                await wait_if_paused_or_ended(self)
            except LLMError as e:
                error_type = type(e).__name__
                status_code = getattr(e, "status_code", None)
                self.add_log(
                    "llm_failure",
                    (
                        f"seat={player.seat} model={player.model_name} ns={cache_namespace} "
                        f"err={error_type} status_code={status_code}"
                    ),
                    seat=player.seat,
                    audience=LogAudienceType.GOD,
                    meta={
                        "seat": player.seat,
                        "model": player.model_name,
                        "cache_namespace": cache_namespace,
                        "error_type": error_type,
                        # 上游异常可能包含请求凭据、Prompt 或响应正文。
                        "error": error_type,
                        "status_code": status_code,
                    },
                )
                return None

        # 请求在途时可能发生暂停/终止；结果只能在恢复后且对局仍活动时落日志与状态。
        await wait_if_paused_or_ended(self)
        self.add_log(
            "llm_trace",
            (
                f"seat={player.seat} model={player.model_name} ns={cache_namespace} "
                f"prompt_cache_key={result.prompt_cache_key} input_tokens={result.input_tokens} "
                f"cached_tokens={result.cached_tokens} output_tokens={result.output_tokens}"
            ),
            seat=player.seat,
            audience=LogAudienceType.GOD,
            meta={
                "seat": player.seat,
                "model": player.model_name,
                "cache_namespace": cache_namespace,
                "prompt_cache_key": result.prompt_cache_key,
                "input_tokens": result.input_tokens,
                "cached_tokens": result.cached_tokens,
                "output_tokens": result.output_tokens,
            },
        )
        return result.text

    async def call_llm_json(self, player: Player, messages: List[Dict]) -> Optional[Dict]:
        """Call LLM and parse JSON response"""
        text = await self.call_llm(player, messages)
        if not text:
            return None
        
        try:
            # Extract JSON from response
            start = text.find("{")
            end = text.rfind("}") + 1
            if start >= 0 and end > start:
                return json.loads(text[start:end])
        except:
            pass
        return None


class _AIGeneratorsMixin:
    async def generate_ai_cupid_pair(self, cupid: Player, candidates: List[int]) -> List[int]:
        if len(candidates) < 2:
            return []
        system, user, params = render(
            "first_night.cupid.pair",
            {"seat": cupid.seat, "candidates": candidates},
        )
        messages = build_llm_messages_with_params(self.build_system_prompt(cupid) + "\n" + system, user, params)
        response = await self.call_llm(cupid, messages, cache_namespace="first-night-cupid")
        try:
            body = json.loads(response[response.index("{"):response.rindex("}") + 1]) if response else {}
            pair = choose_cupid_pair(candidates, body.get("pair"))
        except (ValueError, AttributeError, TypeError):
            pair = []
        if not pair:
            self._audit_invalid_ai_action(cupid, response, "first-night-cupid")
        return pair

    async def generate_ai_wild_child_idol(self, wild_child: Player, candidates: List[int]) -> Optional[int]:
        if not candidates:
            return None
        system, user, params = render(
            "first_night.wild_child.idol",
            {"seat": wild_child.seat, "candidates": candidates},
        )
        messages = build_llm_messages_with_params(self.build_system_prompt(wild_child) + "\n" + system, user, params)
        response = await self.call_llm(wild_child, messages, cache_namespace="first-night-wild-child")
        target = choose_wild_child_idol(candidates, parse_ai_vote_response(response, candidates))
        if target is None:
            self._audit_invalid_ai_action(wild_child, response, "first-night-wild-child")
        return target

    def _audit_invalid_ai_action(self, player: Player, response: Optional[str], namespace: str) -> None:
        reason = "llm_unavailable" if response is None else "invalid_llm_output"
        self.add_log(
            "ai_action_abstain",
            f"seat={player.seat} ns={namespace} reason={reason}",
            seat=player.seat,
            audience=LogAudienceType.GOD,
            meta={"seat": player.seat, "cache_namespace": namespace, "reason": reason},
        )

    def _resolve_ai_target(self, player: Player, response: Optional[str], candidates: List[int], namespace: str) -> Optional[int]:
        target = parse_night_target_response(response, candidates)
        if target is None:
            self._audit_invalid_ai_action(player, response, namespace)
        return target

    async def generate_ai_guard_action(self, guard: Player, candidates: List[int]) -> Optional[int]:
        """AI守卫决策"""
        if not candidates:
            return None
        objective = self.get_effective_objective(guard)
        messages = build_guard_messages(
            guard,
            self.night_count,
            self.get_alive_seats(),
            candidates,
            self.logs,
            objective.description,
        )
        response = await self.call_llm(guard, messages, cache_namespace="night-guard")
        return self._resolve_ai_target(guard, response, candidates, "night-guard")

    async def generate_ai_wolf_action(self, wolves: List[Player], candidates: List[int]) -> Optional[int]:
        """生成 wolves[0] 的独立狼刀意向；无有效模型结果时返回无意见。"""
        if not candidates or not wolves:
            return None
        leader = wolves[0]
        objective = self.get_effective_objective(leader)
        candidates = self.get_ai_hostile_candidates(leader, candidates)
        if not candidates:
            return None
        messages = build_wolf_messages(
            leader,
            wolves,
            self.night_count,
            candidates,
            self.logs,
            objective.description,
        )
        response = await self.call_llm(leader, messages, cache_namespace="night-wolf")
        return self._resolve_ai_target(leader, response, candidates, "night-wolf")

    async def generate_ai_seer_action(self, seer: Player, candidates: List[int]) -> Optional[int]:
        """AI预言家决策"""
        if not candidates:
            return None
        objective = self.get_effective_objective(seer)
        messages = build_seer_messages(
            seer,
            self.night_count,
            candidates,
            self.logs,
            objective.description,
        )
        response = await self.call_llm(seer, messages, cache_namespace="night-seer")
        return self._resolve_ai_target(seer, response, candidates, "night-seer")

    async def generate_ai_witch_heal(self, witch: Player, victim: int) -> bool:
        """AI女巫决策 - 是否救人"""
        claim_summary = self.build_public_claim_summary()
        sole_seer_claim = claim_summary.get(Role.SEER.value, [])
        objective = self.get_effective_objective(witch)
        if (
            objective.key == "lovers"
            and lovers_know_each_other_seat(self.config)
            and victim in objective.allied_seats
        ):
            return True
        small_lobby_single_wolf = len(self.players) == 5 and len([p for p in self.players.values() if p.camp == Camp.WOLF]) == 1
        messages = build_witch_heal_messages(
            witch,
            self.night_count,
            victim,
            sole_seer_claim,
            self.logs,
            objective.description,
        )
        response = await self.call_llm(witch, messages, cache_namespace="night-witch-heal")
        if response:
            return should_use_heal_response(response)
        self.add_log(
            "ai_action_fallback",
            f"seat={witch.seat} ns=night-witch-heal reason=llm_unavailable",
            seat=witch.seat,
            audience=LogAudienceType.GOD,
            meta={"seat": witch.seat, "cache_namespace": "night-witch-heal", "reason": "llm_unavailable"},
        )
        return should_witch_heal_fallback(
            self.night_count,
            victim,
            witch.seat,
            sole_seer_claim,
            small_lobby_single_wolf,
        )

    async def generate_ai_witch_poison(self, witch: Player, candidates: List[int]) -> Optional[int]:
        """AI女巫决策 - 是否毒人"""
        if not candidates:
            return None
        objective = self.get_effective_objective(witch)
        candidates = self.get_ai_hostile_candidates(witch, candidates)
        if not candidates:
            return None
        messages = build_witch_poison_messages(
            witch,
            self.night_count,
            candidates,
            self.logs,
            objective.description,
        )
        response = await self.call_llm(witch, messages, cache_namespace="night-witch-poison")
        return parse_witch_poison_response(response, candidates)

    async def generate_ai_beauty_action(self, beauty: Player, candidates: List[int]) -> Optional[int]:
        """AI 狼美人决策 - 选择今晚魅惑目标。"""
        if not candidates:
            return None
        objective = self.get_effective_objective(beauty)
        candidates = self.get_ai_hostile_candidates(beauty, candidates)
        if not candidates:
            return None
        messages = build_beauty_messages(
            beauty,
            self.night_count,
            self.get_alive_seats(),
            candidates,
            beauty.charm_target,
            self.logs,
            objective.description,
        )
        response = await self.call_llm(beauty, messages, cache_namespace="night-beauty")
        return self._resolve_ai_target(beauty, response, candidates, "night-beauty")

    async def generate_ai_fox_action(self, fox: Player, candidates: List[int]) -> Optional[int]:
        """AI 狐狸决策 - 选择今晚嗅探的中心目标。"""
        if not candidates:
            return None
        objective = self.get_effective_objective(fox)
        messages = build_fox_target_messages(
            fox,
            self.night_count,
            candidates,
            fox.fox_checks,
            self.logs,
            objective.description,
        )
        response = await self.call_llm(fox, messages, cache_namespace="night-fox")
        return self._resolve_ai_target(fox, response, candidates, "night-fox")

    async def generate_ai_hunter_shot(self, hunter: Player, candidates: List[int]) -> Optional[int]:
        """AI 猎人决策 - 死亡时开枪带走谁。"""
        if not candidates:
            return None
        objective = self.get_effective_objective(hunter)
        candidates = self.get_ai_hostile_candidates(hunter, candidates)
        if not candidates:
            return None
        messages = build_hunter_shoot_messages(
            hunter,
            candidates,
            self.logs,
            objective.description,
        )
        response = await self.call_llm(hunter, messages, cache_namespace="hunter-shoot")
        return self._resolve_ai_target(hunter, response, candidates, "hunter-shoot")

    async def generate_ai_wolf_king_shot(self, wolf_king: Player, candidates: List[int], trigger_cause: str) -> Optional[int]:
        """AI 狼王决策 - 出局时开枪带走谁。"""
        if not candidates:
            return None
        objective = self.get_effective_objective(wolf_king)
        candidates = self.get_ai_hostile_candidates(wolf_king, candidates)
        if not candidates:
            return None
        messages = build_wolf_king_shoot_messages(
            wolf_king,
            candidates,
            trigger_cause,
            self.logs,
            objective.description,
        )
        response = await self.call_llm(wolf_king, messages, cache_namespace="wolf-king-shoot")
        return self._resolve_ai_target(wolf_king, response, candidates, "wolf-king-shoot")

    async def generate_ai_white_wolf_explode(self, white_wolf: Player, candidates: List[int]) -> Optional[int]:
        """AI 白狼王决策 - 是否自爆 + 带走目标。返回 None 表示不自爆。"""
        if not candidates:
            return None
        objective = self.get_effective_objective(white_wolf)
        candidates = self.get_ai_hostile_candidates(white_wolf, candidates)
        if not candidates:
            return None
        messages = build_white_wolf_explode_messages(
            white_wolf,
            candidates,
            len(self.get_alive_wolves()),
            len(self.get_alive_goods()),
            self.logs,
            objective.description,
        )
        response = await self.call_llm(white_wolf, messages, cache_namespace="white-wolf-explode")
        return parse_white_wolf_explode_response(response, candidates)

    async def generate_ai_speech(self, player: Player) -> SpeechGeneration:
        """Generate AI player speech"""
        context = self.build_context_for_player(player)
        sys_prompt = self.build_system_prompt(player)
        
        extra_info = build_extra_role_info(player)
        user_prompt, llm_params = build_day_speech_prompt_with_params(player.seat, context, extra_info)
        messages = build_llm_messages_with_params(sys_prompt, user_prompt, llm_params)
        
        response = await self.call_llm(player, messages, cache_namespace="day-speech")
        speech = normalize_ai_speech(response)
        if speech:
            return SpeechGeneration(content=speech)

        alive_candidates = [seat for seat in sorted(self.get_alive_seats()) if seat != player.seat]
        degraded_reason = "llm_unavailable" if response is None else "invalid_llm_output"
        return build_speech_fallback(
            player.seat,
            alive_candidates,
            day_count=self.day_count,
            degraded_reason=degraded_reason,
        )

    async def generate_ai_last_words(self, player: Player) -> SpeechGeneration:
        """Generate a voted player's final statement with an audited fallback."""
        messages = build_llm_messages(
            self.build_system_prompt(player),
            f"你是{player.seat}号，刚因白天投票结算出局。根据公开局势和自身身份，留一段不超过80字的遗言。"
            "只说此刻已发生的事；不要要求已经发过言的人稍后回应，也不要编造查验或技能结果。\n"
            f"局势：{self.build_context_for_player(player)}",
        )
        response = await self.call_llm(player, messages, cache_namespace="vote-last-words")
        content = normalize_ai_speech(response, max_chars=80)
        if content:
            return SpeechGeneration(content=content)
        return SpeechGeneration(
            content="我的票型和发言都在场上，留给大家回看。",
            source="fallback_template",
            degraded=True,
            degraded_reason="llm_unavailable" if response is None else "invalid_llm_output",
        )

    async def generate_ai_vote(self, player: Player, candidates: List[int], current_votes: Dict[int, int]) -> Optional[int]:
        """AI玩家投票决策 - 使用LLM"""
        candidates = self.get_ai_hostile_candidates(player, candidates)
        if not candidates:
            return None
        context = build_vote_context(
            player=player,
            day_count=self.day_count,
            alive_seats=self.get_alive_seats(),
            candidates=candidates,
            current_votes=current_votes,
            logs=self.logs,
            claim_summary=self.build_public_claim_summary(),
        )
        
        sys_prompt = self.build_system_prompt(player)
        user_prompt, llm_params = build_day_vote_prompt_with_params(player.seat, context)
        messages = build_llm_messages_with_params(sys_prompt, user_prompt, llm_params)
        
        response = await self.call_llm(player, messages, cache_namespace="day-vote")
        target = parse_ai_vote_response(response, candidates)
        if target is not None:
            return target
        reason = "llm_unavailable" if response is None else "invalid_llm_output"
        self.add_log(
            "ai_vote_abstain",
            f"seat={player.seat} ns=day-vote reason={reason}",
            seat=player.seat,
            audience=LogAudienceType.GOD,
            meta={"seat": player.seat, "cache_namespace": "day-vote", "reason": reason},
        )
        return None
