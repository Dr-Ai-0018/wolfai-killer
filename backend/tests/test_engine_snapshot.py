"""GameEngine / Player 快照 round-trip 测试。"""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from datetime import UTC, datetime

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.domain.catalog import Camp, PERSONALITIES, Role  # noqa: E402
from app.domain.engine import GameEngine, GamePhase, Player  # noqa: E402


def _build_engine() -> GameEngine:
    engine = GameEngine(
        "snapshot-game",
        {
            "api": {
                "base_url": "https://example.test",
                "api_key": "sk-test",
                "default_timeout": 5,
            },
            "models": ["gpt-a", "gpt-b"],
        },
        god_mode_password="gm",
    )
    engine.phase = GamePhase.VOTE
    engine.day_count = 2
    engine.night_count = 1
    engine.paused = True
    engine.winner = None
    engine.end_reason = "manual_termination"
    engine.day_aborted = True
    engine.powers_disabled = True
    engine.angel_victory_seat = 7
    engine.current_action_role = "女巫"
    engine.current_action_message = "女巫请睁眼"
    engine.waiting_for_human = 4
    engine.human_action_type = "witch"
    engine.human_action_options = {"candidates": [1, 2, 3]}
    engine.human_action_phase_id = "vote:2:1:witch:7"
    engine.human_action_sequence = 7
    engine.automatic_action_sequence = 11
    engine.human_response = {"target": 3}
    engine.total_players = 7
    engine.num_wolves = 2
    engine.start_time = datetime(2026, 6, 28, 10, 0, tzinfo=UTC)
    engine.restricted_voters_next_day = {2, 4}
    engine.current_votes = {1: 3, 2: 3}
    engine.vote_counts = {3: 2}
    engine.cupid_paired = True
    engine.night_kill_target = 5
    engine.night_healed = True
    engine.night_poisoned = 6
    engine.night_guarded = 7
    engine.seat_secrets = {2: "SEAT02", 4: "SEAT04"}
    engine.players = {
        1: Player(
            seat=1,
            role=Role.WOLF_KING,
            camp=Camp.WOLF,
            is_human=False,
            model_name="gpt-a",
            personality=PERSONALITIES[0],
            alive=False,
            lover=4,
        ),
        2: Player(
            seat=2,
            role=Role.WITCH,
            camp=Camp.GOOD,
            is_human=True,
            has_heal=False,
            has_poison=False,
        ),
        3: Player(
            seat=3,
            role=Role.CUPID,
            camp=Camp.GOOD,
            is_human=False,
            model_name="gpt-b",
            personality=PERSONALITIES[1],
            lover=6,
        ),
        4: Player(
            seat=4,
            role=Role.SEER,
            camp=Camp.GOOD,
            is_human=True,
            seer_results={1: "狼人阵营"},
            lover=1,
        ),
        5: Player(
            seat=5,
            role=Role.BEAUTY,
            camp=Camp.WOLF,
            is_human=False,
            charm_target=7,
        ),
        6: Player(
            seat=6,
            role=Role.WILD_CHILD,
            camp=Camp.WOLF,
            is_human=False,
            idol=3,
            wild_child_awakened=True,
        ),
        7: Player(
            seat=7,
            role=Role.SCAPEGOAT,
            camp=Camp.GOOD,
            is_human=False,
            scapegoat_allow_voters=[2, 4],
        ),
    }
    engine.add_log("phase", "开始投票", meta={"round": 1})
    engine.add_phantom_action("预言家", 4, "check", 1, "有狼人", 1)
    return engine


class EngineSnapshotTests(unittest.TestCase):
    def test_snapshot_failure_is_explicitly_god_only(self):
        class FailingSnapshotRepo:
            def save_snapshot(self, *_args, **_kwargs):
                raise RuntimeError("disk unavailable")

        engine = _build_engine()
        engine.snapshot_repo = FailingSnapshotRepo()

        asyncio.run(engine._maybe_snapshot())

        failure = next(log for log in engine.logs if log["type"] == "snapshot_failure")
        self.assertFalse(failure["is_public"])
        self.assertEqual(failure["audience"], [{"type": "god"}])

    def test_snapshot_round_trip_restores_public_state(self):
        engine = _build_engine()
        engine.task_failed = True

        snapshot = engine.to_snapshot()
        restored = GameEngine.from_snapshot(snapshot, engine.config)

        self.assertNotIn("god_mode_password", snapshot)
        self.assertIsNone(restored.god_mode_password)
        self.assertEqual(restored.seat_secrets, {2: "SEAT02", 4: "SEAT04"})
        self.assertEqual(restored.human_action_phase_id, "vote:2:1:witch:7")
        self.assertEqual(restored.human_action_sequence, 7)
        self.assertEqual(restored.automatic_action_sequence, 11)
        self.assertEqual(restored.end_reason, "manual_termination")
        self.assertTrue(restored.task_failed)
        self.assertEqual(restored.to_snapshot(), engine.to_snapshot())
        self.assertEqual(restored.players[1].role, Role.WOLF_KING)
        self.assertEqual(restored.players[2].has_heal, False)
        self.assertEqual(restored.players[3].lover, 6)
        self.assertEqual(restored.players[4].seer_results, {1: "狼人阵营"})
        self.assertEqual(restored.players[5].charm_target, 7)
        self.assertTrue(restored.players[6].wild_child_awakened)
        self.assertEqual(restored.restricted_voters_next_day, {2, 4})


if __name__ == "__main__":
    unittest.main()
