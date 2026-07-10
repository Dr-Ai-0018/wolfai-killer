import asyncio
import json
import pathlib
import sys
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.routers import meta  # noqa: E402


class MetaRoutesTests(unittest.TestCase):
    def test_public_roles_filter_active_and_show_on_home(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = pathlib.Path(tmpdir) / "data"
            data_dir.mkdir()
            (data_dir / "roles.json").write_text(
                json.dumps(
                    {
                        "roles": [
                            {"code": "VISIBLE", "name": "展示", "active": True, "show_on_home": True},
                            {"code": "HIDDEN_HOME", "name": "隐藏首页", "active": True, "show_on_home": False},
                            {"code": "INACTIVE", "name": "停用", "active": False, "show_on_home": True},
                            {"code": "LEGACY", "name": "老字段", "active": True},
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            original_backend_dir = meta.BACKEND_DIR
            meta.BACKEND_DIR = str(pathlib.Path(tmpdir))
            try:
                roles = asyncio.run(meta.get_roles())
            finally:
                meta.BACKEND_DIR = original_backend_dir

        self.assertEqual([role["code"] for role in roles], ["VISIBLE", "LEGACY"])
        self.assertTrue(all(role["show_on_home"] for role in roles))


if __name__ == "__main__":
    unittest.main()
