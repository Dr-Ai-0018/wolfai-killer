import json
import pathlib
import sys
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services import catalog_admin


class CatalogAdminTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.roles_path = pathlib.Path(self.tmp.name) / "roles.json"
        self.tempers_path = pathlib.Path(self.tmp.name) / "personalities.json"
        self.roles_path.write_text(
            json.dumps(
                {
                    "roles": [
                        {
                            "code": "VILLAGER",
                            "name": "村民",
                            "camp": "好人阵营",
                            "description": "desc",
                            "updated_at": "old",
                        }
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self.tempers_path.write_text(
            json.dumps(
                {
                    "personalities": [
                        {
                            "code": "calm",
                            "name": "冷静",
                            "description": "desc",
                            "updated_at": "old",
                        }
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self.original_roles_path = catalog_admin.ROLES_PATH
        self.original_tempers_path = catalog_admin.PERSONALITIES_PATH
        catalog_admin.ROLES_PATH = self.roles_path
        catalog_admin.PERSONALITIES_PATH = self.tempers_path

    def tearDown(self):
        catalog_admin.ROLES_PATH = self.original_roles_path
        catalog_admin.PERSONALITIES_PATH = self.original_tempers_path
        self.tmp.cleanup()

    def test_create_update_and_soft_delete_role(self):
        created = catalog_admin.create_role(
            {
                "code": "CUSTOM_ROLE",
                "name": "自定义角色",
                "camp": "好人阵营",
                "description": "测试角色",
            }
        )
        self.assertTrue(created["active"])
        self.assertTrue(created["show_on_home"])
        self.assertEqual(created["night_action"], "none")

        updated = catalog_admin.update_role(
            "CUSTOM_ROLE",
            {"description": "已更新", "night_action": "inspect"},
            created["updated_at"],
        )
        self.assertEqual(updated["description"], "已更新")
        self.assertEqual(updated["night_action"], "inspect")

        deleted = catalog_admin.soft_delete_role("CUSTOM_ROLE", updated["updated_at"])
        self.assertFalse(deleted["active"])
        self.assertIn("CUSTOM_ROLE", {item["code"] for item in catalog_admin.list_roles()})

    def test_update_role_rejects_stale_if_updated_at(self):
        with self.assertRaisesRegex(ValueError, "刷新"):
            catalog_admin.update_role("VILLAGER", {"name": "新村民"}, "stale")

    def test_soft_delete_role_rejects_stale_empty_version(self):
        roles = json.loads(self.roles_path.read_text(encoding="utf-8"))
        del roles["roles"][0]["updated_at"]
        self.roles_path.write_text(json.dumps(roles, ensure_ascii=False), encoding="utf-8")
        catalog_admin.update_role("VILLAGER", {"name": "已修改"}, "")
        with self.assertRaisesRegex(ValueError, "刷新"):
            catalog_admin.soft_delete_role("VILLAGER", "")
        self.assertTrue(catalog_admin.get_role("VILLAGER")["active"])

    def test_create_update_and_soft_delete_temper(self):
        created = catalog_admin.create_temper(
            {
                "code": "sharp",
                "name": "犀利",
                "description": "快节奏",
                "traits": ["直接"],
                "speech_style": "短句",
            }
        )
        self.assertTrue(created["active"])
        self.assertEqual(created["weight"], 100)

        updated = catalog_admin.update_temper(
            "sharp",
            {"weight": 0},
            created["updated_at"],
        )
        self.assertEqual(updated["weight"], 0)

        deleted = catalog_admin.soft_delete_temper("sharp", updated["updated_at"])
        self.assertFalse(deleted["active"])
        self.assertIn("sharp", {item["code"] for item in catalog_admin.list_tempers()})

    def test_soft_delete_temper_rejects_stale_version(self):
        catalog_admin.update_temper("calm", {"name": "新版"}, "old")
        with self.assertRaisesRegex(ValueError, "刷新"):
            catalog_admin.soft_delete_temper("calm", "old")
        self.assertTrue(catalog_admin.get_temper("calm")["active"])

    def test_preview_selects_first_model_discovered_on_primary(self):
        config = {
            "models": ["missing-luna", "available-sol"],
            "api": {"primary": {"base_url": "https://example.test/v1", "api_key": "sk-test"}},
            "llm_registry": {
                "endpoint_models": {"primary": ["missing-luna", "available-sol"]},
                "discoveries": {"primary": {"success": True, "model_ids": ["available-sol"]}},
            },
        }
        _, model = catalog_admin.build_primary_llm_client(config)
        self.assertEqual(model, "available-sol")

    def test_preview_rejects_when_no_published_model_is_discovered(self):
        config = {
            "models": ["missing-luna"],
            "api": {"primary": {"base_url": "https://example.test/v1", "api_key": "sk-test"}},
            "llm_registry": {
                "endpoint_models": {"primary": ["missing-luna"]},
                "discoveries": {"primary": {"success": True, "model_ids": ["other-model"]}},
            },
        }
        with self.assertRaisesRegex(ValueError, "已发现模型"):
            catalog_admin.build_primary_llm_client(config)

    def test_preview_model_override_requires_published_bound_and_discovered(self):
        config = {
            "models": ["available-sol", "unbound-luna"],
            "llm_registry": {
                "endpoint_models": {"primary": ["available-sol", "unpublished-astra"]},
                "discoveries": {"primary": {"success": True, "model_ids": ["available-sol", "unbound-luna"]}},
            },
        }
        self.assertEqual(catalog_admin.select_primary_preview_model(config), "available-sol")
        self.assertEqual(catalog_admin.select_primary_preview_model(config, "available-sol"), "available-sol")
        for model in ("unbound-luna", "unpublished-astra", "arbitrary-model"):
            with self.subTest(model=model), self.assertRaisesRegex(ValueError, "预览模型"):
                catalog_admin.select_primary_preview_model(config, model)


if __name__ == "__main__":
    unittest.main()
