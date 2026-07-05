import pathlib
import sys
import unittest
import asyncio

import httpx
from fastapi import HTTPException


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.routers.admin import (
    build_admin_config_updated_response,
    build_fetch_models_error_response,
    build_fetch_models_success_response,
    build_god_mode_verify_response,
    create_admin_role,
    delete_admin_temper,
    get_admin_tactic_variables,
    get_admin_tactics,
    get_admin_roles,
    preview_admin_tactic,
    probe_gateway_endpoint,
    update_admin_role_prompt,
)
from app.schemas.requests import RoleCreateRequest, RolePromptUpdateRequest, TacticPreviewRequest


class AdminRoutesTests(unittest.TestCase):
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

        self.assertEqual(payload, {"success": False, "message": "HTTP 401: unauthorized-body"})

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
        admin_module.catalog_admin.soft_delete_temper = lambda code: {"code": code, "active": False}
        try:
            payload = asyncio.run(delete_admin_temper("calm", {}))
        finally:
            admin_module.catalog_admin.soft_delete_temper = original

        self.assertEqual(payload, {"code": "calm", "active": False})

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

    def test_gateway_endpoint_primary_happy_path(self):
        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {"data": [{"id": "m1"}]}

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

        original = __import__("app.routers.admin", fromlist=["httpx"]).httpx.AsyncClient
        __import__("app.routers.admin", fromlist=["httpx"]).httpx.AsyncClient = FakeAsyncClient
        try:
            import asyncio

            payload = asyncio.run(probe_gateway_endpoint(
                {"api_key": "sk-primary"},
                {"id": "primary", "base_url": "https://primary.example/v1", "api_key_ref": "WEREWOLF_API_KEY"},
            ))
        finally:
            __import__("app.routers.admin", fromlist=["httpx"]).httpx.AsyncClient = original

        self.assertTrue(payload["success"])
        self.assertEqual(payload["endpoint"], "primary")
        self.assertEqual(payload["model_ids"], ["m1"])

    def test_gateway_endpoint_fallback_happy_path(self):
        class FakeResponse:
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
        self.assertEqual(payload["endpoint"], "backup")
        self.assertEqual(payload["model_ids"], ["backup-model"])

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


if __name__ == "__main__":
    unittest.main()
