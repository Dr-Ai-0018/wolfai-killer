import pathlib
import sys
import unittest
from datetime import UTC, datetime


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.recovery_admin import (
    apply_recovery_action,
    abandon_recovery_candidates,
    build_recovery_dashboard,
    list_recovery_candidates,
    manage_recovery_batch,
    normalize_game_ids,
)
from app.domain.engine import GamePhase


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


class OnlineRecoveryAdminTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = datetime(2026, 7, 23, 10, 0, tzinfo=UTC)

        class Repo:
            def __init__(inner):
                inner.records = {
                    "paused-game": {
                        "game_id": "paused-game",
                        "snapshot": {
                            "game_id": "paused-game",
                            "phase": "day",
                            "total_players": 6,
                            "day_count": 1,
                            "night_count": 1,
                            "paused": True,
                        },
                        "at": datetime(2026, 7, 22, 10, 0, tzinfo=UTC),
                        "is_active": True,
                        "meta": {},
                    },
                    "abandoned-game": {
                        "game_id": "abandoned-game",
                        "snapshot": {
                            "game_id": "abandoned-game",
                            "phase": "vote",
                            "total_players": 5,
                            "paused": True,
                        },
                        "at": datetime(2026, 7, 21, 10, 0, tzinfo=UTC),
                        "is_active": False,
                        "meta": {
                            "recovery_abandoned_at": "2026-07-22T10:00:00Z",
                            "recovery_abandoned_reason": "old_test",
                        },
                    },
                }
                inner.audit = []

            def list_recovery_records(inner):
                return list(inner.records.values())

            def load_active_snapshots(inner):
                return [
                    {
                        "game_id": item["game_id"],
                        "snapshot": item["snapshot"],
                        "at": item["at"],
                    }
                    for item in inner.records.values()
                    if item["is_active"]
                ]

            def abandon_recovery(inner, game_id, reason):
                item = inner.records.get(game_id)
                if item is None:
                    return None
                changed = bool(item["is_active"])
                item["is_active"] = False
                item["meta"]["recovery_abandoned_at"] = "2026-07-23T10:00:00Z"
                item["meta"]["recovery_abandoned_reason"] = reason
                return {
                    "game_id": game_id,
                    "changed": changed,
                    "is_active": False,
                    "phase": item["snapshot"]["phase"],
                    "snapshot_at": "2026-07-22T10:00:00Z",
                    "total_players": item["snapshot"]["total_players"],
                    "recovery_abandoned_at": "2026-07-23T10:00:00Z",
                    "recovery_abandoned_reason": reason,
                }

            def record_recovery_admin_audit(inner, game_id, entry):
                safe = {**entry, "timestamp": "2026-07-23T10:00:00Z"}
                inner.audit.append((game_id, safe))
                return safe

        class Engine:
            game_id = "paused-game"
            phase = GamePhase.DAY
            paused = True

            def pause(inner):
                inner.paused = True

            def resume(inner):
                inner.paused = False

            async def _maybe_snapshot(inner):
                return None

        class Manager:
            def __init__(inner):
                inner.config = {
                    "recovery": {
                        "auto_resume": True,
                        "auto_resume_max_age_minutes": 30,
                        "max_auto_resume_games": 1,
                        "auto_resume_phases": ["day", "night", "vote"],
                    }
                }
                inner.games = {"paused-game": Engine()}
                inner.connections = {"paused-game": {}}
                inner.running = set()

            def has_running_task(inner, game_id):
                return game_id in inner.running

            def resume_engine(inner, engine):
                engine.resume()
                if engine.game_id in inner.running:
                    return False
                inner.running.add(engine.game_id)
                return True

            def start_engine(inner, engine):
                return False

            async def stop_engine_task(inner, game_id):
                return bool(inner.running.discard(game_id))

        self.repo = Repo()
        self.manager = Manager()

    def test_dashboard_classifies_paused_and_abandoned_without_private_snapshot(self):
        dashboard = build_recovery_dashboard(self.manager, self.repo, now=self.now)

        by_id = {item["game_id"]: item for item in dashboard["items"]}
        self.assertEqual(dashboard["summary"]["paused"], 1)
        self.assertEqual(dashboard["summary"]["abandoned"], 1)
        self.assertEqual(by_id["paused-game"]["recovery_reason"], "snapshot_already_paused")
        self.assertNotIn("players", by_id["paused-game"])
        self.assertNotIn("seat_secrets", by_id["paused-game"])

    async def test_single_resume_and_abandon_are_audited_and_remove_runtime_state(self):
        resumed = await apply_recovery_action(
            self.manager,
            self.repo,
            game_id="paused-game",
            action="resume",
            actor="admin",
            reason="continue_after_review",
        )
        abandoned = await apply_recovery_action(
            self.manager,
            self.repo,
            game_id="paused-game",
            action="abandon",
            actor="admin",
            reason="obsolete_test",
        )

        self.assertEqual(resumed["status"], "resumed")
        self.assertEqual(abandoned["status"], "abandoned")
        self.assertNotIn("paused-game", self.manager.games)
        self.assertNotIn("paused-game", self.manager.connections)
        self.assertFalse(self.repo.records["paused-game"]["is_active"])
        self.assertEqual([item[1]["action"] for item in self.repo.audit], ["resume", "abandon"])

    async def test_batch_apply_requires_matching_one_time_dry_run_token(self):
        with self.assertRaisesRegex(ValueError, "必须先 dry-run"):
            await manage_recovery_batch(
                self.manager,
                self.repo,
                game_ids=["paused-game"],
                action="resume",
                actor="admin",
                dry_run=False,
            )

        preview = await manage_recovery_batch(
            self.manager,
            self.repo,
            game_ids=["paused-game"],
            action="resume",
            actor="admin",
            reason="batch_reviewed",
            dry_run=True,
        )
        applied = await manage_recovery_batch(
            self.manager,
            self.repo,
            game_ids=["paused-game"],
            action="resume",
            actor="admin",
            reason="batch_reviewed",
            dry_run=False,
            preview_token=preview["preview_token"],
        )

        self.assertTrue(preview["dry_run"])
        self.assertFalse(applied["dry_run"])
        self.assertEqual(applied["changed"], 1)
        with self.assertRaisesRegex(ValueError, "无效或已过期"):
            await manage_recovery_batch(
                self.manager,
                self.repo,
                game_ids=["paused-game"],
                action="resume",
                actor="admin",
                reason="batch_reviewed",
                dry_run=False,
                preview_token=preview["preview_token"],
            )

    async def test_batch_token_rejects_state_change_after_preview(self):
        preview = await manage_recovery_batch(
            self.manager,
            self.repo,
            game_ids=["paused-game"],
            action="resume",
            actor="admin",
            reason="reviewed",
            dry_run=True,
        )
        self.manager.games["paused-game"].paused = False
        self.manager.running.add("paused-game")

        with self.assertRaisesRegex(ValueError, "状态已变化"):
            await manage_recovery_batch(
                self.manager,
                self.repo,
                game_ids=["paused-game"],
                action="resume",
                actor="admin",
                reason="reviewed",
                dry_run=False,
                preview_token=preview["preview_token"],
            )


if __name__ == "__main__":
    unittest.main()
