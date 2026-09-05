"""Internal failure producers and their real REST/WebSocket delivery boundaries."""

import asyncio
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.runtime import get_game_manager
from app.domain.action_pipeline import ActionSource, GameAction, validate_action_with_audit
from app.domain.catalog import Camp, Role
from app.domain.engine import GameEngine, Player
from app.routers.game import router as game_router
from app.routers.ws import router as ws_router
from app.services.game_manager import GameManager
from app.services.llm_client import Endpoint, LLMHttpError
from app.services.task_runner import spawn_engine_task, submit


MARKERS = (
    "synthetic-secret-marker",
    "private-prompt-marker",
    "https://private.test/v1",
    "upstream-body-marker",
)
SENSITIVE_ERROR = " | ".join(MARKERS)


class FailingSnapshotRepo:
    def save_snapshot(self, *_args, **_kwargs):
        raise RuntimeError(SENSITIVE_ERROR)


class InternalLogPrivacyTests(unittest.TestCase):
    def setUp(self):
        self.engine = GameEngine(
            "internal-privacy-test",
            {"api": {"base_url": "https://example.test/v1", "api_key": "sk-test"}},
            god_mode_password="test-god-password",
        )
        self.engine.players = {
            seat: Player(seat, Role.VILLAGER, Camp.GOOD, is_human=True, model_name="test-model")
            for seat in (1, 2)
        }
        self.engine.players[2].alive = False
        self.engine.observer_dead_seats.add(2)
        self.engine.seat_secrets = {1: "test-seat-one", 2: "test-seat-two"}
        self.engine.add_log("phase", "public control message")

        # Use production manager connection/broadcast methods without loading
        # runtime configuration, archives or active games from disk.
        self.manager = GameManager.__new__(GameManager)
        self.manager.games = {self.engine.game_id: self.engine}
        self.manager.connections = {}
        self.engine.set_broadcast(
            lambda event, data, to_seat=None: self.manager.broadcast_to_game(
                self.engine.game_id, event, data, to_seat
            )
        )
        self.app = FastAPI()
        self.app.include_router(game_router)
        self.app.include_router(ws_router)
        self.app.dependency_overrides[get_game_manager] = lambda: self.manager

        @self.app.post("/_test/fail-task")
        async def fail_task():
            async def failure():
                raise RuntimeError(SENSITIVE_ERROR)

            task = spawn_engine_task(failure(), self.engine, label="privacy-test")
            try:
                await task
            except RuntimeError:
                pass
            await asyncio.sleep(0)
            return {"ok": True}

        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)

    def assert_safe(self, value):
        serialized = json.dumps(value, ensure_ascii=False, default=str)
        for marker in MARKERS:
            self.assertNotIn(marker, serialized)

    def seed_internal_logs(self):
        engine = self.engine
        engine.snapshot_repo = FailingSnapshotRepo()
        asyncio.run(engine._maybe_snapshot())
        engine.llm_client.complete_with_retry = AsyncMock(
            side_effect=LLMHttpError(503, SENSITIVE_ERROR)
        )
        asyncio.run(engine.call_llm(engine.players[1], [{"role": "user", "content": "test"}]))
        engine.llm_client._log_endpoint_failure(
            Endpoint("primary", "Primary", "https://example.test/v1", "sk-test"),
            Endpoint("backup", "Backup", "https://backup.test/v1", "sk-test"),
            "test-model", "generic", LLMHttpError(503, SENSITIVE_ERROR),
        )
        action = GameAction(
            actor_seat=99, action_type="vote", phase_id="test-phase",
            source=ActionSource.AI, payload={"content": SENSITIVE_ERROR},
        )
        validate_action_with_audit(engine, action)

    def test_failure_producers_drop_raw_errors_and_keep_audit_fields(self):
        self.seed_internal_logs()
        logs = self.engine.logs[1:]
        self.assertEqual({log["type"] for log in logs}, {
            "snapshot_failure", "llm_failure", "llm_trace", "action_rejected",
        })
        for log in logs:
            self.assertEqual(log["audience"], [{"type": "god"}])
            self.assertFalse(log["is_public"])
        self.assert_safe(logs)
        failure = next(log for log in logs if log["type"] == "llm_failure")
        self.assertEqual(failure["meta"]["error_type"], "LLMHttpError")
        self.assertEqual(failure["meta"]["status_code"], 503)
        self.assert_safe(self.engine.to_snapshot()["logs"])

    def test_rest_log_and_player_views_hide_internal_logs_from_non_god_viewers(self):
        self.seed_internal_logs()
        base = f"/api/game/{self.engine.game_id}"
        for path, headers in (
            ("/log", {}), ("/status", {}),
            ("/player/1", {"X-Seat-Secret": "test-seat-one"}),
            ("/player/2", {"X-Seat-Secret": "test-seat-two"}),
        ):
            with self.subTest(path=path):
                response = self.client.get(base + path, headers=headers)
                self.assertEqual(response.status_code, 200)
                self.assert_safe(response.json())
                for kind in ("snapshot_failure", "llm_failure", "llm_trace", "action_rejected"):
                    self.assertNotIn(kind, response.text)
        self.assertEqual(self.client.get(base + "/player/1").status_code, 401)
        self.assertEqual(self.client.get(base + "/god-mode/logs").status_code, 403)
        god = self.client.get(base + "/god-mode/logs", headers={"X-God-Password": "test-god-password"})
        self.assertEqual(god.status_code, 200)
        self.assertEqual(god.json()["total"], 5)
        self.assert_safe(god.json())

    def test_websocket_connected_and_task_error_never_send_exception_body(self):
        self.seed_internal_logs()
        with self.client as client:
            for seat, secret in self.engine.seat_secrets.items():
                with self.subTest(seat=seat), client.websocket_connect(f"/ws/{self.engine.game_id}/{seat}") as ws:
                    ws.send_json({"type": "authenticate", "seat_secret": secret})
                    connected = ws.receive_json()
                    self.assertEqual(connected["event"], "connected")
                    self.assert_safe(connected)
                    self.assertNotIn("llm_failure", json.dumps(connected))
                    with self.assertLogs("app.services.task_runner", level="ERROR") as captured:
                        self.assertEqual(client.post("/_test/fail-task").status_code, 200)
                        event = ws.receive_json()
                    self.assertEqual(event["event"], "task_error")
                    self.assertEqual(event["data"]["error_type"], "RuntimeError")
                    self.assert_safe(event)
                    self.assert_safe(captured.output)
        task_logs = [log for log in self.engine.logs if log["type"] == "task_failure"]
        self.assertEqual(len(task_logs), 2)
        self.assert_safe(task_logs)
        self.assertTrue(all(log["audience"] == [{"type": "god"}] for log in task_logs))

    def test_legacy_callbacks_keep_private_flag_and_safe_failover_details(self):
        calls = []

        def legacy(log_type, content, seat=None, is_public=True, meta=None):
            calls.append({"type": log_type, "content": content, "is_public": is_public, "meta": meta})

        self.engine.add_log = legacy
        validate_action_with_audit(self.engine, GameAction(
            actor_seat=99, action_type="vote", phase_id="test-phase",
            source=ActionSource.AI, payload={"content": SENSITIVE_ERROR},
        ))
        self.engine.llm_client._add_log = legacy
        self.engine.llm_client._log_endpoint_failure(
            Endpoint("primary", "Primary", "https://example.test/v1", "sk-test"),
            Endpoint("backup", "Backup", "https://backup.test/v1", "sk-test"),
            "test-model", "generic", LLMHttpError(503, SENSITIVE_ERROR),
        )
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(not call["is_public"] for call in calls))
        self.assert_safe(calls)

    def test_generic_task_logger_does_not_dump_exception_body(self):
        async def run():
            async def failure():
                raise RuntimeError(SENSITIVE_ERROR)

            task = submit("privacy-test", failure())
            try:
                await task
            except RuntimeError:
                pass
            await asyncio.sleep(0)

        with self.assertLogs("app.services.task_runner", level="ERROR") as captured:
            asyncio.run(run())
        self.assertIn("RuntimeError", captured.output[0])
        self.assert_safe(captured.output)
