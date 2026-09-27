import importlib.util
import os
import pathlib
import sys
import tempfile
import time
import unittest
from datetime import UTC, datetime

from fastapi.testclient import TestClient

import app.routers.admin as admin_router_module
import app.routers.ws as ws_router_module
import app.domain.cancellation as cancellation_module
from app.core.runtime import get_game_manager
from app.services.stats_facade import stats_manager


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

APP_PATH = ROOT / "app.py"
SPEC = importlib.util.spec_from_file_location("wolf_backend_app_smoke", APP_PATH)
APPFILE = importlib.util.module_from_spec(SPEC)
sys.modules["wolf_backend_app_smoke"] = APPFILE
assert SPEC.loader is not None
SPEC.loader.exec_module(APPFILE)
GAME_ENGINE_MODULE = sys.modules["app.domain.engine"]


class ApiSmokeTests(unittest.TestCase):
    def setUp(self):
        game_manager = get_game_manager()
        game_manager.games.clear()
        game_manager.connections.clear()
        self.client = TestClient(APPFILE.app)
        self.original_admin_password = os.environ.get("WEREWOLF_ADMIN_PASSWORD")
        self.original_jwt_secret = os.environ.get("WEREWOLF_JWT_SECRET")
        os.environ["WEREWOLF_ADMIN_PASSWORD"] = "admin-smoke-pass"
        os.environ["WEREWOLF_JWT_SECRET"] = "smoke-jwt-secret"

    def tearDown(self):
        self.client.close()
        if self.original_admin_password is None:
            os.environ.pop("WEREWOLF_ADMIN_PASSWORD", None)
        else:
            os.environ["WEREWOLF_ADMIN_PASSWORD"] = self.original_admin_password
        if self.original_jwt_secret is None:
            os.environ.pop("WEREWOLF_JWT_SECRET", None)
        else:
            os.environ["WEREWOLF_JWT_SECRET"] = self.original_jwt_secret

    def test_root_and_config_endpoints(self):
        root = self.client.get("/")
        self.assertEqual(root.status_code, 200)
        self.assertEqual(root.json()["name"], "月夜狼人杀接口")

        roles = self.client.get("/api/config/roles")
        self.assertEqual(roles.status_code, 200)
        self.assertIsInstance(roles.json(), list)
        self.assertTrue(len(roles.json()) > 0)

        personalities = self.client.get("/api/config/personalities")
        self.assertEqual(personalities.status_code, 200)
        self.assertIsInstance(personalities.json(), list)
        self.assertTrue(len(personalities.json()) > 0)

        models = self.client.get("/api/config/models")
        self.assertEqual(models.status_code, 200)
        self.assertIsInstance(models.json(), list)

    def test_rest_action_requires_seat_secret_and_validates_pending_contract(self):
        created = self.client.post(
            "/api/game/create",
            json={
                "human_seats": [1],
                "total_players": 5,
                "num_wolves": 1,
                "role_config": {
                    "WOLF": 1,
                    "SEER": 1,
                    "WITCH": 1,
                    "HUNTER": 1,
                    "VILLAGER": 1,
                },
            },
        )
        self.assertEqual(created.status_code, 200)
        game_id = created.json()["game_id"]
        seat_secret = created.json()["seat_secrets"]["1"]
        engine = get_game_manager().get_game(game_id)
        assert engine is not None
        engine.phase = GAME_ENGINE_MODULE.GamePhase.VOTE
        engine.waiting_for_human = 1
        engine.human_action_type = "vote"
        engine.human_action_options = {"candidates": [2, 3]}
        engine.human_action_phase_id = "vote:1:0:vote:1"
        engine.human_response = None
        engine.human_response_event.clear()

        request = {
            "actor_seat": 1,
            "action_type": "vote",
            "phase_id": engine.human_action_phase_id,
            "data": {"target": 2},
        }
        missing = self.client.post(f"/api/game/{game_id}/action", json=request)
        wrong_secret = self.client.post(
            f"/api/game/{game_id}/action",
            json=request,
            headers={"X-Seat-Secret": "WRONG1"},
        )
        self.assertEqual(missing.status_code, 401)
        self.assertEqual(wrong_secret.status_code, 403)

        wrong_type = self.client.post(
            f"/api/game/{game_id}/action",
            json={**request, "action_type": "wolf"},
            headers={"X-Seat-Secret": seat_secret},
        )
        missing_phase = self.client.post(
            f"/api/game/{game_id}/action",
            json={**request, "phase_id": None},
            headers={"X-Seat-Secret": seat_secret},
        )
        stale = self.client.post(
            f"/api/game/{game_id}/action",
            json={**request, "phase_id": "vote:old"},
            headers={"X-Seat-Secret": seat_secret},
        )
        invalid_target = self.client.post(
            f"/api/game/{game_id}/action",
            json={**request, "data": {"target": 5}},
            headers={"X-Seat-Secret": seat_secret},
        )
        accepted = self.client.post(
            f"/api/game/{game_id}/action",
            json=request,
            headers={"X-Seat-Secret": seat_secret},
        )

        self.assertEqual(wrong_type.json()["code"], "action_type_mismatch")
        self.assertEqual(missing_phase.json()["code"], "phase_id_required")
        self.assertEqual(stale.json()["code"], "stale_phase")
        self.assertEqual(invalid_target.json()["code"], "target_not_allowed")
        self.assertEqual(accepted.json(), {"success": True})
        self.assertEqual(engine.human_response, {"target": 2})

    def test_create_game_and_read_basic_views(self):
        payload = {
            "human_seats": [1],
            "total_players": 5,
            "num_wolves": 1,
            "role_config": {
                "WOLF": 1,
                "SEER": 1,
                "WITCH": 1,
                "HUNTER": 1,
                "VILLAGER": 1,
            },
            "random_models": False,
            "seat_model_map": {
                "1": "gpt-5.4-mini",
                "2": "gpt-5.4-mini",
                "3": "gpt-5.4-mini",
                "4": "gpt-5.4-mini",
                "5": "gpt-5.4-mini",
            },
            "god_mode": {"enabled": True, "password": "smoke-pass"},
        }

        created = self.client.post("/api/game/create", json=payload)
        self.assertEqual(created.status_code, 200)
        game_id = created.json()["game_id"]
        seat_secret = created.json()["seat_secrets"]["1"]

        status = self.client.get(f"/api/game/{game_id}/status")
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.json()["phase"], "waiting")

        players = self.client.get(f"/api/game/{game_id}/players")
        self.assertEqual(players.status_code, 200)
        self.assertEqual(len(players.json()), 5)

        player_view = self.client.get(f"/api/game/{game_id}/player/1")
        self.assertEqual(player_view.status_code, 401)
        player_view = self.client.get(
            f"/api/game/{game_id}/player/1",
            headers={"X-Seat-Secret": "wrong-seat-secret"},
        )
        self.assertEqual(player_view.status_code, 403)
        player_view = self.client.get(
            f"/api/game/{game_id}/player/1",
            headers={"X-Seat-Secret": seat_secret},
        )
        self.assertEqual(player_view.status_code, 200)
        self.assertEqual(player_view.json()["seat"], 1)
        self.assertIn("role", player_view.json())

        logs = self.client.get(f"/api/game/{game_id}/log?limit=20")
        self.assertEqual(logs.status_code, 200)
        self.assertIn("logs", logs.json())

        god_verify = self.client.post(
            f"/api/game/{game_id}/god-mode/verify",
            json={"password": "smoke-pass"},
        )
        self.assertEqual(god_verify.status_code, 200)
        self.assertTrue(god_verify.json()["success"])

        phantom_actions = self.client.get(f"/api/game/{game_id}/phantom-actions")
        self.assertEqual(phantom_actions.status_code, 200)

    def test_create_game_setup_tracks_total_players_for_runtime_scoring(self):
        payload = {
            "preset_id": "lovers_7p",
            "human_seats": [1],
            "random_models": False,
            "seat_model_map": {
                "1": "gpt-5.4-mini",
                "2": "gpt-5.4-mini",
                "3": "gpt-5.4-mini",
                "4": "gpt-5.4-mini",
                "5": "gpt-5.4-mini",
                "6": "gpt-5.4-mini",
                "7": "gpt-5.4-mini",
            },
            "god_mode": {"enabled": True, "password": "smoke-pass"},
        }

        created = self.client.post("/api/game/create", json=payload)
        self.assertEqual(created.status_code, 200)
        game_id = created.json()["game_id"]
        engine = get_game_manager().get_game(game_id)

        self.assertIsNotNone(engine)
        self.assertEqual(engine.total_players, 7)
        self.assertEqual(len(engine.players), 7)

    def test_stats_endpoints(self):
        overview = self.client.get("/api/stats/overview")
        self.assertEqual(overview.status_code, 200)
        self.assertIn("total_games", overview.json())

        detailed = self.client.get("/api/stats/detailed")
        self.assertEqual(detailed.status_code, 200)

        role_stats = self.client.get("/api/stats/roles")
        self.assertEqual(role_stats.status_code, 200)

        personality_stats = self.client.get("/api/stats/personalities")
        self.assertEqual(personality_stats.status_code, 200)

        model_stats = self.client.get("/api/stats/models")
        self.assertEqual(model_stats.status_code, 200)

        timeline = self.client.get("/api/stats/timeline?granularity=game&limit=5")
        self.assertEqual(timeline.status_code, 200)
        self.assertIsInstance(timeline.json(), list)

        distributions = self.client.get("/api/stats/distributions")
        self.assertEqual(distributions.status_code, 200)
        self.assertIn("duration_bucket_width_s", distributions.json())

        llm = self.client.get("/api/stats/llm")
        self.assertEqual(llm.status_code, 200)

        dashboard = self.client.get("/api/stats/dashboard")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn("timeline_recent", dashboard.json())

        history = self.client.get("/api/stats/history?page=1&per_page=5")
        self.assertEqual(history.status_code, 200)
        self.assertIn("games", history.json())

    def test_admin_auth_flow_config_and_fetch_models(self):
        check = self.client.get("/api/admin/check")
        self.assertEqual(check.status_code, 200)
        self.assertTrue(check.json()["configured"])

        wrong_login = self.client.post("/api/admin/login", json={"password": "wrong-pass"})
        self.assertEqual(wrong_login.status_code, 403)

        login = self.client.post("/api/admin/login", json={"password": "admin-smoke-pass"})
        self.assertEqual(login.status_code, 200)
        self.assertTrue(login.json()["success"])
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        verify = self.client.get("/api/admin/verify", headers=headers)
        self.assertEqual(verify.status_code, 200)
        self.assertTrue(verify.json()["valid"])

        admin_roles = self.client.get("/api/admin/roles", headers=headers)
        self.assertEqual(admin_roles.status_code, 200)
        self.assertEqual(len(admin_roles.json()), 20)

        config_before = self.client.get("/api/admin/config", headers=headers)
        self.assertEqual(config_before.status_code, 200)
        self.assertIn("model_ids", config_before.json())

        config_path = ROOT / "config.yaml"
        original_config = config_path.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_env = pathlib.Path(tmpdir) / ".env"
            temp_env.write_text("", encoding="utf-8")

            def fake_set_key(path, key, value):
                return str(temp_env), key, value

            APPFILE.app.dependency_overrides[admin_router_module.get_set_key] = lambda: fake_set_key
            try:
                update = self.client.post(
                    "/api/admin/config",
                    json={
                        "api_url": "https://example.com/v1",
                        "api_key": "sk-smoke",
                        "model_ids": ["gpt-5.4-mini", "gpt-5.2"],
                    },
                    headers=headers,
                )
                self.assertEqual(update.status_code, 200)
                self.assertTrue(update.json()["success"])
            finally:
                config_path.write_text(original_config, encoding="utf-8")
                APPFILE.app.dependency_overrides.pop(admin_router_module.get_set_key, None)
                get_game_manager().load_config()

        refresh = self.client.post("/api/admin/refresh", headers=headers)
        self.assertEqual(refresh.status_code, 200)
        self.assertTrue(refresh.json()["success"])
        refreshed_token = refresh.json()["access_token"]
        refreshed_headers = {"Authorization": f"Bearer {refreshed_token}"}

        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {"data": [{"id": "gpt-5.4-mini"}, {"id": "gpt-5.2"}]}

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def get(self, url, headers=None):
                return FakeResponse()

        original_async_client = admin_router_module.httpx.AsyncClient
        admin_router_module.httpx.AsyncClient = FakeAsyncClient
        try:
            fetched = self.client.post(
                "/api/admin/fetch-models",
                json={"api_url": "https://example.com", "api_key": "sk-fetch"},
                headers=refreshed_headers,
            )
            self.assertEqual(fetched.status_code, 200)
            self.assertTrue(fetched.json()["success"])
            self.assertEqual(fetched.json()["model_ids"], ["gpt-5.4-mini", "gpt-5.2"])
        finally:
            admin_router_module.httpx.AsyncClient = original_async_client

    def test_admin_stage1_telemetry_and_archives_endpoints(self):
        game_id = f"admin-stage1-{int(time.time() * 1000)}"
        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        stats_manager.record_game({
            "game_id": game_id,
            "start_time": "2026-07-04T00:00:00Z",
            "end_time": now,
            "duration": 120,
            "total_players": 2,
            "num_wolves": 1,
            "num_humans": 0,
            "winner_camp": "狼人阵营",
            "total_rounds": 2,
            "players": [
                {"seat": 1, "role": "狼人", "camp": "狼人阵营", "model_name": "m-admin", "personality_name": "冲锋"},
                {"seat": 2, "role": "村民", "camp": "好人阵营", "model_name": "m-admin", "personality_name": "谨慎"},
            ],
            "logs": [
                {"type": "llm_failure", "content": "admin timeout", "seat": 1, "is_public": False, "meta": {"model": "m-admin"}, "timestamp": now},
                {"type": "phase", "content": "第1夜：天黑请闭眼", "is_public": True, "timestamp": now},
            ],
            "public_logs": [{"type": "phase", "content": "第1夜：天黑请闭眼", "is_public": True, "timestamp": now}],
            "private_logs": [{"type": "llm_failure", "content": "admin timeout", "seat": 1, "is_public": False, "meta": {"model": "m-admin"}, "timestamp": now}],
        })

        unauth = self.client.get("/api/admin/stats/overview")
        self.assertEqual(unauth.status_code, 401)

        login = self.client.post("/api/admin/login", json={"password": "admin-smoke-pass"})
        self.assertEqual(login.status_code, 200)
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        overview = self.client.get("/api/admin/stats/overview", headers=headers)
        self.assertEqual(overview.status_code, 200)
        self.assertIn("total_games", overview.json())

        public_detail = self.client.get(f"/api/stats/game/{game_id}")
        self.assertEqual(public_detail.status_code, 200)
        self.assertNotIn("private_logs", public_detail.json())
        self.assertNotIn("raw_record_path", public_detail.json())
        admin_detail = self.client.get(f"/api/admin/stats/game/{game_id}", headers=headers)
        self.assertEqual(admin_detail.status_code, 200)
        self.assertEqual(admin_detail.json()["private_logs"][0]["type"], "llm_failure")

        llm_alias = self.client.get("/api/admin/stats/llm_stats", headers=headers)
        self.assertEqual(llm_alias.status_code, 200)
        self.assertIn("m-admin", llm_alias.json())

        health = self.client.get("/api/admin/telemetry/health", headers=headers)
        self.assertEqual(health.status_code, 200)
        self.assertTrue(health.json()["api_reachable"])
        self.assertIn("db_writable", health.json())
        self.assertIn("llm_runtime", health.json())
        self.assertIn("aggregates", health.json()["llm_runtime"])

        logs = self.client.get("/api/admin/telemetry/logs?log_type=llm_failure&search=timeout", headers=headers)
        self.assertEqual(logs.status_code, 200)
        self.assertTrue(any(log["game_id"] == game_id for log in logs.json()["logs"]))

        dashboard = self.client.get("/api/admin/archives/dashboard", headers=headers)
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn("updated_at", dashboard.json())

        exported = self.client.get(f"/api/admin/archives/{game_id}/export", headers=headers)
        self.assertEqual(exported.status_code, 200)
        updated_at = exported.json()["updated_at"]

        tagged = self.client.post(
            f"/api/admin/archives/{game_id}/tag",
            json={"tags": ["reviewed"], "if_updated_at": updated_at},
            headers=headers,
        )
        self.assertEqual(tagged.status_code, 200)
        self.assertEqual(tagged.json()["tags"], ["reviewed"])

        stale = self.client.post(
            f"/api/admin/archives/{game_id}/tag",
            json={"tags": ["stale"], "if_updated_at": updated_at},
            headers=headers,
        )
        self.assertEqual(stale.status_code, 409)

        cleanup = self.client.post(
            "/api/admin/archives/cleanup",
            json={"keep_last_n": 999999, "dry_run": True},
            headers=headers,
        )
        self.assertEqual(cleanup.status_code, 200)
        self.assertTrue(cleanup.json()["dry_run"])

        report_json = self.client.get("/api/admin/telemetry/export?format=json", headers=headers)
        self.assertEqual(report_json.status_code, 200)
        self.assertIn("rows", report_json.json())

        deleted = self.client.request(
            "DELETE",
            f"/api/admin/archives/{game_id}",
            json={"if_updated_at": tagged.json()["updated_at"]},
            headers=headers,
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.json()["deleted"]["game_id"], game_id)

        missing = self.client.get(f"/api/admin/archives/{game_id}/export", headers=headers)
        self.assertEqual(missing.status_code, 404)

    def test_websocket_connect_ping_and_action(self):
        payload = {
            "human_seats": [1, 2],
            "total_players": 5,
            "num_wolves": 1,
            "role_config": {
                "WOLF": 1,
                "SEER": 1,
                "WITCH": 1,
                "HUNTER": 1,
                "VILLAGER": 1,
            },
            "random_models": False,
            "seat_model_map": {
                "1": "gpt-5.4-mini",
                "2": "gpt-5.4-mini",
                "3": "gpt-5.4-mini",
                "4": "gpt-5.4-mini",
                "5": "gpt-5.4-mini",
            },
        }
        created = self.client.post("/api/game/create", json=payload)
        self.assertEqual(created.status_code, 200)
        game_id = created.json()["game_id"]
        seat_secret = created.json()["seat_secrets"]["1"]
        other_seat_secret = created.json()["seat_secrets"]["2"]
        engine = get_game_manager().get_game(game_id)
        assert engine is not None

        captured_actions = []

        def fake_submit_human_action(seat, data, **kwargs):
            captured_actions.append((seat, data))
            return True

        engine.waiting_for_human = 1
        engine.human_action_type = "speech"
        engine.human_action_options = {"candidates": [2, 3]}
        engine.human_action_phase_id = "day:1:0:speech:1"
        engine.submit_human_action = fake_submit_human_action

        public_status = self.client.get(f"/api/game/{game_id}/status").json()
        self.assertEqual(public_status["waiting_for_human"], 1)
        self.assertIsNone(public_status["human_action_type"])
        self.assertEqual(public_status["human_action_options"], {})
        self.assertIsNone(public_status["human_action_phase_id"])

        with self.client.websocket_connect(f"/ws/{game_id}/2") as other_websocket:
            other_websocket.send_json({"type": "authenticate", "seat_secret": other_seat_secret})
            other_connected = other_websocket.receive_json()
            other_state = other_connected["data"]["game_state"]
            self.assertEqual(other_state["waiting_for_human"], 1)
            self.assertIsNone(other_state["human_action_type"])
            self.assertEqual(other_state["human_action_options"], {})
            self.assertIsNone(other_state["human_action_phase_id"])

        with self.client.websocket_connect(f"/ws/{game_id}/2") as invalid_websocket:
            invalid_websocket.send_json({"type": "authenticate", "seat_secret": "WRONG1"})
            invalid_auth = invalid_websocket.receive_json()
            self.assertEqual(invalid_auth["event"], "error")
            self.assertEqual(invalid_auth["data"]["code"], "invalid_seat_secret")

        with self.client.websocket_connect(f"/ws/{game_id}/2") as missing_auth_websocket:
            missing_auth_websocket.send_json({"type": "ping"})
            missing_auth = missing_auth_websocket.receive_json()
            self.assertEqual(missing_auth["event"], "error")
            self.assertEqual(missing_auth["data"]["code"], "authentication_required")

        original_auth_timeout = ws_router_module.WS_AUTH_TIMEOUT_SECONDS
        ws_router_module.WS_AUTH_TIMEOUT_SECONDS = 0.01
        try:
            with self.client.websocket_connect(f"/ws/{game_id}/2") as timeout_websocket:
                timeout_auth = timeout_websocket.receive_json()
                self.assertEqual(timeout_auth["event"], "error")
                self.assertEqual(timeout_auth["data"]["code"], "authentication_required")
        finally:
            ws_router_module.WS_AUTH_TIMEOUT_SECONDS = original_auth_timeout

        # URL query 不再参与鉴权：即使值正确，缺少 authenticate 首帧仍必须拒绝。
        with self.client.websocket_connect(f"/ws/{game_id}/1?seat_secret={seat_secret}") as query_only_websocket:
            query_only_websocket.send_json({"type": "ping"})
            query_only_auth = query_only_websocket.receive_json()
            self.assertEqual(query_only_auth["event"], "error")
            self.assertEqual(query_only_auth["data"]["code"], "authentication_required")

        # query 值即使错误也应被完全忽略；只以首帧 authenticate 为准。
        with self.client.websocket_connect(f"/ws/{game_id}/1?seat_secret=WRONG1") as websocket:
            websocket.send_json({"type": "authenticate", "seat_secret": seat_secret})
            connected = websocket.receive_json()
            self.assertEqual(connected["event"], "connected")
            self.assertEqual(connected["data"]["seat"], 1)
            self.assertEqual(connected["data"]["game_state"]["waiting_for_human"], 1)
            self.assertEqual(connected["data"]["game_state"]["human_action_type"], "speech")
            self.assertEqual(connected["data"]["game_state"]["human_action_options"], {"candidates": [2, 3]})
            self.assertEqual(connected["data"]["game_state"]["human_action_phase_id"], "day:1:0:speech:1")

            websocket.send_json({"type": "ping"})
            pong = websocket.receive_json()
            self.assertEqual(pong["event"], "pong")

            websocket.send_json({
                "type": "action",
                "action_type": "speech",
                "phase_id": engine.human_action_phase_id,
                "data": {"content": "我是1号，先听发言。"},
            })
            received = websocket.receive_json()
            self.assertEqual(received["event"], "action_received")
            self.assertTrue(received["data"]["success"])

        self.assertEqual(captured_actions, [(1, {"content": "我是1号，先听发言。"})])

    def test_full_game_flow_reaches_end_and_records_history(self):
        payload = {
            "human_seats": [],
            "total_players": 4,
            "num_wolves": 1,
            "role_config": {
                "WOLF": 1,
                "SEER": 1,
                "VILLAGER": 2,
            },
            "random_models": False,
            "seat_model_map": {
                "1": "gpt-5.4-mini",
                "2": "gpt-5.4-mini",
                "3": "gpt-5.4-mini",
                "4": "gpt-5.4-mini",
            },
        }

        created = self.client.post("/api/game/create", json=payload)
        self.assertEqual(created.status_code, 200)
        game_id = created.json()["game_id"]
        engine = get_game_manager().get_game(game_id)
        assert engine is not None

        original_sleep = GAME_ENGINE_MODULE.asyncio.sleep
        original_cancellation_sleep = cancellation_module.asyncio.sleep
        original_wolf = engine.generate_ai_wolf_action
        original_seer = engine.generate_ai_seer_action
        original_speech = engine.generate_ai_speech
        original_last_words = engine.generate_ai_last_words
        original_vote = engine.generate_ai_vote

        async def fast_sleep(_seconds):
            return None

        async def fake_wolf_action(_wolves, candidates):
            non_wolves = [seat for seat in candidates if engine.players[seat].camp != GAME_ENGINE_MODULE.Camp.WOLF]
            seer_targets = [seat for seat in non_wolves if engine.players[seat].role == GAME_ENGINE_MODULE.Role.SEER]
            return seer_targets[0] if seer_targets else (non_wolves[0] if non_wolves else None)

        async def fake_seer_action(_seer, candidates):
            wolves = [seat for seat in candidates if engine.players[seat].camp == GAME_ENGINE_MODULE.Camp.WOLF]
            return wolves[0] if wolves else (candidates[0] if candidates else None)

        async def fake_speech(player):
            if player.role == GAME_ENGINE_MODULE.Role.SEER:
                wolf_seats = [seat for seat, result in player.seer_results.items() if result == "狼人"]
                if wolf_seats:
                    return f"我是{player.seat}号，身份是预言家，我昨晚查了{wolf_seats[0]}号是狼人，今天我会投这个位置。"
                return f"我是{player.seat}号，身份是预言家，我今天先听发言，但会优先找狼。"
            if player.camp == GAME_ENGINE_MODULE.Camp.WOLF:
                good_targets = [seat for seat, other in engine.players.items() if other.alive and seat != player.seat and other.camp != GAME_ENGINE_MODULE.Camp.WOLF]
                target = good_targets[0] if good_targets else 1
                return f"我是{player.seat}号，我目前更怀疑{target}号。"
            wolf_seats = [seat for seat, other in engine.players.items() if other.alive and other.camp == GAME_ENGINE_MODULE.Camp.WOLF]
            target = wolf_seats[0] if wolf_seats else 1
            return f"我是{player.seat}号，我这轮先站边投{target}号。"

        async def fake_vote(player, candidates, _current_votes):
            if player.camp == GAME_ENGINE_MODULE.Camp.WOLF:
                good_targets = [seat for seat in candidates if engine.players[seat].camp != GAME_ENGINE_MODULE.Camp.WOLF]
                return good_targets[0] if good_targets else candidates[0]
            wolf_targets = [seat for seat in candidates if engine.players[seat].camp == GAME_ENGINE_MODULE.Camp.WOLF]
            return wolf_targets[0] if wolf_targets else candidates[0]

        async def fake_last_words(player):
            return f"{player.seat}号已出局，请回看票型。"

        GAME_ENGINE_MODULE.asyncio.sleep = fast_sleep
        cancellation_module.asyncio.sleep = fast_sleep
        engine.generate_ai_wolf_action = fake_wolf_action
        engine.generate_ai_seer_action = fake_seer_action
        engine.generate_ai_speech = fake_speech
        engine.generate_ai_last_words = fake_last_words
        engine.generate_ai_vote = fake_vote

        try:
            started = self.client.post(f"/api/game/{game_id}/start")
            self.assertEqual(started.status_code, 200)
            self.assertTrue(started.json()["success"])

            deadline = time.time() + 5
            final_status = None
            while time.time() < deadline:
                status = self.client.get(f"/api/game/{game_id}/status")
                self.assertEqual(status.status_code, 200)
                final_status = status.json()
                if final_status["phase"] == "ended":
                    break
                time.sleep(0.05)

            assert final_status is not None
            self.assertEqual(final_status["phase"], "ended")
            self.assertEqual(final_status["winner"], "好人阵营")

            detail = self.client.get(f"/api/stats/game/{game_id}")
            self.assertEqual(detail.status_code, 200)
            detail_json = detail.json()
            self.assertEqual(detail_json["winner_camp"], "好人阵营")
            self.assertEqual(detail_json["game_id"], game_id)
            self.assertTrue(any(log["type"] == "end" for log in detail_json.get("public_logs", [])))
            self.assertNotIn("private_logs", detail_json)
            self.assertNotIn("phantom_actions", detail_json)
            self.assertNotIn("raw_record_path", detail_json)

            phantom = self.client.get(f"/api/game/{game_id}/phantom-actions")
            self.assertEqual(phantom.status_code, 200)
            self.assertTrue(phantom.json()["available"])
        finally:
            GAME_ENGINE_MODULE.asyncio.sleep = original_sleep
            cancellation_module.asyncio.sleep = original_cancellation_sleep
            engine.generate_ai_wolf_action = original_wolf
            engine.generate_ai_seer_action = original_seer
            engine.generate_ai_speech = original_speech
            engine.generate_ai_last_words = original_last_words
            engine.generate_ai_vote = original_vote


if __name__ == "__main__":
    unittest.main()
