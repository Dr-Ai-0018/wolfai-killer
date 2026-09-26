import pathlib
import os
import sys
import tempfile
import unittest
from unittest import mock


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.admin_config import (
    build_gateway_payload,
    ensure_gateway_config,
    extract_model_ids_from_payload,
    fetch_remote_model_ids,
    normalize_openai_v1_base_url,
    resolve_api_key,
    resolve_endpoint_base_url,
    update_admin_config_state,
    upsert_fallback_gateway,
)


class AdminConfigTests(unittest.IsolatedAsyncioTestCase):
    def test_normalize_openai_v1_base_url_and_extract_model_ids(self):
        self.assertEqual(normalize_openai_v1_base_url("https://example.com"), "https://example.com/v1")
        self.assertEqual(normalize_openai_v1_base_url("https://example.com/v1"), "https://example.com/v1")

        self.assertEqual(
            extract_model_ids_from_payload({"data": [{"id": "a"}, {"id": "b"}]}),
            ["a", "b"],
        )
        self.assertEqual(
            extract_model_ids_from_payload({"data": {"data": [{"id": "a"}]}}),
            ["a"],
        )
        self.assertEqual(
            extract_model_ids_from_payload({"models": ["a", "b"]}),
            ["a", "b"],
        )

    def test_update_admin_config_state_updates_memory_and_yaml(self):
        calls = []

        def fake_set_key(path, key, value):
            calls.append((path, key, value))

        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = str(pathlib.Path(tmpdir) / ".env")
            config_path = pathlib.Path(tmpdir) / "config.yaml"
            config_path.write_text("models:\n  - old-model\n", encoding="utf-8")
            game_config = {}

            with mock.patch.dict(os.environ, {}, clear=False):
                update_admin_config_state(
                    game_config=game_config,
                    env_path=env_path,
                    config_path=str(config_path),
                    api_url="https://example.com",
                    api_key="sk-test",
                    requested_model_ids=["m1", {"id": "m2"}, "m1"],
                    normalize_model_ids=lambda raw: ["m1", "m2"],
                    set_key_fn=fake_set_key,
                )
                self.assertEqual(os.environ["WEREWOLF_API_KEY"], "sk-test")
                self.assertEqual(os.environ["WEREWOLF_API_BASE_URL"], "https://example.com/v1")

            self.assertEqual(game_config["api"]["base_url"], "https://example.com/v1")
            self.assertEqual(game_config["api"]["primary"]["base_url"], "https://example.com/v1")
            self.assertEqual(game_config["api"]["primary"]["api_key_ref"], "WEREWOLF_API_KEY")
            self.assertEqual(game_config["api"]["api_key"], "sk-test")
            self.assertEqual(game_config["models"], ["m1", "m2"])
            self.assertIn((env_path, "WEREWOLF_API_KEY", "sk-test"), calls)
            self.assertIn("m1", config_path.read_text(encoding="utf-8"))

    def test_ensure_gateway_config_migrates_legacy_api_defaults(self):
        config = {"api": {"base_url": "https://legacy.example", "api_key": "sk-old"}, "models": ["m1"]}

        api_config = ensure_gateway_config(config)

        self.assertEqual(api_config["primary"], {
            "base_url": "https://legacy.example/v1",
            "api_key_ref": "WEREWOLF_API_KEY",
        })
        self.assertEqual(api_config["fallbacks"], [])
        self.assertEqual(api_config["max_concurrent_requests"], 4)
        self.assertEqual(api_config["circuit_breaker"]["failure_threshold"], 2)
        self.assertEqual(api_config["circuit_breaker"]["cooldown_seconds"], 30.0)
        self.assertEqual(api_config["circuit_breaker"]["half_open_max_probes"], 1)
        self.assertEqual(api_config["retry_policy"]["max_attempts_per_endpoint"], 3)
        self.assertEqual(api_config["retry_policy"]["realtime_max_attempts_per_endpoint"], 3)
        self.assertEqual(api_config["retry_policy"]["background_max_attempts_per_endpoint"], 1)
        self.assertEqual(api_config["retry_policy"]["jitter_ratio"], 0.2)
        payload = build_gateway_payload(config, ["m1"])
        self.assertEqual(payload["primary"]["api_key_masked"], "***-old")
        self.assertEqual(payload["models"], ["m1"])
        self.assertEqual(payload["max_concurrent_requests"], 4)
        self.assertEqual(payload["circuit_breaker"]["failure_threshold"], 2)

    def test_empty_legacy_primary_key_uses_environment_reference(self):
        config = {"api": {"api_key": "", "primary": {"api_key_ref": "WEREWOLF_API_KEY"}}}
        with mock.patch.dict(os.environ, {"WEREWOLF_API_KEY": "sk-from-env"}):
            api_config = ensure_gateway_config(config)
            self.assertEqual(resolve_api_key(api_config, api_config["primary"]), "sk-from-env")

        with mock.patch.dict(os.environ, {"WEREWOLF_API_KEY": "sk-from-env"}):
            api_config["api_key"] = "sk-legacy"
            self.assertEqual(resolve_api_key(api_config, api_config["primary"]), "sk-legacy")

    def test_environment_referenced_fallback_resolves_without_persisting_secret(self):
        config = {
            "api": {
                "fallbacks": [{
                    "id": "secondary",
                    "base_url_ref": "TEST_SECONDARY_URL",
                    "api_key_ref": "TEST_SECONDARY_KEY",
                    "active": True,
                }]
            }
        }
        with mock.patch.dict(
            os.environ,
            {
                "TEST_SECONDARY_URL": "https://secondary.example/v1",
                "TEST_SECONDARY_KEY": "sk-secondary",
            },
            clear=False,
        ):
            api_config = ensure_gateway_config(config)
            fallback = api_config["fallbacks"][0]
            payload = build_gateway_payload(config, ["m1"])["fallbacks"][0]

            self.assertEqual(resolve_endpoint_base_url(fallback), "https://secondary.example/v1")
            self.assertEqual(resolve_api_key(api_config, fallback), "sk-secondary")
            self.assertNotIn("sk-secondary", repr(fallback))
            self.assertEqual(payload["api_key_masked"], "***dary")
            self.assertTrue(payload["base_url_configured"])

    def test_fallback_key_is_available_to_current_process_immediately(self):
        calls = []

        def fake_set_key(path, key, value):
            calls.append((path, key, value))

        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = str(pathlib.Path(tmpdir) / ".env")
            config_path = pathlib.Path(tmpdir) / "config.yaml"
            config_path.write_text("{}\n", encoding="utf-8")
            game_config = {"api": {"fallbacks": []}}
            with mock.patch.dict(os.environ, {}, clear=False):
                target = upsert_fallback_gateway(
                    game_config=game_config,
                    env_path=env_path,
                    config_path=str(config_path),
                    fallback_id=None,
                    label="Secondary",
                    base_url="https://secondary.example/v1",
                    api_key="sk-secondary",
                    priority=10,
                    active=True,
                    if_updated_at=None,
                    set_key_fn=fake_set_key,
                )
                key_ref = target["api_key_ref"]
                self.assertEqual(os.environ[key_ref], "sk-secondary")
                self.assertEqual(
                    resolve_api_key(game_config["api"], target),
                    "sk-secondary",
                )

        self.assertIn((env_path, key_ref, "sk-secondary"), calls)
        self.assertNotIn("sk-secondary", repr(target))

    async def test_fetch_remote_model_ids_uses_existing_key_and_parses_payload(self):
        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {"data": [{"id": "gpt-5.4-mini"}, {"id": "gpt-5.2"}]}

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                self.args = args
                self.kwargs = kwargs

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def get(self, url, headers=None):
                self.url = url
                self.headers = headers
                return FakeResponse()

        model_ids = await fetch_remote_model_ids(
            api_config={"base_url": "https://example.com/v1", "api_key": "existing-key"},
            api_url="https://example.com",
            api_key="use_existing",
            async_client_cls=FakeAsyncClient,
        )

        self.assertEqual(model_ids, ["gpt-5.4-mini", "gpt-5.2"])
