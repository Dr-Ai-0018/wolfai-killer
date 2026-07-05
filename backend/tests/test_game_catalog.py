import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.catalog import (
    Camp,
    Role,
    build_roles_from_config,
    get_role_camp,
    load_role_catalog,
    normalize_model_ids,
    validate_role_catalog_covers_enum,
)
from app.domain.ai_context import build_system_prompt
from app.domain.engine import Player


class GameCatalogTests(unittest.TestCase):
    def test_normalize_model_ids_deduplicates_mixed_entries(self):
        models = normalize_model_ids([
            "gpt-5.4-mini",
            {"id": "gpt-5.4"},
            {"name": "gpt-5.4-mini"},
            {"model": "gpt-5.2"},
            {"value": "gpt-5.2"},
            "",
        ])

        self.assertEqual(models, ["gpt-5.4-mini", "gpt-5.4", "gpt-5.2"])

    def test_build_roles_from_config_fills_with_villagers_and_truncates(self):
        roles = build_roles_from_config(
            total_players=5,
            num_wolves=1,
            role_config={"WOLF": 1, "SEER": 1},
        )

        self.assertEqual(len(roles), 5)
        self.assertEqual(roles.count(Role.WOLF), 1)
        self.assertEqual(roles.count(Role.SEER), 1)
        self.assertEqual(roles.count(Role.VILLAGER), 3)

    def test_get_role_camp_marks_wolf_roles_as_wolf_camp(self):
        self.assertEqual(get_role_camp(Role.WOLF), Camp.WOLF)
        self.assertEqual(get_role_camp(Role.WOLF_KING), Camp.WOLF)
        self.assertEqual(get_role_camp(Role.WHITE_WOLF), Camp.WOLF)
        self.assertEqual(get_role_camp(Role.BEAUTY), Camp.WOLF)
        self.assertEqual(get_role_camp(Role.SEER), Camp.GOOD)

    def test_roles_json_covers_all_role_enum_members(self):
        roles = load_role_catalog()

        self.assertEqual(sorted({role.name for role in Role}), sorted(item["code"] for item in roles))

    def test_role_catalog_validator_rejects_missing_enum_member(self):
        roles = [item for item in load_role_catalog() if item["code"] != "WILD_CHILD"]

        with self.assertRaisesRegex(RuntimeError, "WILD_CHILD"):
            validate_role_catalog_covers_enum(roles)

    def test_roles_json_includes_wild_child_gap_from_catalog(self):
        role_codes = {item["code"] for item in load_role_catalog()}

        self.assertIn("WILD_CHILD", role_codes)

    def test_role_config_can_assign_wild_child_and_prompt_remains_hardcoded(self):
        roles = build_roles_from_config(
            total_players=2,
            num_wolves=1,
            role_config={"WOLF": 1, "WILD_CHILD": 1},
        )
        self.assertIn(Role.WILD_CHILD, roles)

        player = Player(
            seat=2,
            role=Role.WILD_CHILD,
            camp=Camp.GOOD,
            is_human=False,
            personality=None,
        )
        player.personality = type("P", (), {"name": "测试性格", "description": "测试描述"})()

        prompt = build_system_prompt(player)

        self.assertIn("野孩子", prompt)
        self.assertIn("测试性格", prompt)
