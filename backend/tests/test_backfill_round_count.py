import pathlib
import sqlite3
import sys
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.backfill_round_count import backfill_round_count  # noqa: E402


class BackfillRoundCountTests(unittest.TestCase):
    def test_backfill_uses_night_phase_count_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = pathlib.Path(tmpdir) / "werewolf.db"
            con = sqlite3.connect(db_path)
            con.executescript(
                """
                CREATE TABLE games (id TEXT PRIMARY KEY, total_rounds INTEGER NOT NULL);
                CREATE TABLE game_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    game_id TEXT NOT NULL,
                    type TEXT NOT NULL,
                    content TEXT NOT NULL
                );
                INSERT INTO games (id, total_rounds) VALUES ('g3', 6), ('g2', 4), ('done', 3);
                INSERT INTO game_logs (game_id, type, content) VALUES
                    ('g3', 'phase', '第1夜：天黑请闭眼'),
                    ('g3', 'phase', '开始白天发言环节'),
                    ('g3', 'phase', '第2夜：天黑请闭眼'),
                    ('g3', 'phase', '第3夜：天黑请闭眼'),
                    ('g2', 'phase', '第1夜：天黑请闭眼'),
                    ('g2', 'phase', '第2夜：天黑请闭眼'),
                    ('done', 'phase', '第1夜：天黑请闭眼'),
                    ('done', 'phase', '第2夜：天黑请闭眼'),
                    ('done', 'phase', '第3夜：天黑请闭眼');
                """
            )
            con.commit()
            con.close()

            self.assertEqual(backfill_round_count(db_path, dry_run=False), 2)
            self.assertEqual(backfill_round_count(db_path, dry_run=True), 0)

            con = sqlite3.connect(db_path)
            rows = dict(con.execute("SELECT id, total_rounds FROM games").fetchall())
            con.close()

        self.assertEqual(rows, {"g3": 3, "g2": 2, "done": 3})


if __name__ == "__main__":
    unittest.main()
