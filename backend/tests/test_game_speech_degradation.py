from __future__ import annotations

import asyncio
import pathlib
import sys
import unittest
from unittest.mock import AsyncMock, patch


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.catalog import Camp, PERSONALITIES, Role
from app.domain.engine import GameEngine, GamePhase, Player


class GameSpeechDegradationTests(unittest.TestCase):
    def test_run_day_exposes_degraded_status_and_varied_fallbacks(self):
        engine = GameEngine("speech-degraded", {"api": {"api_key": ""}})
        engine.phase = GamePhase.DAY
        engine.day_count = 1
        for seat in range(1, 5):
            engine.players[seat] = Player(
                seat=seat,
                role=Role.VILLAGER,
                camp=Camp.GOOD,
                is_human=False,
                model_name="gpt-test",
                personality=PERSONALITIES[(seat - 1) % len(PERSONALITIES)],
            )
        engine.emit_state = AsyncMock()
        engine.run_vote = AsyncMock()

        async def scenario():
            with patch(
                "app.domain.engine.orchestration.resumable_sleep",
                new=AsyncMock(),
            ):
                await engine.run_day()

        asyncio.run(scenario())

        speeches = [log for log in engine.logs if log.get("type") == "speech"]
        self.assertEqual(len(speeches), 4)
        self.assertTrue(all(log["meta"]["speaker_kind"] == "ai" for log in speeches))
        self.assertTrue(all(log["meta"]["generation_status"] == "degraded" for log in speeches))
        self.assertTrue(all(log["meta"]["generation_source"] == "fallback_template" for log in speeches))
        self.assertTrue(all(log["meta"]["degraded_reason"] == "llm_unavailable" for log in speeches))
        self.assertEqual(len({log["meta"]["fallback_template_id"] for log in speeches}), 4)
        self.assertEqual(len({log["meta"]["fallback_target"] for log in speeches}), 4)


if __name__ == "__main__":
    unittest.main()
