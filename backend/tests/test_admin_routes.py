import pathlib
import sys
import unittest
import asyncio
import json
import tempfile
import yaml

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.routers.admin import (
    build_admin_config_updated_response,
    build_fetch_models_error_response,
    build_fetch_models_success_response,
    build_god_mode_verify_response,
    create_admin_role,
    delete_gateway_model,
    delete_admin_temper,
    delete_admin_rule_preset,
    discover_gateway_models,
    get_admin_tactic_variables,
    get_admin_tactics,
    get_admin_roles,
    get_admin_rules,
    preview_admin_tactic,
    preview_admin_temper,
    probe_gateway_endpoint,
    update_gateway_model_channels,
    update_gateway_model_catalog,
    update_admin_rules,
    update_admin_role_prompt,
)
from app.schemas.requests import (
    GatewayDiscoveryRequest,
    GatewayModelChannelsUpdate,
    GatewayModelCatalogUpdate,
    RoleCreateRequest,
    RolePromptUpdateRequest,
    RulesUpdateRequest,
    TacticPreviewRequest,
    TemperPreviewRequest,
)
from app.services.llm_registry import ensure_llm_registry
from app.services.llm_client import LLMHttpError


class AdminRoutesTests(unittest.TestCase):
    def test_gateway_soft_delete_and_restore_persist_as_unpublished(self):
        admin_module = __import__("app.routers.admin", fromlist=["get_gateway_paths"])

        class FakeGameManager:
            config = {
                "models": ["m1"],
                "api": {
                    "primary": {"base_url": "https://primary.example/v1", "api_key": "sk-test"},
                    "fallbacks": [],
                },
            }

        manager = FakeGameManager()
        version = ensure_llm_registry(manager.config)["updated_at"]
        with tempfile.TemporaryDirectory() as tmp:
            config_path = pathlib.Path(tmp) / "config.yaml"
            config_path.write_text("{}\n", encoding="utf-8")
            original_paths = admin_module.get_gateway_paths
            admin_module.get_gateway_paths = lambda: (str(pathlib.Path(tmp) / ".env"), str(config_path))
            try:
                deleted = asyncio.run(delete_gateway_model(
                    "m1", version, {}, manager, list,
                ))
                restored = asyncio.run(update_gateway_model_catalog(
                    GatewayModelCatalogUpdate(
                        models=[{"id": "m1", "deleted": False, "enabled": False}],
                        if_updated_at=deleted["model_catalog"]["updated_at"],
                    ),
                    {}, manager, list,
                ))
                persisted = yaml.safe_load(config_path.read_text(encoding="utf-8"))
            finally:
                admin_module.get_gateway_paths = original_paths

        self.assertTrue(deleted["model_catalog"]["entries"][0]["deleted"])
        self.assertFalse(restored["model_catalog"]["entries"][0]["deleted"])
        self.assertFalse(restored["model_catalog"]["entries"][0]["published"])
        self.assertEqual(restored["model_catalog"]["entries"][0]["endpoint_ids"], [])
        self.assertEqual(persisted["models"], [])

    def test_build_admin_config_updated_response(self):
        self.assertEqual(build_admin_config_updated_response(), {"success": True, "message": "配置已更新"})

    def test_build_fetch_models_success_response(self):
        payload = build_fetch_models_success_response(["gpt-5.4-mini", "gpt-5.2"])

        self.assertTrue(payload["success"])
        self.assertEqual(payload["models"], ["gpt-5.4-mini", "gpt-5.2"])
        self.assertEqual(payload["model_ids"], ["gpt-5.4-mini", "gpt-5.2"])
        self.assertEqual(payload["total"], 2)

    def test_build_fetch_models_error_response_for_value_error(self):
        payload = build_fetch_models_error_response(ValueError("bad config"))

        self.assertEqual(payload, {"success": False, "message": "bad config"})

    def test_build_fetch_models_error_response_for_http_status_error(self):
        request = httpx.Request("GET", "https://example.com/v1/models")
        response = httpx.Response(status_code=401, request=request, text="unauthorized-body")
        error = httpx.HTTPStatusError("boom", request=request, response=response)

        payload = build_fetch_models_error_response(error)

        self.assertEqual(payload, {"success": False, "message": "HTTP 401: 上游认证失败"})
        self.assertNotIn("unauthorized-body", payload["message"])

    def test_build_god_mode_verify_response(self):
        self.assertEqual(
            build_god_mode_verify_response("pass", None),
            {"success": False, "message": "本局游戏未启用上帝模式"},
        )
        self.assertEqual(
            build_god_mode_verify_response("pass", "pass"),
            {"success": True, "message": "验证成功"},
        )
        self.assertEqual(
            build_god_mode_verify_response("wrong", "pass"),
            {"success": False, "message": "密码错误"},
        )

    def test_admin_roles_list_endpoint_uses_catalog_service(self):
        admin_module = __import__("app.routers.admin", fromlist=["catalog_admin"])
        original = admin_module.catalog_admin.list_roles_with_prompt_overview
        admin_module.catalog_admin.list_roles_with_prompt_overview = lambda: [{"code": "WOLF"}]
        try:
            payload = asyncio.run(get_admin_roles({}))
        finally:
            admin_module.catalog_admin.list_roles_with_prompt_overview = original

        self.assertEqual(payload, [{"code": "WOLF"}])

    def test_admin_role_create_endpoint_uses_catalog_service(self):
        admin_module = __import__("app.routers.admin", fromlist=["catalog_admin"])
        original = admin_module.catalog_admin.create_role
        captured = {}

        def fake_create_role(data):
            captured.update(data)
            return {"code": data["code"], "active": True}

        admin_module.catalog_admin.create_role = fake_create_role
        try:
            payload = asyncio.run(create_admin_role(RoleCreateRequest(code="CUSTOM", name="自定义"), {}))
        finally:
            admin_module.catalog_admin.create_role = original

        self.assertEqual(captured["code"], "CUSTOM")
        self.assertEqual(payload, {"code": "CUSTOM", "active": True})

    def test_admin_role_prompt_endpoint_uses_catalog_service(self):
        admin_module = __import__("app.routers.admin", fromlist=["catalog_admin"])
        original = admin_module.catalog_admin.update_role_prompt
        captured = {}

        def fake_update_role_prompt(code, prompt_template, if_updated_at):
            captured["code"] = code
            captured["prompt_template"] = prompt_template
            captured["if_updated_at"] = if_updated_at
            return {"code": code, "prompt_template": prompt_template}

        admin_module.catalog_admin.update_role_prompt = fake_update_role_prompt
        try:
            payload = asyncio.run(update_admin_role_prompt(
                "WOLF",
                RolePromptUpdateRequest(prompt_template="占位 prompt", if_updated_at="v1"),
                {},
            ))
        finally:
            admin_module.catalog_admin.update_role_prompt = original

        self.assertEqual(captured, {"code": "WOLF", "prompt_template": "占位 prompt", "if_updated_at": "v1"})
        self.assertEqual(payload, {"code": "WOLF", "prompt_template": "占位 prompt"})

    def test_admin_temper_delete_endpoint_uses_soft_delete(self):
        admin_module = __import__("app.routers.admin", fromlist=["catalog_admin"])
        original = admin_module.catalog_admin.soft_delete_temper
        admin_module.catalog_admin.soft_delete_temper = lambda code, version: {"code": code, "active": False, "version": version}
        try:
            payload = asyncio.run(delete_admin_temper("calm", "v1", {}))
        finally:
            admin_module.catalog_admin.soft_delete_temper = original

        self.assertEqual(payload, {"code": "calm", "active": False, "version": "v1"})

    def test_temper_delete_http_requires_version_even_when_empty(self):
        admin_module = __import__("app.routers.admin", fromlist=["router"])
        app = FastAPI()
        app.include_router(admin_module.router)
        app.dependency_overrides[admin_module.get_current_admin] = lambda: {}
        original = admin_module.catalog_admin.soft_delete_temper
        versions = []

        def fake_delete(code, version):
            versions.append(version)
            return {"code": code, "active": False}

        admin_module.catalog_admin.soft_delete_temper = fake_delete
        try:
            client = TestClient(app)
            missing = client.delete("/api/admin/tempers/calm")
            legacy = client.delete("/api/admin/tempers/calm?if_updated_at=")
        finally:
            admin_module.catalog_admin.soft_delete_temper = original

        self.assertEqual(missing.status_code, 422)
        self.assertEqual(legacy.status_code, 200)
        self.assertEqual(versions, [""])

    def test_catalog_delete_http_rejects_stale_version_without_writing(self):
        admin_module = __import__("app.routers.admin", fromlist=["router"])
        catalog_admin = admin_module.catalog_admin
        prompt_repo = admin_module.prompt_repo
        app = FastAPI()
        app.include_router(admin_module.router)
        app.dependency_overrides[admin_module.get_current_admin] = lambda: {}

        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            fixtures = (
                ("roles", "ROLES_PATH", "roles.json", "roles", "VILLAGER", "/api/admin/roles/VILLAGER", catalog_admin),
                ("tempers", "PERSONALITIES_PATH", "personalities.json", "personalities", "calm", "/api/admin/tempers/calm", catalog_admin),
                ("tactics", "PROMPT_TEMPLATES_PATH", "prompt_templates.json", "templates", "sample.one", "/api/admin/tactics/sample.one", prompt_repo),
            )
            originals = [(owner, attr, getattr(owner, attr)) for _, attr, _, _, _, _, owner in fixtures]
            original_cache = prompt_repo._CACHE
            try:
                for name, attr, filename, key, item_id, _, owner in fixtures:
                    path = base / filename
                    item = {"updated_at": "old", "active": True}
                    item["id" if name == "tactics" else "code"] = item_id
                    if name == "tactics":
                        item.update({"phase": "day", "role_code": "", "system_template": "", "user_template": ""})
                    else:
                        item["name"] = item_id
                    path.write_text(json.dumps({key: [item]}, ensure_ascii=False), encoding="utf-8")
                    setattr(owner, attr, path)
                prompt_repo._CACHE = None

                catalog_admin.update_role("VILLAGER", {"name": "新版"}, "old")
                catalog_admin.update_temper("calm", {"name": "新版"}, "old")
                prompt_repo.update_template("sample.one", {"user_template": "新版"}, "old")
                client = TestClient(app)
                for name, attr, _, key, _, url, owner in fixtures:
                    with self.subTest(catalog=name):
                        path = getattr(owner, attr)
                        before = path.read_bytes()
                        response = client.delete(url, params={"if_updated_at": "old"})
                        self.assertEqual(response.status_code, 409)
                        self.assertEqual(path.read_bytes(), before)
                        self.assertTrue(json.loads(before.decode("utf-8"))[key][0]["active"])
            finally:
                for owner, attr, original in originals:
                    setattr(owner, attr, original)
                prompt_repo._CACHE = original_cache

    def test_admin_temper_preview_returns_sanitized_upstream_error(self):
        admin_module = __import__("app.routers.admin", fromlist=["catalog_admin"])
        original = admin_module.catalog_admin.preview_temper_with_role

        async def fail_preview(*args):
            raise LLMHttpError(404, "private upstream response")

        admin_module.catalog_admin.preview_temper_with_role = fail_preview
        try:
            manager = type("FakeManager", (), {"config": {}})()
            with self.assertRaises(HTTPException) as cm:
                asyncio.run(preview_admin_temper(
                    "calm", TemperPreviewRequest(role_code="VILLAGER"), {}, manager,
                ))
        finally:
            admin_module.catalog_admin.preview_temper_with_role = original

        self.assertEqual(cm.exception.status_code, 502)
        self.assertNotIn("private upstream response", cm.exception.detail)

    def test_admin_tactics_list_keeps_inactive_for_gray_state(self):
        admin_module = __import__("app.routers.admin", fromlist=["prompt_repo"])
        original = admin_module.prompt_repo.list_templates

        class Template:
            def __init__(self, template_id, active):
                self.id = template_id
                self.phase = "day"
                self.role_code = ""
                self.active = active
                self.updated_at = "v1"
                self.system_template = ""
                self.user_template = ""
                self.llm_params = {}

        admin_module.prompt_repo.list_templates = lambda: [Template("active.one", True), Template("inactive.one", False)]
        try:
            payload = asyncio.run(get_admin_tactics({}))
        finally:
            admin_module.prompt_repo.list_templates = original

        by_id = {item["id"]: item for item in payload}
        self.assertTrue(by_id["active.one"]["active"])
        self.assertFalse(by_id["inactive.one"]["active"])

    def test_admin_tactic_variables_endpoint(self):
        payload = asyncio.run(get_admin_tactic_variables("day.speech", {}))

        self.assertEqual(payload["id"], "day.speech")
        self.assertIn("context", {item["name"] for item in payload["variables"]})

    def test_admin_tactic_preview_missing_variable_returns_400(self):
        class FakeGameManager:
            config = {"api": {"api_key": "sk-test"}, "models": ["gpt-test"]}

        with self.assertRaises(HTTPException) as cm:
            asyncio.run(preview_admin_tactic(
                "day.vote",
                TacticPreviewRequest(mock_context={"seat": 1}),
                {},
                FakeGameManager(),
            ))

        self.assertEqual(cm.exception.status_code, 400)
        self.assertIn("context", cm.exception.detail)

    def test_admin_tactic_preview_hides_upstream_body(self):
        admin_module = __import__("app.routers.admin", fromlist=["prompt_repo"])
        original = admin_module.prompt_repo.preview_template

        async def fail_preview(**kwargs):
            raise LLMHttpError(503, "private upstream response sk-test-secret")

        admin_module.prompt_repo.preview_template = fail_preview
        try:
            manager = type("FakeManager", (), {"config": {}})()
            with self.assertRaises(HTTPException) as cm:
                asyncio.run(preview_admin_tactic(
                    "day.speech", TacticPreviewRequest(mock_context={}), {}, manager,
                ))
        finally:
            admin_module.prompt_repo.preview_template = original

        self.assertEqual(cm.exception.status_code, 502)
        self.assertNotIn("private upstream response", cm.exception.detail)
        self.assertNotIn("sk-test-secret", cm.exception.detail)

    def test_admin_rules_deep_merge_preserves_unmentioned_fields(self):
        admin_module = __import__("app.routers.admin", fromlist=["get_gateway_paths"])

        class FakeGameManager:
            config = {
                "rules": {
                    "defaults": {"total_players": 12, "num_wolves": 3, "human_action_timeout": 120, "ai_action_timeout_upper": 90},
                    "vote": {"tie_resolution": "scapegoat_or_skip", "allow_abstain": True, "revote_max_rounds": 2},
                    "first_night": {"protect_all": True, "angel_can_win": True},
                    "updated_at": "v1",
                }
            }

        with tempfile.TemporaryDirectory() as tmp:
            config_path = pathlib.Path(tmp) / "config.yaml"
            config_path.write_text("rules: {}\n", encoding="utf-8")
            original_paths = admin_module.get_gateway_paths
            admin_module.get_gateway_paths = lambda: (str(pathlib.Path(tmp) / ".env"), str(config_path))
            try:
                payload = asyncio.run(update_admin_rules(
                    RulesUpdateRequest(if_updated_at="v1", vote={"tie_resolution": "revote"}),
                    {},
                    FakeGameManager(),
                ))
                written = yaml.safe_load(config_path.read_text(encoding="utf-8"))
            finally:
                admin_module.get_gateway_paths = original_paths

        self.assertEqual(payload["vote"]["tie_resolution"], "revote")
        self.assertEqual(payload["vote"]["revote_max_rounds"], 2)
        self.assertEqual(payload["defaults"]["total_players"], 12)
        self.assertEqual(written["rules"]["vote"]["tie_resolution"], "revote")

    def test_admin_rules_if_updated_at_conflict_returns_409(self):
        class FakeGameManager:
            config = {"rules": {"updated_at": "fresh"}}

        with self.assertRaises(HTTPException) as cm:
            asyncio.run(update_admin_rules(
                RulesUpdateRequest(if_updated_at="stale", vote={"tie_resolution": "revote"}),
                {},
                FakeGameManager(),
            ))

        self.assertEqual(cm.exception.status_code, 409)

    def test_admin_rules_get_returns_rules_tree(self):
        class FakeGameManager:
            config = {"rules": {"updated_at": "v1"}}

        payload = asyncio.run(get_admin_rules({}, FakeGameManager()))

        self.assertIn("defaults", payload)
        self.assertEqual(payload["updated_at"], "v1")

    def test_admin_builtin_preset_delete_returns_403(self):
        admin_module = __import__("app.routers.admin", fromlist=["delete_game_preset"])
        original = admin_module.delete_game_preset
        admin_module.delete_game_preset = lambda preset_id: (_ for _ in ()).throw(PermissionError("builtin=true 的预设不能删除"))
        try:
            with self.assertRaises(HTTPException) as cm:
                asyncio.run(delete_admin_rule_preset("standard_6p", {}))
        finally:
            admin_module.delete_game_preset = original

        self.assertEqual(cm.exception.status_code, 403)
        self.assertIn("builtin=true", cm.exception.detail)

    def test_gateway_endpoint_primary_happy_path(self):
        class FakeResponse:
            status_code = 200

            def raise_for_status(self):
                return None

            def json(self):
                return {"data": [{"id": "m1"}]}

        class FakeCompletionResponse:
            status_code = 200

            def json(self):
                return {"output_text": "OK"}

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def get(self, url, headers=None):
                self.url = url
                self.headers = headers
                return FakeResponse()

            async def post(self, url, headers=None, json=None, timeout=None):
                self.post_url = url
                self.post_json = json
                return FakeCompletionResponse()

        original = __import__("app.routers.admin", fromlist=["httpx"]).httpx.AsyncClient
        __import__("app.routers.admin", fromlist=["httpx"]).httpx.AsyncClient = FakeAsyncClient
        try:
            import asyncio

            payload = asyncio.run(probe_gateway_endpoint(
                {"api_key": "sk-primary"},
                {"id": "primary", "base_url": "https://primary.example/v1", "api_key_ref": "WEREWOLF_API_KEY"},
                ["m1", "missing-model"],
            ))
        finally:
            __import__("app.routers.admin", fromlist=["httpx"]).httpx.AsyncClient = original

        self.assertFalse(payload["success"])
        self.assertTrue(payload["catalog_reachable"])
        self.assertIn("missing-model", payload["message"])
        self.assertEqual(payload["endpoint"], "primary")
        self.assertEqual(payload["model_ids"], ["m1"])
        self.assertEqual(payload["configured_model_ids"], ["m1", "missing-model"])
        self.assertEqual(payload["unsupported_configured_model_ids"], ["missing-model"])
        self.assertFalse(payload["configuration_valid"])
        self.assertEqual(payload["completion_successful_models"], ["m1"])
        self.assertEqual(payload["completion_failed_models"], ["missing-model"])
        self.assertFalse(payload["generation_valid"])
        self.assertFalse(payload["gateway_valid"])
        self.assertEqual(
            payload["completion_probes"],
            [
                {
                    "model": "m1",
                    "success": True,
                    "category": "ok",
                    "status_code": 200,
                    "content_nonempty": True,
                },
                {
                    "model": "missing-model",
                    "success": False,
                    "category": "model_not_listed",
                    "status_code": None,
                    "content_nonempty": False,
                },
            ],
        )

    def test_gateway_endpoint_fallback_happy_path(self):
        class FakeResponse:
            status_code = 200

            def raise_for_status(self):
                return None

            def json(self):
                return {"data": [{"id": "backup-model"}]}

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def get(self, url, headers=None):
                return FakeResponse()

            async def post(self, url, headers=None, json=None, timeout=None):
                raise AssertionError("no configured models means no completion probe")

        original = __import__("app.routers.admin", fromlist=["httpx"]).httpx.AsyncClient
        __import__("app.routers.admin", fromlist=["httpx"]).httpx.AsyncClient = FakeAsyncClient
        try:
            import asyncio

            payload = asyncio.run(probe_gateway_endpoint(
                {},
                {"id": "backup", "base_url": "https://backup.example/v1", "api_key": "sk-backup"},
            ))
        finally:
            __import__("app.routers.admin", fromlist=["httpx"]).httpx.AsyncClient = original

        self.assertTrue(payload["success"])
        self.assertTrue(payload["catalog_reachable"])
        self.assertEqual(payload["endpoint"], "backup")
        self.assertEqual(payload["model_ids"], ["backup-model"])
        self.assertTrue(payload["configuration_valid"])
        self.assertTrue(payload["generation_valid"])
        self.assertTrue(payload["gateway_valid"])

    def test_gateway_completion_classifies_retryable_503_without_exposing_body(self):
        class FakeResponse:
            status_code = 200

            def raise_for_status(self):
                return None

            def json(self):
                return {"data": [{"id": "m1"}]}

        class FakeCompletionResponse:
            status_code = 503

            def json(self):
                return {"error": {"message": "secret upstream details"}}

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def get(self, url, headers=None):
                return FakeResponse()

            async def post(self, url, headers=None, json=None, timeout=None):
                return FakeCompletionResponse()

        admin_module = __import__("app.routers.admin", fromlist=["httpx"])
        original = admin_module.httpx.AsyncClient
        admin_module.httpx.AsyncClient = FakeAsyncClient
        try:
            payload = asyncio.run(probe_gateway_endpoint(
                {},
                {
                    "id": "primary",
                    "base_url": "https://primary.example/v1",
                    "api_key": "sk-primary",
                },
                ["m1"],
            ))
        finally:
            admin_module.httpx.AsyncClient = original

        self.assertEqual(
            payload["completion_probes"],
            [{
                "model": "m1",
                "success": False,
                "category": "retryable_server_error",
                "status_code": 503,
                "content_nonempty": False,
            }],
        )
        self.assertFalse(payload["generation_valid"])
        self.assertFalse(payload["success"])
        self.assertTrue(payload["catalog_reachable"])
        self.assertIn("m1", payload["message"])
        self.assertNotIn("secret upstream details", str(payload))

    def test_gateway_endpoint_primary_timeout(self):
        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def get(self, url, headers=None):
                raise httpx.ReadTimeout("slow")

        original = __import__("app.routers.admin", fromlist=["httpx"]).httpx.AsyncClient
        __import__("app.routers.admin", fromlist=["httpx"]).httpx.AsyncClient = FakeAsyncClient
        try:
            import asyncio

            with self.assertRaises(httpx.ReadTimeout):
                asyncio.run(probe_gateway_endpoint(
                    {"api_key": "sk-primary"},
                    {"id": "primary", "base_url": "https://primary.example/v1", "api_key_ref": "WEREWOLF_API_KEY"},
                ))
        finally:
            __import__("app.routers.admin", fromlist=["httpx"]).httpx.AsyncClient = original

    def test_gateway_endpoint_fallback_timeout(self):
        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def get(self, url, headers=None):
                raise httpx.ReadTimeout("slow")

        original = __import__("app.routers.admin", fromlist=["httpx"]).httpx.AsyncClient
        __import__("app.routers.admin", fromlist=["httpx"]).httpx.AsyncClient = FakeAsyncClient
        try:
            import asyncio

            with self.assertRaises(httpx.ReadTimeout):
                asyncio.run(probe_gateway_endpoint(
                    {},
                    {"id": "backup", "base_url": "https://backup.example/v1", "api_key": "sk-backup"},
                ))
        finally:
            __import__("app.routers.admin", fromlist=["httpx"]).httpx.AsyncClient = original

    def test_gateway_discovery_success_persists_safe_snapshot(self):
        admin_module = __import__("app.routers.admin", fromlist=["fetch_remote_model_ids"])

        class FakeGameManager:
            config = {
                "models": ["m1"],
                "api": {
                    "api_key": "sk-super-secret",
                    "primary": {
                        "base_url": "https://primary.example/v1",
                        "api_key_ref": "WEREWOLF_API_KEY",
                    },
                    "fallbacks": [],
                },
            }

        async def fake_fetch_remote_model_ids(**_kwargs):
            return ["m1", "m2"]

        with tempfile.TemporaryDirectory() as tmp:
            config_path = pathlib.Path(tmp) / "config.yaml"
            config_path.write_text("{}\n", encoding="utf-8")
            original_fetch = admin_module.fetch_remote_model_ids
            original_paths = admin_module.get_gateway_paths
            admin_module.fetch_remote_model_ids = fake_fetch_remote_model_ids
            admin_module.get_gateway_paths = lambda: (
                str(pathlib.Path(tmp) / ".env"),
                str(config_path),
            )
            try:
                payload = asyncio.run(discover_gateway_models(
                    "primary",
                    GatewayDiscoveryRequest(),
                    {},
                    FakeGameManager(),
                ))
                written = yaml.safe_load(config_path.read_text(encoding="utf-8"))
            finally:
                admin_module.fetch_remote_model_ids = original_fetch
                admin_module.get_gateway_paths = original_paths

        self.assertTrue(payload["success"])
        self.assertEqual(payload["model_ids"], ["m1", "m2"])
        self.assertEqual(payload["new_model_ids"], ["m2"])
        self.assertEqual(payload["existing_model_ids"], ["m1"])
        self.assertEqual(
            written["llm_registry"]["discoveries"]["primary"]["model_ids"],
            ["m1", "m2"],
        )
        self.assertNotIn("sk-super-secret", str(written))

    def test_gateway_discovery_failure_does_not_report_models_as_missing(self):
        admin_module = __import__("app.routers.admin", fromlist=["fetch_remote_model_ids"])

        class FakeGameManager:
            config = {
                "models": ["m1"],
                "api": {
                    "api_key": "sk-test",
                    "primary": {
                        "base_url": "https://primary.example/v1",
                        "api_key_ref": "WEREWOLF_API_KEY",
                    },
                    "fallbacks": [],
                },
                "llm_registry": {
                    "models": [{"id": "m1", "enabled": True}],
                    "endpoint_models": {"primary": ["m1"]},
                    "priority_overrides": {},
                    "discoveries": {
                        "primary": {
                            "success": True,
                            "model_ids": ["m1", "m2"],
                        }
                    },
                    "updated_at": "v1",
                },
            }

        async def fake_fetch_remote_model_ids(**_kwargs):
            raise httpx.ReadTimeout("slow")

        with tempfile.TemporaryDirectory() as tmp:
            config_path = pathlib.Path(tmp) / "config.yaml"
            config_path.write_text("{}\n", encoding="utf-8")
            original_fetch = admin_module.fetch_remote_model_ids
            original_paths = admin_module.get_gateway_paths
            admin_module.fetch_remote_model_ids = fake_fetch_remote_model_ids
            admin_module.get_gateway_paths = lambda: (
                str(pathlib.Path(tmp) / ".env"),
                str(config_path),
            )
            try:
                payload = asyncio.run(discover_gateway_models(
                    "primary",
                    GatewayDiscoveryRequest(if_updated_at="v1"),
                    {},
                    FakeGameManager(),
                ))
            finally:
                admin_module.fetch_remote_model_ids = original_fetch
                admin_module.get_gateway_paths = original_paths

        self.assertFalse(payload["success"])
        self.assertEqual(payload["category"], "timeout")
        self.assertEqual(payload["missing_upstream_model_ids"], [])
        self.assertEqual(payload["missing_since_previous_model_ids"], [])
        self.assertEqual(payload["configured_model_ids"], ["m1"])

    def test_gateway_discovery_rejects_stale_version_before_upstream_call(self):
        admin_module = __import__("app.routers.admin", fromlist=["fetch_remote_model_ids"])
        calls = []

        class FakeGameManager:
            config = {
                "models": ["m1"],
                "api": {
                    "api_key": "sk-test",
                    "primary": {"base_url": "https://primary.example/v1"},
                    "fallbacks": [],
                },
                "llm_registry": {
                    "models": [{"id": "m1", "enabled": True}],
                    "endpoint_models": {"primary": ["m1"]},
                    "priority_overrides": {},
                    "discoveries": {},
                    "updated_at": "fresh",
                },
            }

        async def fake_fetch_remote_model_ids(**_kwargs):
            calls.append(True)
            return ["m1"]

        original_fetch = admin_module.fetch_remote_model_ids
        admin_module.fetch_remote_model_ids = fake_fetch_remote_model_ids
        try:
            with self.assertRaises(HTTPException) as cm:
                asyncio.run(discover_gateway_models(
                    "primary",
                    GatewayDiscoveryRequest(if_updated_at="stale"),
                    {},
                    FakeGameManager(),
                ))
        finally:
            admin_module.fetch_remote_model_ids = original_fetch

        self.assertEqual(cm.exception.status_code, 409)
        self.assertEqual(calls, [])

    def test_gateway_discovery_rechecks_version_after_slow_upstream_call(self):
        admin_module = __import__("app.routers.admin", fromlist=["fetch_remote_model_ids"])

        class FakeGameManager:
            config = {
                "models": ["m1"],
                "api": {
                    "api_key": "sk-test",
                    "primary": {"base_url": "https://primary.example/v1"},
                    "fallbacks": [],
                },
                "llm_registry": {
                    "models": [{"id": "m1", "enabled": True}],
                    "endpoint_models": {"primary": ["m1"]},
                    "priority_overrides": {},
                    "discoveries": {},
                    "updated_at": "v1",
                },
            }

        manager = FakeGameManager()

        async def fake_fetch_remote_model_ids(**_kwargs):
            manager.config["llm_registry"]["updated_at"] = "changed-during-probe"
            return ["m1"]

        original_fetch = admin_module.fetch_remote_model_ids
        admin_module.fetch_remote_model_ids = fake_fetch_remote_model_ids
        try:
            with self.assertRaises(HTTPException) as cm:
                asyncio.run(discover_gateway_models(
                    "primary",
                    GatewayDiscoveryRequest(if_updated_at="v1"),
                    {},
                    manager,
                ))
        finally:
            admin_module.fetch_remote_model_ids = original_fetch

        self.assertEqual(cm.exception.status_code, 409)
        self.assertEqual(
            manager.config["llm_registry"]["discoveries"],
            {},
        )

    def test_gateway_discovery_unknown_endpoint_returns_404(self):
        class FakeGameManager:
            config = {
                "models": ["m1"],
                "api": {
                    "api_key": "sk-test",
                    "primary": {"base_url": "https://primary.example/v1"},
                    "fallbacks": [],
                },
            }

        with self.assertRaises(HTTPException) as cm:
            asyncio.run(discover_gateway_models(
                "missing",
                GatewayDiscoveryRequest(),
                {},
                FakeGameManager(),
            ))

        self.assertEqual(cm.exception.status_code, 404)

    def test_gateway_model_channels_unknown_model_or_channel_returns_404(self):
        class FakeGameManager:
            config = {
                "models": ["m1"],
                "api": {
                    "api_key": "sk-test",
                    "primary": {"base_url": "https://primary.example/v1"},
                    "fallbacks": [],
                },
            }

        normalize = lambda values: list(values)
        with self.assertRaises(HTTPException) as unknown_channel:
            asyncio.run(update_gateway_model_channels(
                "m1",
                GatewayModelChannelsUpdate(
                    channels=[{"channel_id": "missing", "enabled": True}]
                ),
                {},
                FakeGameManager(),
                normalize,
            ))
        with self.assertRaises(HTTPException) as unknown_model:
            asyncio.run(update_gateway_model_channels(
                "missing",
                GatewayModelChannelsUpdate(
                    channels=[{"channel_id": "primary", "enabled": True}]
                ),
                {},
                FakeGameManager(),
                normalize,
            ))

        self.assertEqual(unknown_channel.exception.status_code, 404)
        self.assertEqual(unknown_model.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
