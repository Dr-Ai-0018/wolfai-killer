"""GameEngine 对局编排 mixin。"""

import asyncio
from datetime import UTC, datetime
from typing import Any, Dict, List, Optional

from app.domain.catalog import Role
from app.domain.end import build_end_game_logs, build_game_record
from app.domain.loop import emit_initial_roles, run_game_round
from app.domain.night.flow import execute_night_phase
from app.domain.night.resolution import append_unique_deaths, build_night_announcement, should_apply_wolf_kill
from app.domain.day import build_human_speech_options, build_speech_log, resolve_human_speech
from app.domain.presets import apply_game_preset_to_request
from app.domain.setup import assign_mason_peers, build_player_specs
from app.domain.vote_flow import collect_vote_round, resolve_vote_outcome
from app.schemas.requests import CreateGameRequest
from app.services.stats_facade import stats_manager
from app.domain.human import submit_human_action_response, wait_for_human_action
from app.domain.action_pipeline import ActionSource, ActionValidationResult, validate_automatic_payload
from .controller import Controller
from .state import GamePhase, Player


class _OrchestrationMixin:
    async def setup(self, human_seats: List[int], total_players: int = 12, num_wolves: int = 3, 
                    role_config: Dict[str, int] = None, avatars: List[str] = None,
                    random_models: bool = True, seat_model_map: Dict[int, str] = None):
        """Initialize game with players
        
        Args:
            human_seats: 真人玩家座位号列表
            total_players: 总玩家数
            num_wolves: 狼人数量（如果role_config未指定）
            role_config: 自定义角色配置，如 {"WOLF": 3, "SEER": 1, "WITCH": 1, "VILLAGER": 5}
            avatars: 头像列表
            random_models: 是否随机分配模型
            seat_model_map: 手动模型分配 {座位号: 模型名}
        """
        self.total_players = total_players
        self.num_wolves = num_wolves

        player_specs = build_player_specs(
            total_players=total_players,
            human_seats=human_seats,
            num_wolves=num_wolves,
            models_pool=self.models_pool,
            role_config=role_config,
            avatars=avatars,
            random_models=random_models,
            seat_model_map=seat_model_map,
        )

        for spec in player_specs:
            initial_is_human = bool(spec.pop("is_human"))
            self.players[spec["seat"]] = Player(
                **spec,
                controller=Controller.HUMAN_ORIGINAL if initial_is_human else Controller.AI,
                initial_is_human=initial_is_human,
            )

        assign_mason_peers(self.players)
        
        self.start_time = datetime.now(UTC)
        self.add_log("system", "游戏已创建，等待开始...")
        await self.emit_state()

    async def wait_for_human(self, seat: int, action_type: str, options: Dict[str, Any], timeout: int = 120) -> Any:
        """Wait for human player action"""
        if timeout == 120:
            timeout = int(self.get_rule("defaults.human_action_timeout", 120))
        return await wait_for_human_action(self, seat, action_type, options, timeout=timeout)

    def submit_human_action(
        self,
        seat: int,
        action_data: Any,
        *,
        action_type: Optional[str] = None,
        source: ActionSource = ActionSource.HUMAN_WS,
        phase_id: Optional[str] = None,
    ) -> ActionValidationResult:
        """Submit human player action"""
        return submit_human_action_response(
            self,
            seat,
            action_data,
            action_type=action_type,
            source=source,
            phase_id=phase_id,
        )

    async def run_night(self):
        """Execute night phase with role announcements and phantom actions"""
        await self._maybe_snapshot()
        self.phase = GamePhase.NIGHT
        await execute_night_phase(self)

    async def resolve_night(self):
        """Resolve night actions and announce deaths"""
        deaths = []
        
        # Wolf kill (unless healed or guarded)
        if should_apply_wolf_kill(self.night_kill_target, self.night_healed, self.night_guarded):
            eliminated = await self.eliminate_player(self.night_kill_target, "wolf_kill")
            append_unique_deaths(deaths, eliminated)
        
        # Witch poison
        if self.night_poisoned:
            eliminated = await self.eliminate_player(self.night_poisoned, "poison")
            append_unique_deaths(deaths, eliminated)
        
        # Announce
        self.day_count += 1
        self.phase = GamePhase.DAY

        announcement = build_night_announcement(self.day_count, deaths)
        self.add_log(announcement["type"], announcement["content"], meta=announcement["meta"])
        
        await self.emit_state()

    async def run_day(self):
        """Execute day phase - speeches and voting"""
        await self._maybe_snapshot()
        self.add_log("phase", "开始白天发言环节")
        self.day_aborted = False
        await self.emit_state()

        # Speeches
        for seat in sorted(self.get_alive_seats()):
            if self.day_aborted:
                break
            player = self.players[seat]
            if not player.alive:
                continue

            # 白狼王 AI 在发言前判断是否自爆带人
            if player.role == Role.WHITE_WOLF and not player.is_human:
                if await self.maybe_white_wolf_self_explode(player):
                    break

            if player.is_human:
                options = build_human_speech_options()
                if player.role == Role.WHITE_WOLF:
                    options = {
                        **options,
                        "can_self_explode": True,
                        "self_explode_candidates": [s for s in self.get_alive_seats() if s != seat],
                        "message": "请发言；或选择自爆带走一名玩家（自爆后白天提前结束）",
                    }
                response = await self.wait_for_human(seat, "speech", options)
                if (
                    player.role == Role.WHITE_WOLF
                    and response
                    and response.get("self_explode")
                    and isinstance(response.get("target"), int)
                ):
                    if await self.white_wolf_self_explode(seat, int(response["target"])):
                        break
                speech = resolve_human_speech(response)
            else:
                generated_speech = await self.generate_ai_speech(player)
                validation = validate_automatic_payload(
                    self,
                    seat,
                    "speech",
                    {"content": generated_speech},
                )
                speech = validation.payload.get("content") if validation else "（未发言）"

            payload = build_speech_log(seat, speech, self.extract_speech_meta)
            self.add_log(payload["type"], payload["content"], seat=payload["seat"], meta=payload["meta"])
            await self.emit_state()
            await asyncio.sleep(0.5)  # Brief pause between speeches

        # Voting（若白天因自爆中断则跳过）
        if not self.day_aborted:
            # 让最后一人发言在大屏 linger 完成 · 跟前面人节奏对齐
            await asyncio.sleep(2.5)
            await self.run_vote()

    async def run_vote(self):
        """Execute voting phase - 顺序执行，每个投票后实时广播"""
        self.phase = GamePhase.VOTE
        self.add_log("phase", "开始投票环节")
        await self.emit_state()

        votes, last_voter_by_target = await collect_vote_round(self)
        await resolve_vote_outcome(self, votes, last_voter_by_target)

        await self.emit_state()
        await self._maybe_snapshot()

    async def start(self):
        """Start the game"""
        if self.phase != GamePhase.WAITING:
            return
        
        self.add_log("system", "游戏开始！")
        await self.emit_state()
        await emit_initial_roles(self)
        
        # Main loop
        while True:
            if await run_game_round(self):
                return

    async def end_game(self, winner: str):
        """End the game"""
        self.phase = GamePhase.ENDED
        self.winner = winner
        end_log, reveal_log = build_end_game_logs(self.players, winner)
        self.add_log(end_log["type"], end_log["content"])
        self.add_log(reveal_log["type"], reveal_log["content"])
        
        await self.emit_state()
        await self._maybe_snapshot()
        
        # 记录游戏统计
        await self._record_game_stats(winner)

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False

    async def _record_game_stats(self, winner: str):
        """记录游戏统计到持久化存储"""
        try:
            from app.services.stats_facade import stats_manager
            
            end_time = datetime.now(UTC)
            game_record = build_game_record(
                game_id=self.game_id,
                start_time=self.start_time,
                end_time=end_time,
                players=self.players,
                winner=winner,
                day_count=self.day_count,
                night_count=self.night_count,
                logs=self.logs,
                day_summary=self.build_day_summary(),
                phantom_actions=self.phantom_actions,
            )
            
            stats_manager.record_game(game_record)
            print(f"Game stats recorded: {self.game_id}")
        except Exception as e:
            print(f"Failed to record game stats: {e}")
