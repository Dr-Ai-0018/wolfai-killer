import os
import pathlib
import sys
import unittest
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.routers.admin as admin_module
from app.core.runtime import get_game_manager
from app.domain.engine import GamePhase


class FakeRepo:
    def __init__(self):
        self.record = {
            "game_id": "route-game",
            "snapshot": {
                "game_id": "route-game",
                "phase": "day",
                "total_players": 6,
                "day_count": 1,
                "night_count": 1,
                "paused": True,
            },
            "at": datetime(2026, 7, 23, 9, 0, tzinfo=UTC),
            "is_active": True,
            "meta": {},
        }

    def list_recovery_records(self):
        return [self.record]

    def load_active_snapshots(self):
        if not self.record["is_active"]:
            return []
        return [{
            "game_id": self.record["game_id"],
            "snapshot": self.record["snapshot"],
            "at": self.record["at"],
        }]

    def save_snapshot(self, game_id, snapshot, at):
        self.record["snapshot"] = snapshot
        self.record["at"] = at
        self.record["is_active"] = snapshot.get("phase") != "ended"

    def abandon_recovery(self, game_id, reason):
        if game_id != self.record["game_id"]:
            return None
        changed = self.record["is_active"]
        self.record["is_active"] = False
        self.record["meta"]["recovery_abandoned_at"] = "2026-07-23T10:00:00Z"
        self.record["meta"]["recovery_abandoned_reason"] = reason
        return {
            "game_id": game_id,
            "changed": changed,
            "is_active": False,
            "phase": self.record["snapshot"]["phase"],
            "snapshot_at": "2026-07-23T09:00:00Z",
            "total_players": 6,
            "recovery_abandoned_at": "2026-07-23T10:00:00Z",
            "recovery_abandoned_reason": reason,
        }

    def record_recovery_admin_audit(self, game_id, entry):
        audit = {**entry, "timestamp": "2026-07-23T10:00:00Z"}
        self.record["meta"].setdefault("recovery_admin_audit", []).append(audit)
        return audit


class FakeEngine:
    game_id = "route-game"
    phase = GamePhase.DAY
    paused = True

    def __init__(self, repo):
        self.snapshot_repo = repo

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False

    def to_snapshot(self):
        return {
            "game_id": self.game_id,
            "phase": self.phase.value,
            "total_players": 6,
            "day_count": 1,
            "night_count": 1,
            "paused": self.paused,
        }

    async def _maybe_snapshot(self):
        self.snapshot_repo.save_snapshot(self.game_id, self.to_snapshot(), datetime.now(UTC))


class FakeManager:
    def __init__(self, repo):
        self.config = {"recovery": {"auto_resume": True}}
        self.games = {"route-game": FakeEngine(repo)}
        self.connections = {"route-game": {}}
        self.running = set()

    def has_running_task(self, game_id):
        return game_id in self.running

    def resume_engine(self, engine):
        engine.resume()
        if engine.game_id in self.running:
            return False
        self.running.add(engine.game_id)
        return True

    def start_engine(self, engine):
        return False

    async def stop_engine_task(self, game_id):
        was_running = game_id in self.running
        self.running.discard(game_id)
        return was_running


class RecoveryAdminRouteTests(unittest.TestCase):
    def setUp(self):
        self.original_password = os.environ.get("WEREWOLF_ADMIN_PASSWORD")
        self.original_secret = os.environ.get("WEREWOLF_JWT_SECRET")
        os.environ["WEREWOLF_ADMIN_PASSWORD"] = "recovery-admin-pass"
        os.environ["WEREWOLF_JWT_SECRET"] = "recovery-admin-secret"

        self.repo = FakeRepo()
        self.manager = FakeManager(self.repo)
        self.original_repo = admin_module.stats_manager.repo
        admin_module.stats_manager.repo = self.repo

        app = FastAPI()
        app.include_router(admin_module.router)
        app.dependency_overrides[get_game_manager] = lambda: self.manager
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        admin_module.stats_manager.repo = self.original_repo
        if self.original_password is None:
            os.environ.pop("WEREWOLF_ADMIN_PASSWORD", None)
        else:
            os.environ["WEREWOLF_ADMIN_PASSWORD"] = self.original_password
        if self.original_secret is None:
            os.environ.pop("WEREWOLF_JWT_SECRET", None)
        else:
            os.environ["WEREWOLF_JWT_SECRET"] = self.original_secret

    def _headers(self):
        login = self.client.post("/api/admin/login", json={"password": "recovery-admin-pass"})
        self.assertEqual(login.status_code, 200)
        return {"Authorization": f"Bearer {login.json()['access_token']}"}

    def test_recovery_routes_require_admin_and_support_preview_apply(self):
        unauthorized = self.client.get("/api/admin/recovery")
        self.assertEqual(unauthorized.status_code, 401)

        headers = self._headers()
        dashboard = self.client.get("/api/admin/recovery", headers=headers)
        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(dashboard.json()["summary"]["paused"], 1)

        missing_preview = self.client.post(
            "/api/admin/recovery/batch",
            headers=headers,
            json={
                "action": "resume",
                "game_ids": ["route-game"],
                "reason": "route-test",
                "dry_run": False,
            },
        )
        self.assertEqual(missing_preview.status_code, 409)

        preview = self.client.post(
            "/api/admin/recovery/batch",
            headers=headers,
            json={
                "action": "resume",
                "game_ids": ["route-game"],
                "reason": "route-test",
                "dry_run": True,
            },
        )
        self.assertEqual(preview.status_code, 200)
        applied = self.client.post(
            "/api/admin/recovery/batch",
            headers=headers,
            json={
                "action": "resume",
                "game_ids": ["route-game"],
                "reason": "route-test",
                "dry_run": False,
                "preview_token": preview.json()["preview_token"],
            },
        )
        self.assertEqual(applied.status_code, 200)
        self.assertEqual(applied.json()["changed"], 1)
        self.assertEqual(self.repo.record["meta"]["recovery_admin_audit"][-1]["action"], "resume")

        abandoned = self.client.post(
            "/api/admin/recovery/route-game/abandon",
            headers=headers,
            json={"reason": "obsolete-route-test"},
        )
        self.assertEqual(abandoned.status_code, 200)
        self.assertNotIn("route-game", self.manager.games)
        self.assertFalse(self.repo.record["is_active"])


if __name__ == "__main__":
    unittest.main()
