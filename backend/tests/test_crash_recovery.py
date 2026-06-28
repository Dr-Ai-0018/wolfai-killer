"""对局崩溃恢复集成测试。"""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import app.domain.engine.orchestration as orchestration_module  # noqa: E402
import app.domain.first_night as first_night_module  # noqa: E402
import app.domain.night.flow as night_flow_module  # noqa: E402
import app.domain.phantom as phantom_module  # noqa: E402
from app.domain.catalog import Camp, PERSONALITIES, Role  # noqa: E402
from app.domain.engine import GameEngine, GamePhase, Player  # noqa: E402
from app.domain.loop import run_game_round  # noqa: E402


async def _fast_sleep(_seconds):
    return None


def _build_engine(game_id: str) -> GameEngine:
    engine = GameEngine(
        game_id,
        {
            "api": {"base_url": "https://example.test", "api_key": "sk-test"},
            "models": ["gpt-a", "gpt-b"],
        },
    )
    engine.players = {
        1: Player(seat=1, role=Role.WOLF, camp=Camp.WOLF, is_human=False, model_name="gpt-a", personality=PERSONALITIES[0]),
        2: Player(seat=2, role=Role.WOLF_KING, camp=Camp.WOLF, is_human=False, model_name="gpt-b", personality=PERSONALITIES[1]),
        3: Player(seat=3, role=Role.SEER, camp=Camp.GOOD, is_human=False, model_name="gpt-a", personality=PERSONALITIES[2]),
        4: Player(seat=4, role=Role.WITCH, camp=Camp.GOOD, is_human=False, model_name="gpt-b", personality=PERSONALITIES[3]),
        5: Player(seat=5, role=Role.CUPID, camp=Camp.GOOD, is_human=False, model_name="gpt-a", personality=PERSONALITIES[4]),
        6: Player(seat=6, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False, model_name="gpt-b", personality=PERSONALITIES[5]),
        7: Player(seat=7, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False, model_name="gpt-a", personality=PERSONALITIES[6]),
    }
    engine.total_players = 7
    engine.num_wolves = 2
    return engine


def _install_deterministic_ai(engine: GameEngine) -> None:
    async def wolf_action(_wolves, candidates):
        if 3 in candidates:
            return 3
        return next((seat for seat in candidates if engine.players[seat].camp == Camp.GOOD), candidates[0])

    async def seer_action(_seer, candidates):
        return next((seat for seat in candidates if engine.players[seat].camp == Camp.WOLF), candidates[0] if candidates else None)

    async def witch_heal(_witch, _victim):
        return False

    async def witch_poison(_witch, _candidates):
        return None

    async def speech(player):
        if player.camp == Camp.WOLF:
            target = next(seat for seat, other in engine.players.items() if other.alive and other.camp == Camp.GOOD)
            return f"我是{player.seat}号，我怀疑{target}号。"
        target = next(seat for seat, other in engine.players.items() if other.alive and other.camp == Camp.WOLF)
        return f"我是{player.seat}号，我会投{target}号。"

    async def vote(player, candidates, _current_votes):
        if player.camp == Camp.WOLF:
            good_targets = [seat for seat in candidates if engine.players[seat].camp == Camp.GOOD]
            return good_targets[0] if good_targets else candidates[0]
        wolf_targets = [seat for seat in candidates if engine.players[seat].camp == Camp.WOLF]
        return wolf_targets[0] if wolf_targets else candidates[0]

    async def wolf_king_shot(_wolf_king, _candidates, _trigger_cause):
        return None

    engine.generate_ai_wolf_action = wolf_action
    engine.generate_ai_seer_action = seer_action
    engine.generate_ai_witch_heal = witch_heal
    engine.generate_ai_witch_poison = witch_poison
    engine.generate_ai_speech = speech
    engine.generate_ai_vote = vote
    engine.generate_ai_wolf_king_shot = wolf_king_shot


async def _continue_until_ended(engine: GameEngine) -> str:
    for _ in range(8):
        if engine.phase in {GamePhase.WAITING, GamePhase.NIGHT}:
            if await run_game_round(engine):
                break
        elif engine.phase == GamePhase.DAY:
            await engine.run_day()
            winner = engine.check_winner()
            if winner:
                await engine.end_game(winner)
                break
        elif engine.phase == GamePhase.VOTE:
            await engine.run_vote()
            winner = engine.check_winner()
            if winner:
                await engine.end_game(winner)
                break
        elif engine.phase == GamePhase.ENDED:
            break
    return engine.winner


class CrashRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_mid_game_restart_reaches_same_winner_as_uninterrupted_control(self):
        with (
            mock.patch.object(night_flow_module.asyncio, "sleep", side_effect=_fast_sleep),
            mock.patch.object(first_night_module.asyncio, "sleep", side_effect=_fast_sleep),
            mock.patch.object(phantom_module.asyncio, "sleep", side_effect=_fast_sleep),
            mock.patch.object(orchestration_module.asyncio, "sleep", side_effect=_fast_sleep),
        ):
            control = _build_engine("crash-control")
            _install_deterministic_ai(control)
            await control.run_night()
            self.assertEqual(control.phase, GamePhase.DAY)
            snap = control.to_snapshot()

            restored = GameEngine.from_snapshot(snap, control.config)
            _install_deterministic_ai(restored)

            control_winner = await _continue_until_ended(control)
            restored_winner = await _continue_until_ended(restored)

        self.assertEqual(control_winner, restored_winner)
        self.assertEqual(restored.phase, GamePhase.ENDED)


if __name__ == "__main__":
    unittest.main()
