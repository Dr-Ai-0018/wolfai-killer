import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.catalog import Camp, Role
from app.domain.engine import GameEngine, Player
from app.domain.log_audience import (
    LogAudienceType,
    audience_scope,
    filter_logs_for_viewer,
    normalize_log_audience,
    normalize_log_entry,
    private_audience_with_god,
)


class LogAudienceTests(unittest.TestCase):
    def test_legacy_visibility_maps_private_logs_to_god_only(self):
        public = normalize_log_entry({"type": "phase", "is_public": True})
        private = normalize_log_entry({"type": "seer", "is_public": False, "seat": 2})

        self.assertEqual(public["audience"], [{"type": "public"}])
        self.assertEqual(private["audience"], [{"type": "god"}])
        self.assertFalse(private["is_public"])
        self.assertEqual(filter_logs_for_viewer([private], seat=2), [])
        self.assertEqual(len(filter_logs_for_viewer([private], is_god=True)), 1)

    def test_all_supported_audience_types_have_precise_viewers(self):
        logs = [
            {"type": "public", "audience": "public"},
            {"type": "seat", "audience": audience_scope("seat", [1])},
            {"type": "wolf", "audience": audience_scope("wolf_team", [2, 3])},
            {"type": "lovers", "audience": audience_scope("lovers", [1, 4])},
            {"type": "god", "audience": "god"},
            {"type": "afterlife", "audience": "afterlife"},
            {"type": "afterlife-4", "audience": audience_scope("afterlife", [4])},
        ]

        self.assertEqual([log["type"] for log in filter_logs_for_viewer(logs)], ["public"])
        self.assertEqual(
            [log["type"] for log in filter_logs_for_viewer(logs, seat=1)],
            ["public", "seat", "lovers"],
        )
        self.assertEqual(
            [log["type"] for log in filter_logs_for_viewer(logs, seat=2)],
            ["public", "wolf"],
        )
        self.assertEqual(
            [log["type"] for log in filter_logs_for_viewer(logs, seat=4, observer_dead_seats=[4])],
            ["public", "afterlife", "afterlife-4"],
        )
        self.assertEqual(len(filter_logs_for_viewer(logs, is_god=True)), len(logs))

    def test_scoped_audiences_require_explicit_seats_and_reject_unknown_types(self):
        for kind in (LogAudienceType.SEAT, LogAudienceType.WOLF_TEAM, LogAudienceType.LOVERS):
            with self.assertRaises(ValueError):
                audience_scope(kind)
        with self.assertRaises(ValueError):
            normalize_log_audience("unknown")
        self.assertEqual(
            private_audience_with_god("seat", [2]),
            [{"type": "seat", "seats": [2]}, {"type": "god"}],
        )
        with self.assertRaises(ValueError):
            private_audience_with_god("public")

    def test_engine_add_log_emits_canonical_fields_and_snapshot_migrates_legacy(self):
        engine = GameEngine(
            "audience-engine",
            {"api": {"base_url": "https://example.test", "api_key": "sk-test"}},
        )
        engine.players = {1: Player(1, Role.VILLAGER, Camp.GOOD, is_human=True)}
        entry = engine.add_log("private", "only seat one", audience=audience_scope("seat", [1]))

        self.assertEqual(entry["audience"], [{"type": "seat", "seats": [1]}])
        self.assertFalse(entry["is_public"])
        self.assertEqual(entry["visibility"], "private")

        snapshot = engine.to_snapshot()
        snapshot["logs"].append({"type": "legacy", "is_public": False, "content": "old"})
        restored = GameEngine.from_snapshot(snapshot, engine.config)
        self.assertEqual(restored.logs[-1]["audience"], [{"type": "god"}])


if __name__ == "__main__":
    unittest.main()
