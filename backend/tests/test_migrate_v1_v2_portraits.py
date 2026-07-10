import pathlib
import sys
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SCRIPT_DIR = ROOT / "scripts"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from migrate_v1_v2_portraits_to_db import migrate  # noqa: E402


class MigrateV1V2PortraitsTests(unittest.TestCase):
    def test_migration_registers_card_and_hero_and_rebuilds_manifest(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = pathlib.Path(tmpdir)
            roles = base / "roles"
            roles_v2 = base / "roles-v2"
            data = base / "data"
            frontend_roles = base / "public-roles"
            roles.mkdir()
            roles_v2.mkdir()
            (roles / "WOLF.webp").write_bytes(b"wolf-v1")
            (roles_v2 / "WOLF.webp").write_bytes(b"wolf-v2")
            (roles_v2 / "WILD_CHILD.webp").write_bytes(b"wild-v2")

            result = migrate(
                db_path=data / "werewolf.db",
                roles_dir=roles,
                roles_v2_dir=roles_v2,
                data_dir=data,
                frontend_roles_dir=frontend_roles,
                role_codes=["WOLF", "WILD_CHILD"],
            )

            manifest = result["manifest"]
            self.assertEqual(result["registered"], 4)
            self.assertIn("WOLF", manifest["roles"])
            self.assertIn("WILD_CHILD", manifest["roles"])
            self.assertIn("card", manifest["roles"]["WOLF"])
            self.assertIn("hero", manifest["roles"]["WOLF"])
            self.assertIn("card", manifest["roles"]["WILD_CHILD"])
            self.assertIn("hero", manifest["roles"]["WILD_CHILD"])
            self.assertTrue((frontend_roles / "manifest.json").exists())

            second = migrate(
                db_path=data / "werewolf.db",
                roles_dir=roles,
                roles_v2_dir=roles_v2,
                data_dir=data,
                frontend_roles_dir=frontend_roles,
                role_codes=["WOLF", "WILD_CHILD"],
            )

            self.assertEqual(second["registered"], 0)


if __name__ == "__main__":
    unittest.main()
