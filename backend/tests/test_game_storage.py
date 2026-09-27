import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.stats_facade import GameStatsManager
from app.storage.paths import build_storage_paths, ensure_storage_dirs, get_default_data_dir


class GameStorageTests(unittest.TestCase):
    def test_build_storage_paths_uses_expected_runtime_layout(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            paths = build_storage_paths(tmpdir)
            abs_tmp = os.path.abspath(tmpdir)

            self.assertEqual(paths.data_dir, abs_tmp)
            self.assertEqual(paths.history_file, os.path.join(abs_tmp, "game_history.json"))
            self.assertEqual(paths.stats_file, os.path.join(abs_tmp, "game_stats.json"))
            self.assertEqual(paths.reports_dir, os.path.join(abs_tmp, "reports"))
            self.assertEqual(paths.raw_games_dir, os.path.join(abs_tmp, "games"))
            self.assertEqual(paths.db_file, os.path.join(abs_tmp, "werewolf.db"))

    def test_ensure_storage_dirs_and_stats_manager_share_same_boundary(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            paths = build_storage_paths(tmpdir)
            ensure_storage_dirs(paths)

            self.assertTrue(os.path.isdir(paths.data_dir))
            self.assertTrue(os.path.isdir(paths.reports_dir))
            self.assertTrue(os.path.isdir(paths.raw_games_dir))

            manager = GameStatsManager(data_dir=tmpdir)
            try:
                self.assertEqual(manager.data_dir, paths.data_dir)
                self.assertEqual(manager.history_file, paths.history_file)
                self.assertEqual(manager.stats_file, paths.stats_file)
                self.assertEqual(manager.db_file, paths.db_file)
            finally:
                manager.close()

    def test_record_game_writes_raw_record_and_persists_to_db(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            manager = GameStatsManager(data_dir=tmpdir)
            try:
                self._do_record_game_check(manager)
            finally:
                manager.close()

    def test_record_game_preserves_takeover_audit(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            manager = GameStatsManager(data_dir=tmpdir)
            try:
                manager.record_game({
                    "game_id": "takeover-audit",
                    "players": [],
                    "takeover_log": [{"seat": 2, "action": "takeover"}],
                })
                detail = manager.get_game_detail("takeover-audit")
                self.assertEqual(detail["takeover_log"], [{"seat": 2, "action": "takeover"}])
            finally:
                manager.close()

    def _do_record_game_check(self, manager):
        record = {
            "game_id": "test-game-1",
            "duration": 12,
            "total_rounds": 1,
            "winner_camp": "好人阵营",
            "start_time": "2026-06-25T10:00:00Z",
            "end_time": "2026-06-25T10:00:12Z",
            "total_players": 0,
            "num_wolves": 0,
            "num_humans": 0,
            "players": [],
        }

        manager.record_game(record)

        # 归档 JSON 仍然写一份做兜底
        raw_path = os.path.join(manager.raw_games_dir, "test-game-1.json")
        self.assertTrue(os.path.exists(raw_path))

        # SQLite 主库已落库 + 可通过 history 查回来
        self.assertTrue(os.path.exists(manager.db_file))
        history = manager.get_history()
        self.assertEqual(history["total"], 1)
        self.assertEqual(history["games"][0]["game_id"], "test-game-1")
        self.assertEqual(history["games"][0]["raw_record_path"], raw_path)
        self.assertEqual(history["games"][0]["winner_camp"], "好人阵营")
        self.assertEqual(history["games"][0]["end_reason"], "completed")

        # 旧 JSON 散写不再存在
        self.assertFalse(os.path.exists(manager.history_file))
        self.assertFalse(os.path.exists(manager.stats_file))

    def test_default_data_dir_resolves_relative_env_path_from_backend_root(self):
        expected = str((ROOT / "data").resolve())
        with mock.patch.dict(os.environ, {"WEREWOLF_DATA_DIR": "./data"}, clear=False):
            self.assertEqual(get_default_data_dir(), expected)

    def test_build_storage_paths_resolves_relative_argument_from_backend_root(self):
        expected = str((ROOT / "tmp-runtime-data").resolve())
        paths = build_storage_paths("./tmp-runtime-data")

        self.assertEqual(paths.data_dir, expected)
        self.assertEqual(paths.reports_dir, os.path.join(expected, "reports"))
