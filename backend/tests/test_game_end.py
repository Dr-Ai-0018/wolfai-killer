import pathlib
import sys
import unittest
from datetime import datetime


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.catalog import Camp, Personality, Role
from app.domain.end import (
    END_REASON_MANUAL_TERMINATION,
    build_end_game_logs,
    build_game_record,
)
from app.domain.engine import Player
from app.domain.engine.controller import Controller


class GameEndHelpersTests(unittest.TestCase):
    def test_build_end_game_logs_reveals_sorted_roles(self):
        players = {
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            1: Player(seat=1, role=Role.SEER, camp=Camp.GOOD, is_human=True),
        }

        end_log, reveal_log = build_end_game_logs(players, "狼人阵营")

        self.assertEqual(end_log, {"type": "end", "content": "游戏结束！狼人阵营获胜！"})
        self.assertEqual(reveal_log, {"type": "reveal", "content": "身份揭晓：1号：预言家，2号：狼人"})

    def test_build_end_game_logs_handles_manual_termination(self):
        players = {
            1: Player(seat=1, role=Role.SEER, camp=Camp.GOOD, is_human=True),
        }

        end_log, _ = build_end_game_logs(
            players,
            None,
            END_REASON_MANUAL_TERMINATION,
        )

        self.assertEqual(end_log, {"type": "end", "content": "游戏已手动终止"})

    def test_build_game_record_splits_logs_and_summarizes_llm_usage(self):
        analyst = Personality(
            code="analyst",
            name="分析师",
            description="偏理性",
        )
        players = {
            1: Player(seat=1, role=Role.SEER, camp=Camp.GOOD, is_human=True, alive=False),
            2: Player(
                seat=2,
                role=Role.WOLF,
                camp=Camp.WOLF,
                is_human=False,
                model_name="gpt-5.4",
                personality=analyst,
            ),
        }
        logs = [
            {"type": "phase", "is_public": True, "content": "开始白天"},
            {"type": "llm_trace", "is_public": False, "meta": {"input_tokens": 11, "cached_tokens": 3, "output_tokens": 7}},
            {"type": "llm_trace", "is_public": False, "meta": {"input_tokens": 5, "cached_tokens": 0, "output_tokens": 2}},
        ]

        record = build_game_record(
            game_id="g-1",
            start_time=datetime(2026, 5, 27, 10, 0, 0),
            end_time=datetime(2026, 5, 27, 10, 2, 5),
            players=players,
            winner="狼人阵营",
            end_reason="completed",
            day_count=2,
            night_count=2,
            logs=logs,
            day_summary={"vote_counts": {2: 1}},
            phantom_actions=[{"seat": 3, "role": "预言家"}],
        )

        self.assertEqual(record["duration"], 125)
        self.assertEqual(record["num_wolves"], 1)
        self.assertEqual(record["num_humans"], 1)
        self.assertEqual(record["total_rounds"], 2)
        self.assertEqual(record["end_reason"], "completed")
        self.assertEqual(len(record["public_logs"]), 1)
        self.assertEqual(len(record["private_logs"]), 2)
        self.assertEqual(record["logs"], record["public_logs"])
        self.assertEqual(record["log_counts"], {"phase": 1, "llm_trace": 2})
        self.assertEqual(
            record["llm_usage_summary"],
            {"request_count": 2, "input_tokens": 16, "cached_tokens": 3, "output_tokens": 9},
        )
        self.assertEqual(record["players"][1]["personality_name"], "分析师")
        self.assertEqual(record["takeover_log"], [])

    def test_manual_termination_record_has_no_winner(self):
        record = build_game_record(
            game_id="manual-stop",
            start_time=None,
            end_time=datetime(2026, 5, 27, 10, 2, 5),
            players={},
            winner=None,
            end_reason=END_REASON_MANUAL_TERMINATION,
            day_count=0,
            logs=[],
            day_summary={},
            phantom_actions=[],
        )

        self.assertIsNone(record["winner_camp"])
        self.assertEqual(record["end_reason"], "manual_termination")

    def test_original_human_remains_human_in_archive_after_death(self):
        player = Player(seat=7, role=Role.CUPID, camp=Camp.GOOD, is_human=True, alive=False)
        player.controller = Controller.OBSERVER_DEAD
        record = build_game_record(
            game_id="dead-human",
            start_time=None,
            end_time=datetime(2026, 5, 27, 10, 2, 5),
            players={7: player},
            winner="好人阵营",
            day_count=1,
            logs=[],
            day_summary={},
            phantom_actions=[],
        )
        self.assertEqual(record["num_humans"], 1)
        self.assertTrue(record["players"][0]["is_human"])


if __name__ == "__main__":
    unittest.main()
