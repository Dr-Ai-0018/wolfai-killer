import pathlib
import sys
import unittest
from datetime import UTC, datetime


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.recovery_admin import (
    abandon_recovery_candidates,
    list_recovery_candidates,
    normalize_game_ids,
)


class FakeRepo:
    def __init__(self):
        self.active = {
            "g1": {
                "game_id": "g1",
                "snapshot": {
                    "phase": "day",
                    "total_players": 5,
                    "day_count": 1,
                    "night_count": 1,
                    "paused": False,
                },
                "at": datetime(2026, 7, 13, 9, 15, tzinfo=UTC),
            }
        }
        self.abandoned = []

    def load_active_snapshots(self):
        return list(self.active.values())

    def abandon_recovery(self, game_id, reason):
        item = self.active.pop(game_id, None)
        if item is None:
            return None
        self.abandoned.append((game_id, reason))
        return {
            "game_id": game_id,
            "changed": True,
            "is_active": False,
            "phase": item["snapshot"]["phase"],
            "snapshot_at": "2026-07-13T09:15:00Z",
            "total_players": item["snapshot"]["total_players"],
            "recovery_abandoned_at": "2026-07-20T11:20:00Z",
            "recovery_abandoned_reason": reason,
        }


class RecoveryAdminTests(unittest.TestCase):
    def test_normalize_game_ids_requires_values_and_deduplicates(self):
        self.assertEqual(normalize_game_ids([" g1 ", "g1", "g2"]), ["g1", "g2"])
        with self.assertRaises(ValueError):
            normalize_game_ids(["", "  "])

    def test_list_candidates_exposes_only_recovery_summary(self):
        candidates = list_recovery_candidates(FakeRepo())

        self.assertEqual(candidates, [{
            "game_id": "g1",
            "phase": "day",
            "snapshot_at": "2026-07-13T09:15:00Z",
            "total_players": 5,
            "day_count": 1,
            "night_count": 1,
            "paused": False,
        }])

    def test_abandon_defaults_to_dry_run_then_applies_explicitly(self):
        repo = FakeRepo()

        dry_run = abandon_recovery_candidates(
            repo,
            game_ids=["g1", "missing"],
            reason="stale_snapshot",
        )
        applied = abandon_recovery_candidates(
            repo,
            game_ids=["g1", "missing"],
            reason="stale_snapshot",
            dry_run=False,
        )

        self.assertTrue(dry_run["dry_run"])
        self.assertEqual(dry_run["changed"], 0)
        self.assertEqual(dry_run["results"][0]["status"], "would_abandon")
        self.assertEqual(repo.abandoned, [("g1", "stale_snapshot")])
        self.assertFalse(applied["dry_run"])
        self.assertEqual(applied["changed"], 1)
        self.assertEqual(applied["results"][0]["status"], "abandoned")
        self.assertEqual(applied["results"][1]["status"], "not_recoverable")


if __name__ == "__main__":
    unittest.main()
