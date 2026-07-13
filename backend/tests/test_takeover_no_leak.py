"""Takeover state-machine, snapshot compatibility, and prompt leak guards."""

from __future__ import annotations

import pathlib
import sys
import unittest


BACKEND_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.domain.catalog import Camp, PERSONALITY_MAP, Role
from app.domain.engine import Controller, GameEngine, Player


def build_engine(game_id: str = "takeover-no-leak") -> GameEngine:
    return GameEngine(
        game_id,
        {
            "api": {
                "base_url": "https://example.test",
                "api_key": "sk-test",
                "default_timeout": 5,
            },
            "models": ["gpt-test"],
        },
    )


class TakeoverNoLeakTests(unittest.TestCase):
    def test_public_dict_frozen_after_takeover(self):
        player = Player(
            seat=8,
            role=Role.SEER,
            camp=Camp.GOOD,
            controller=Controller.HUMAN_TAKEOVER,
            initial_is_human=False,
            model_name="gpt-test",
        )

        public = player.to_public_dict()

        self.assertFalse(public["is_human"])
        self.assertEqual(public["model_name"], "gpt-test")

    def test_private_dict_reflects_takeover(self):
        player = Player(
            seat=8,
            role=Role.SEER,
            camp=Camp.GOOD,
            controller=Controller.HUMAN_TAKEOVER,
            initial_is_human=False,
        )

        private = player.to_private_dict({8: player})

        self.assertTrue(private["is_human"])
        self.assertEqual(private["controller"], Controller.HUMAN_TAKEOVER.value)

    def test_snapshot_roundtrip_preserves_controller_and_takeover_state(self):
        engine = build_engine()
        engine.players = {
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=True, alive=False),
            8: Player(
                seat=8,
                role=Role.WOLF,
                camp=Camp.WOLF,
                controller=Controller.HUMAN_TAKEOVER,
                initial_is_human=False,
            ),
        }
        engine.takeover_log = [{"seat": 8, "action": "takeover"}]
        engine.observer_dead_seats = {3}

        snapshot = engine.to_snapshot()
        restored = GameEngine.from_snapshot(snapshot, engine.config)

        self.assertEqual(snapshot["players"][8]["controller"], Controller.HUMAN_TAKEOVER.value)
        self.assertFalse(snapshot["players"][8]["initial_is_human"])
        self.assertEqual(restored.players[8].controller, Controller.HUMAN_TAKEOVER)
        self.assertFalse(restored.players[8].initial_is_human)
        self.assertEqual(restored.takeover_log, engine.takeover_log)
        self.assertEqual(restored.observer_dead_seats, {3})

    def test_old_snapshot_falls_back_to_original_controller(self):
        old_player = Player(
            seat=1,
            role=Role.VILLAGER,
            camp=Camp.GOOD,
            is_human=True,
        ).to_snapshot_dict()
        old_player.pop("controller")
        old_player.pop("initial_is_human")

        restored = Player.from_snapshot_dict(old_player, PERSONALITY_MAP)

        self.assertEqual(restored.controller, Controller.HUMAN_ORIGINAL)
        self.assertTrue(restored.initial_is_human)

    def test_no_ai_prompt_reads_controller_state(self):
        banned = (".is_human", ".controller", ".initial_is_human")
        paths = (
            BACKEND_DIR / "app" / "domain" / "ai_context.py",
            BACKEND_DIR / "app" / "domain" / "day_ai.py",
            BACKEND_DIR / "app" / "domain" / "night" / "ai.py",
        )

        for path in paths:
            source = path.read_text(encoding="utf-8")
            for name in banned:
                self.assertNotIn(name, source, f"{path} 疑似读取控制权字段 {name}")


class TakeoverObserverTests(unittest.IsolatedAsyncioTestCase):
    async def test_eliminated_human_moves_to_observer_dead_after_resolution(self):
        engine = build_engine("takeover-observer")
        engine.players = {
            1: Player(seat=1, role=Role.VILLAGER, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }

        await engine.eliminate_player(1, "vote", allow_hunter=False, allow_wolf_king=False)

        self.assertEqual(engine.players[1].controller, Controller.OBSERVER_DEAD)
        self.assertIn(1, engine.observer_dead_seats)


if __name__ == "__main__":
    unittest.main()
