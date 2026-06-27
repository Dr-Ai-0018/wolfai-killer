"""验证：上帝模式数据端点只认 X-God-Password header，不再接受 ?password= query。

回归 #16：密码走 URL query 会进 access log / browser history，必须挪到 header。
"""

from __future__ import annotations

import importlib.util
import os
import pathlib
import sys
import unittest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient  # noqa: E402

# backend/app/ 是包，会遮蔽 backend/app.py。按文件路径手动 load。
_APP_PATH = pathlib.Path(BACKEND_DIR) / "app.py"
_SPEC = importlib.util.spec_from_file_location("wolf_backend_app_god_mode", _APP_PATH)
APPFILE = importlib.util.module_from_spec(_SPEC)
sys.modules["wolf_backend_app_god_mode"] = APPFILE
assert _SPEC.loader is not None
_SPEC.loader.exec_module(APPFILE)
app = APPFILE.app


PAYLOAD = {
    "player_count": 7,
    "total_players": 7,
    "human_seats": [],
    "role_config": {"WOLF": 2, "SEER": 1, "WITCH": 1, "GUARD": 1, "VILLAGER": 2},
    "random_models": False,
    "seat_model_map": {str(i): "gpt-5.4-mini" for i in range(1, 8)},
    "god_mode": {"enabled": True, "password": "gm-secret"},
}


class GodModeHeaderAuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        created = cls.client.post("/api/game/create", json=PAYLOAD)
        assert created.status_code == 200, created.text
        cls.game_id = created.json()["game_id"]

    def test_logs_accepts_header(self):
        r = self.client.get(
            f"/api/game/{self.game_id}/god-mode/logs",
            headers={"X-God-Password": "gm-secret"},
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("logs", r.json())

    def test_players_accepts_header(self):
        r = self.client.get(
            f"/api/game/{self.game_id}/god-mode/players",
            headers={"X-God-Password": "gm-secret"},
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsInstance(r.json(), list)

    def test_logs_query_password_no_longer_works(self):
        # 走老的 ?password= → header 缺失 → 403。
        r = self.client.get(
            f"/api/game/{self.game_id}/god-mode/logs",
            params={"password": "gm-secret"},
        )
        self.assertEqual(r.status_code, 403)

    def test_players_query_password_no_longer_works(self):
        r = self.client.get(
            f"/api/game/{self.game_id}/god-mode/players",
            params={"password": "gm-secret"},
        )
        self.assertEqual(r.status_code, 403)

    def test_missing_header_is_rejected(self):
        r = self.client.get(f"/api/game/{self.game_id}/god-mode/logs")
        self.assertEqual(r.status_code, 403)

    def test_wrong_header_is_rejected(self):
        r = self.client.get(
            f"/api/game/{self.game_id}/god-mode/logs",
            headers={"X-God-Password": "wrong"},
        )
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main()
