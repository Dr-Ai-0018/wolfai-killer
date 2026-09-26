import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.admin_config import build_gateway_payload, ensure_gateway_config
from app.services.llm_registry import (
    ensure_llm_registry,
    record_discovery,
    route_config_for_model,
    set_endpoint_models,
    set_model_channels,
    soft_delete_model,
    upsert_models,
    write_llm_registry_config,
)


def legacy_config():
    return {
        "api": {
            "primary": {
                "base_url": "https://primary.example/v1",
                "api_key": "sk-primary",
            },
            "fallbacks": [
                {
                    "id": "secondary",
                    "label": "备用二",
                    "base_url": "https://secondary.example/v1",
                    "api_key": "sk-secondary",
                    "priority": 10,
                    "active": True,
                }
            ],
        },
        "models": ["gpt-a", "gpt-b"],
    }


class LlmRegistryTests(unittest.TestCase):
    def test_legacy_models_and_channels_migrate_in_memory(self):
        config = legacy_config()
        ensure_gateway_config(config)

        registry = ensure_llm_registry(config)

        self.assertEqual([item["id"] for item in registry["models"]], ["gpt-a", "gpt-b"])
        self.assertEqual(registry["endpoint_models"]["primary"], ["gpt-a", "gpt-b"])
        self.assertEqual(registry["endpoint_models"]["secondary"], ["gpt-a", "gpt-b"])
        self.assertEqual(config["models"], ["gpt-a", "gpt-b"])

    def test_gateway_payload_exposes_channels_catalog_and_bindings(self):
        config = legacy_config()
        ensure_gateway_config(config)

        with patch.dict(
            "os.environ",
            {
                "WEREWOLF_API_KEY": "sk-primary",
                "WEREWOLF_API_FALLBACK_SECONDARY_KEY": "sk-secondary",
            },
        ):
            payload = build_gateway_payload(config, config["models"])

        self.assertEqual([item["id"] for item in payload["channels"]], ["primary", "secondary"])
        self.assertEqual(payload["channels"][0]["kind"], "primary")
        self.assertEqual(payload["channels"][1]["kind"], "fallback")
        self.assertEqual(payload["model_catalog"]["published_model_ids"], ["gpt-a", "gpt-b"])
        self.assertTrue(all(item["routable"] for item in payload["model_catalog"]["entries"]))
        self.assertEqual(payload["bindings"]["secondary"], ["gpt-a", "gpt-b"])

    def test_endpoint_models_add_discovered_model_and_publish_it(self):
        config = legacy_config()
        registry = ensure_llm_registry(config)

        updated = set_endpoint_models(
            config,
            endpoint_id="secondary",
            model_ids=["gpt-b", "gpt-c"],
            if_updated_at=registry["updated_at"],
        )

        self.assertEqual(updated["endpoint_models"]["secondary"], ["gpt-b", "gpt-c"])
        self.assertIn("gpt-c", config["models"])
        created = next(item for item in updated["models"] if item["id"] == "gpt-c")
        self.assertEqual(created["source"], "discovered:secondary")
        self.assertTrue(created["enabled"])

    def test_model_enable_and_soft_delete_sync_legacy_pool(self):
        config = legacy_config()
        registry = ensure_llm_registry(config)
        registry = upsert_models(
            config,
            models=[{"id": "gpt-b", "enabled": False}],
            if_updated_at=registry["updated_at"],
        )

        self.assertEqual(config["models"], ["gpt-a"])

        soft_delete_model(
            config,
            model_id="gpt-a",
            if_updated_at=registry["updated_at"],
        )

        self.assertEqual(config["models"], [])
        self.assertNotIn("gpt-a", config["llm_registry"]["endpoint_models"]["primary"])
        deleted = next(item for item in config["llm_registry"]["models"] if item["id"] == "gpt-a")
        self.assertTrue(deleted["deleted"])

        restored = upsert_models(
            config,
            models=[{"id": "gpt-a", "deleted": False, "enabled": False}],
            if_updated_at=config["llm_registry"]["updated_at"],
        )
        restored_entry = next(item for item in restored["models"] if item["id"] == "gpt-a")
        self.assertFalse(restored_entry["deleted"])
        self.assertFalse(restored_entry["enabled"])
        self.assertEqual(config["models"], [])
        self.assertNotIn("gpt-a", restored["endpoint_models"]["primary"])

    def test_model_channel_binding_and_priority_override(self):
        config = legacy_config()
        registry = ensure_llm_registry(config)

        set_model_channels(
            config,
            model_id="gpt-a",
            channels=[
                {"channel_id": "secondary", "enabled": True, "priority_override": 1},
                {"channel_id": "primary", "enabled": False},
            ],
            if_updated_at=registry["updated_at"],
        )

        endpoint_ids, overrides = route_config_for_model(config, "gpt-a")
        self.assertEqual(endpoint_ids, {"secondary"})
        self.assertEqual(overrides, {"secondary": 1})

    def test_reselecting_deleted_model_restores_it_unpublished(self):
        config = legacy_config()
        registry = ensure_llm_registry(config)
        deleted = soft_delete_model(
            config,
            model_id="gpt-a",
            if_updated_at=registry["updated_at"],
        )

        restored = set_endpoint_models(
            config,
            endpoint_id="secondary",
            model_ids=["gpt-a", "gpt-b"],
            if_updated_at=deleted["updated_at"],
        )

        entry = next(item for item in restored["models"] if item["id"] == "gpt-a")
        self.assertFalse(entry["deleted"])
        self.assertFalse(entry["enabled"])
        self.assertEqual(restored["endpoint_models"]["secondary"], ["gpt-a", "gpt-b"])
        self.assertEqual(config["models"], ["gpt-b"])

    def test_priority_update_preserves_binding_order_on_all_channels(self):
        config = legacy_config()
        registry = ensure_llm_registry(config)

        updated = set_model_channels(
            config,
            model_id="gpt-a",
            channels=[
                {"channel_id": "primary", "enabled": True, "priority_override": 1},
                {"channel_id": "secondary", "enabled": True},
            ],
            if_updated_at=registry["updated_at"],
        )

        self.assertEqual(updated["endpoint_models"]["primary"], ["gpt-a", "gpt-b"])
        self.assertEqual(updated["endpoint_models"]["secondary"], ["gpt-a", "gpt-b"])
        self.assertEqual(updated["priority_overrides"]["gpt-a"], {"primary": 1})

    def test_discovery_snapshot_tracks_diff_and_failure_does_not_fake_missing(self):
        config = legacy_config()
        registry = ensure_llm_registry(config)
        first = record_discovery(
            config,
            endpoint_id="primary",
            success=True,
            model_ids=["gpt-a", "gpt-c"],
            duration_ms=12.5,
            category="success",
            if_updated_at=registry["updated_at"],
        )
        self.assertEqual(first["new_model_ids"], ["gpt-c"])
        self.assertEqual(first["missing_upstream_model_ids"], ["gpt-b"])

        failed = record_discovery(
            config,
            endpoint_id="primary",
            success=False,
            model_ids=[],
            duration_ms=30,
            category="timeout",
            if_updated_at=config["llm_registry"]["updated_at"],
        )
        self.assertEqual(failed["missing_upstream_model_ids"], [])
        self.assertEqual(failed["missing_since_previous_model_ids"], [])

    def test_registry_persists_only_on_explicit_write(self):
        config = legacy_config()
        ensure_llm_registry(config)
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "config.yaml"
            path.write_text("api: {}\nmodels:\n- old\n", encoding="utf-8")

            write_llm_registry_config(str(path), config)

            written = yaml.safe_load(path.read_text(encoding="utf-8"))
        self.assertIn("llm_registry", written)
        self.assertEqual(written["models"], ["gpt-a", "gpt-b"])
        self.assertNotIn("api_key", str(written["llm_registry"]))


if __name__ == "__main__":
    unittest.main()
