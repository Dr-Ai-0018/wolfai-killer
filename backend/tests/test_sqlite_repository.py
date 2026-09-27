"""SqliteGameRepository 单元测试：核对聚合数学 + 分页 + 详情正确。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from typing import Any, Dict

import sqlalchemy as sa

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from sqlmodel import Session, select  # noqa: E402

from app.storage.db import create_engine, init_db  # noqa: E402
from app.storage.models import Game, GameLog, GamePlayer  # noqa: E402
from app.storage.repository import OptimisticLockError, SqliteGameRepository  # noqa: E402


def _build_repo(tmpdir: str) -> SqliteGameRepository:
    db_path = os.path.join(tmpdir, "werewolf.db")
    engine = create_engine(db_path)
    init_db(engine)
    return SqliteGameRepository(engine)


class _RepoCtx:
    """tempdir + repo 一起开/关，避免 Windows 上 SQLite 文件残留锁。"""

    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = self._tmp.name
        self.repo = _build_repo(self.path)

    def __enter__(self):
        return self.repo

    def __exit__(self, *exc):
        self.repo.close()
        self._tmp.cleanup()


def _make_record(
    game_id: str,
    *,
    winner: str | None = "好人阵营",
    end_reason: str = "completed",
    duration: int = 100,
    rounds: int = 5,
    start_time: str = "2026-06-25T10:00:00Z",
    end_time: str = None,
    players: list = None,
    logs: list = None,
) -> Dict[str, Any]:
    return {
        "game_id": game_id,
        "start_time": start_time,
        "end_time": end_time or f"2026-06-25T10:0{rounds}:00Z",
        "duration": duration,
        "total_players": len(players or []),
        "num_wolves": sum(1 for p in (players or []) if p.get("camp") == "狼人阵营"),
        "num_humans": sum(1 for p in (players or []) if p.get("is_human")),
        "winner_camp": winner,
        "end_reason": end_reason,
        "total_rounds": rounds,
        "players": players or [],
        "logs": logs or [],
        "public_logs": [],
        "private_logs": logs or [],
        "day_summary": {"summary": "ok"},
        "log_counts": {"speech": 12, "vote": 4},
        "llm_usage_summary": {"request_count": 3, "input_tokens": 100, "output_tokens": 20, "cached_tokens": 50},
        "phantom_actions": [],
    }


def _wolf(seat: int, role: str = "狼人", *, model: str = "gpt-test", personality: str = "勇敢领袖型", alive: bool = False):
    return {"seat": seat, "role": role, "camp": "狼人阵营", "is_human": False,
            "alive": alive, "model_name": model, "personality_name": personality}


def _good(seat: int, role: str = "村民", *, model: str = "gpt-test", personality: str = "理性分析型", alive: bool = True):
    return {"seat": seat, "role": role, "camp": "好人阵营", "is_human": False,
            "alive": alive, "model_name": model, "personality_name": personality}


class SqliteRepoBasicTests(unittest.TestCase):
    def test_repository_adds_end_reason_column_to_legacy_games_table(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = create_engine(os.path.join(tmpdir, "legacy-games.db"))
            with engine.begin() as conn:
                conn.execute(sa.text(
                    "CREATE TABLE games ("
                    "id VARCHAR(64) PRIMARY KEY, winner_camp VARCHAR(32), "
                    "snapshot JSON, snapshot_at DATETIME, is_active BOOLEAN NOT NULL DEFAULT 1)"
                ))

            repo = SqliteGameRepository(engine)
            try:
                columns = {column["name"] for column in sa.inspect(engine).get_columns("games")}
                self.assertIn("end_reason", columns)
            finally:
                repo.close()

    def test_repository_adds_audience_column_to_legacy_game_logs_table(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = create_engine(os.path.join(tmpdir, "legacy.db"))
            with engine.begin() as conn:
                conn.execute(sa.text(
                    "CREATE TABLE game_logs ("
                    "id INTEGER PRIMARY KEY, game_id VARCHAR(64) NOT NULL, seq INTEGER NOT NULL, "
                    "type VARCHAR(64) NOT NULL, content TEXT NOT NULL, seat INTEGER, "
                    "is_public BOOLEAN NOT NULL DEFAULT 1, meta JSON NOT NULL DEFAULT '{}', created_at DATETIME)"
                ))

            repo = SqliteGameRepository(engine)
            try:
                columns = {column["name"] for column in sa.inspect(engine).get_columns("game_logs")}
                self.assertIn("audience", columns)
            finally:
                repo.close()

    def test_record_and_get_overview(self):
        with _RepoCtx() as repo:
            repo.record_game(_make_record("g1", winner="好人阵营", duration=120, rounds=4))
            repo.record_game(_make_record("g2", winner="狼人阵营", duration=80, rounds=6))

            overview = repo.get_overview()
            self.assertEqual(overview["total_games"], 2)
            self.assertEqual(overview["good_wins"], 1)
            self.assertEqual(overview["wolf_wins"], 1)
            self.assertAlmostEqual(overview["good_win_rate"], 0.5)
            self.assertAlmostEqual(overview["wolf_win_rate"], 0.5)
            self.assertAlmostEqual(overview["avg_duration"], 100.0)
            self.assertAlmostEqual(overview["avg_rounds"], 5.0)

    def test_manual_termination_has_end_reason_without_winner(self):
        with _RepoCtx() as repo:
            repo.record_game(_make_record(
                "manual",
                winner=None,
                end_reason="manual_termination",
            ))

            detail = repo.get_game_detail("manual")
            self.assertIsNotNone(detail)
            self.assertIsNone(detail["winner_camp"])
            self.assertEqual(detail["end_reason"], "manual_termination")
            overview = repo.get_overview()
            self.assertEqual(overview["good_wins"], 0)
            self.assertEqual(overview["wolf_wins"], 0)

    def test_overview_history_and_detail_count_only_night_phase_logs_for_rounds(self):
        with _RepoCtx() as repo:
            logs = [
                {"type": "phase", "content": "第1夜：天黑请闭眼", "is_public": True},
                {"type": "phase", "content": "开始白天发言环节", "is_public": True},
                {"type": "phase", "content": "开始投票环节", "is_public": True},
                {"type": "phase", "content": "第2夜：天黑请闭眼", "is_public": True},
            ]
            repo.record_game(_make_record("legacy", rounds=1, logs=logs))

            self.assertEqual(repo.get_overview()["total_rounds"], 2)
            self.assertEqual(repo.get_history()["games"][0]["total_rounds"], 2)
            self.assertEqual(repo.get_game_detail("legacy")["total_rounds"], 2)

    def test_record_is_idempotent(self):
        with _RepoCtx() as repo:
            rec = _make_record("g1", players=[_wolf(1), _good(2)])
            repo.record_game(rec)
            repo.record_game(rec)  # 第二次：覆盖
            self.assertEqual(repo.get_overview()["total_games"], 1)
            self.assertEqual(repo.get_history()["total"], 1)

    def test_get_history_paginates(self):
        with _RepoCtx() as repo:
            for i in range(5):
                repo.record_game(_make_record(f"g{i}", rounds=i + 1))

            page1 = repo.get_history(page=1, per_page=2)
            self.assertEqual(page1["total"], 5)
            self.assertEqual(page1["page"], 1)
            self.assertEqual(page1["per_page"], 2)
            self.assertEqual(page1["pages"], 3)
            self.assertEqual(len(page1["games"]), 2)

            page3 = repo.get_history(page=3, per_page=2)
            self.assertEqual(len(page3["games"]), 1)

    def test_save_snapshot_upserts_active_game(self):
        with _RepoCtx() as repo:
            at = datetime(2026, 6, 28, 10, 0, tzinfo=UTC)
            snapshot = {"game_id": "snap-1", "phase": "night", "total_players": 7, "start_time": "2026-06-28T09:59:00Z"}

            repo.save_snapshot("snap-1", snapshot, at)

            active = repo.load_active_snapshots()
            self.assertEqual(active, [{"game_id": "snap-1", "snapshot": snapshot, "at": at}])

    def test_load_active_snapshots_excludes_finished_games(self):
        with _RepoCtx() as repo:
            at = datetime(2026, 6, 28, 10, 0, tzinfo=UTC)
            repo.save_snapshot("active", {"game_id": "active", "phase": "day"}, at)
            repo.record_game(_make_record("finished", players=[]))

            active_ids = [item["game_id"] for item in repo.load_active_snapshots()]
            self.assertEqual(active_ids, ["active"])

    def test_mark_recovery_failed_deactivates_and_records_reason(self):
        with _RepoCtx() as repo:
            repo.save_snapshot("broken", {"game_id": "broken", "phase": "night"}, datetime(2026, 6, 28, 10, 0, tzinfo=UTC))

            repo.mark_recovery_failed("broken", "boom")

            self.assertEqual(repo.load_active_snapshots(), [])
            with Session(repo.engine) as session:
                game = session.get(Game, "broken")
                self.assertIsNotNone(game)
                self.assertFalse(game.is_active)
                self.assertEqual(game.meta["recovery_failure"][0]["reason"], "boom")

    def test_abandon_recovery_is_idempotent_and_preserves_snapshot_without_winner(self):
        with _RepoCtx() as repo:
            snapshot = {
                "game_id": "stale-game",
                "phase": "day",
                "total_players": 7,
                "day_count": 1,
                "winner": None,
            }
            repo.save_snapshot("stale-game", snapshot, datetime(2026, 7, 13, 9, 15, tzinfo=UTC))

            first = repo.abandon_recovery("stale-game", "stale_snapshot")
            second = repo.abandon_recovery("stale-game", "ignored_second_reason")

            self.assertTrue(first["changed"])
            self.assertFalse(first["is_active"])
            self.assertEqual(first["recovery_abandoned_reason"], "stale_snapshot")
            self.assertFalse(second["changed"])
            self.assertEqual(second["recovery_abandoned_at"], first["recovery_abandoned_at"])
            self.assertEqual(second["recovery_abandoned_reason"], "stale_snapshot")
            self.assertEqual(repo.load_active_snapshots(), [])
            with Session(repo.engine) as session:
                game = session.get(Game, "stale-game")
                self.assertEqual(game.snapshot, snapshot)
                self.assertIsNone(game.winner_camp)
                self.assertIsNone(game.ended_at)
                self.assertEqual(game.meta["recovery_abandoned_reason"], "stale_snapshot")

    def test_recovery_records_include_abandoned_and_admin_audit_is_bounded_safe_metadata(self):
        with _RepoCtx() as repo:
            snapshot = {"game_id": "audit-game", "phase": "day", "seat_secrets": {"1": "secret"}}
            repo.save_snapshot("audit-game", snapshot, datetime(2026, 7, 23, 9, 0, tzinfo=UTC))
            repo.abandon_recovery("audit-game", "obsolete")

            for index in range(55):
                repo.record_recovery_admin_audit("audit-game", {
                    "action": "abandon",
                    "actor": "admin",
                    "outcome": f"attempt_{index}",
                    "reason": "reviewed",
                    "seat_secret": "must-not-persist",
                })

            records = repo.list_recovery_records()
            self.assertEqual(len(records), 1)
            self.assertFalse(records[0]["is_active"])
            self.assertEqual(records[0]["meta"]["recovery_abandoned_reason"], "obsolete")
            with Session(repo.engine) as session:
                game = session.get(Game, "audit-game")
                audit = game.meta["recovery_admin_audit"]
                self.assertEqual(len(audit), 50)
                self.assertEqual(audit[-1]["outcome"], "attempt_54")
                self.assertNotIn("seat_secret", audit[-1])


class SqliteRepoAggregationTests(unittest.TestCase):
    def test_role_stats_counts_games_wins_deaths(self):
        with _RepoCtx() as repo:
            repo.record_game(_make_record("g1", winner="好人阵营", players=[
                _wolf(1, "狼人", alive=False),
                _wolf(2, "狼王", alive=False),
                _good(3, "预言家", alive=True),
                _good(4, "村民", alive=True),
            ]))
            repo.record_game(_make_record("g2", winner="狼人阵营", players=[
                _wolf(1, "狼人", alive=True),
                _good(3, "预言家", alive=False),
            ]))

            stats = repo.get_role_stats()
            # 狼人：2 局，赢 1，死 1
            self.assertEqual(stats["狼人"]["games"], 2)
            self.assertEqual(stats["狼人"]["role_code"], "WOLF")
            self.assertEqual(stats["狼人"]["wins"], 1)
            self.assertEqual(stats["狼人"]["deaths"], 1)
            # 狼王：1 局，赢 0，死 1
            self.assertEqual(stats["狼王"]["games"], 1)
            self.assertEqual(stats["狼王"]["wins"], 0)
            self.assertEqual(stats["狼王"]["deaths"], 1)
            # 预言家：2 局，赢 1，死 1
            self.assertEqual(stats["预言家"]["games"], 2)
            self.assertEqual(stats["预言家"]["wins"], 1)
            self.assertEqual(stats["预言家"]["deaths"], 1)
            # 未出现的角色仍有键、计数为 0
            self.assertEqual(stats["白痴"]["games"], 0)

    def test_personality_and_model_stats(self):
        with _RepoCtx() as repo:
            repo.record_game(_make_record("g1", winner="好人阵营", players=[
                _wolf(1, model="m-alpha", personality="冲锋"),
                _good(2, model="m-beta", personality="谨慎"),
            ]))
            repo.record_game(_make_record("g2", winner="狼人阵营", players=[
                _wolf(1, model="m-alpha", personality="冲锋"),
                _good(2, model="m-beta", personality="谨慎"),
            ]))

            pstats = repo.get_personality_stats()
            self.assertEqual(pstats["冲锋"]["games"], 2)
            self.assertEqual(pstats["冲锋"]["personality_code"], "冲锋")
            self.assertEqual(pstats["冲锋"]["wolf_games"], 2)
            self.assertEqual(pstats["冲锋"]["wins"], 1)
            self.assertEqual(pstats["冲锋"]["wolf_wins"], 1)
            self.assertAlmostEqual(pstats["冲锋"]["wolf_win_rate"], 0.5)

            self.assertEqual(pstats["谨慎"]["good_games"], 2)
            self.assertEqual(pstats["谨慎"]["good_wins"], 1)

            mstats = repo.get_model_stats()
            self.assertEqual(mstats["m-alpha"]["wolf_games"], 2)
            self.assertEqual(mstats["m-beta"]["good_games"], 2)

    def test_known_personality_stats_include_machine_code(self):
        with _RepoCtx() as repo:
            repo.record_game(_make_record("g1", winner="好人阵营", players=[
                _good(1, personality="理性分析型"),
            ]))

            stats = repo.get_personality_stats()
            self.assertEqual(stats["理性分析型"]["personality_code"], "rational_analyst")

    def test_timeline_distributions_and_llm_stats(self):
        with _RepoCtx() as repo:
            llm_logs = [
                {"type": "llm_trace", "content": "ok", "is_public": False, "meta": {"model": "m-alpha"}},
                {"type": "llm_failure", "content": "fail", "is_public": False, "meta": {"model": "m-alpha"}},
                {"type": "llm_trace", "content": "ok", "is_public": False, "meta": {"model": "m-beta"}},
            ]
            repo.record_game(_make_record(
                "g1",
                winner="好人阵营",
                duration=599,
                rounds=3,
                end_time="2026-06-25T23:00:00Z",
                players=[_good(1)],
                logs=llm_logs,
            ))
            repo.record_game(_make_record(
                "g2",
                winner="狼人阵营",
                duration=601,
                rounds=5,
                end_time="2026-06-26T01:00:00Z",
                players=[_wolf(1)],
            ))

            day_timeline = repo.get_timeline()
            self.assertEqual(day_timeline, [
                {"date": "2026-06-25", "games": 1, "wolf_wins": 0, "good_wins": 1, "avg_rounds": 3.0},
                {"date": "2026-06-26", "games": 1, "wolf_wins": 1, "good_wins": 0, "avg_rounds": 5.0},
            ])

            game_timeline = repo.get_timeline(granularity="game", limit=1)
            self.assertEqual(len(game_timeline), 1)
            self.assertEqual(game_timeline[0]["game_id"], "g2")
            self.assertEqual(game_timeline[0]["ended_at"], "2026-06-26T01:00:00Z")
            self.assertEqual(game_timeline[0]["duration_s"], 601)

            distributions = repo.get_distributions()
            self.assertEqual(distributions["rounds"], [{"bucket": 3, "count": 1}, {"bucket": 5, "count": 1}])
            self.assertEqual(distributions["duration"], [{"bucket_s": 0, "count": 1}, {"bucket_s": 600, "count": 1}])
            self.assertEqual(distributions["duration_bucket_width_s"], 600)

            llm = repo.get_llm_stats()
            self.assertEqual(llm["m-alpha"]["calls"], 2)
            self.assertEqual(llm["m-alpha"]["failures"], 1)
            self.assertAlmostEqual(llm["m-alpha"]["failure_rate"], 0.5)
            self.assertEqual(llm["m-beta"]["failure_rate"], 0)

    def test_duration_stats_fall_back_to_start_and_end_time_when_stored_duration_is_zero(self):
        with _RepoCtx() as repo:
            repo.record_game(_make_record(
                "legacy-duration",
                duration=0,
                rounds=4,
                start_time="2026-06-25T10:00:00Z",
                end_time="2026-06-25T10:30:00Z",
                players=[_good(1)],
            ))

            self.assertEqual(repo.get_overview()["avg_duration_s"], 1800)
            self.assertEqual(repo.get_timeline(granularity="game")[0]["duration_s"], 1800)
            self.assertEqual(repo.get_distributions()["duration"], [{"bucket_s": 1800, "count": 1}])
            self.assertEqual(repo.get_history()["games"][0]["duration"], 1800)
            self.assertEqual(repo.get_game_detail("legacy-duration")["duration"], 1800)

    def test_get_game_detail_returns_players_and_logs(self):
        with _RepoCtx() as repo:
            logs = [
                {
                    "type": "wolf",
                    "content": "狼人开会",
                    "seat": 1,
                    "is_public": False,
                    "audience": [{"type": "wolf_team", "seats": [1]}],
                    "meta": {"victim": 2},
                },
                {"type": "vote", "content": "投票出 3 号", "is_public": True, "meta": {"target": 3}},
            ]
            repo.record_game(_make_record("g1", players=[_wolf(1), _good(2), _good(3)], logs=logs))

            detail = repo.get_game_detail("g1")
            self.assertIsNotNone(detail)
            self.assertEqual(detail["game_id"], "g1")
            self.assertEqual(len(detail["players"]), 3)
            # 日志按各自 is_public 字段分桶：一条 public 一条 private
            self.assertEqual(len(detail["public_logs"]), 1)
            self.assertEqual(detail["public_logs"][0]["type"], "vote")
            self.assertEqual(len(detail["private_logs"]), 1)
            self.assertEqual(detail["private_logs"][0]["type"], "wolf")
            self.assertEqual(
                detail["private_logs"][0]["audience"],
                [{"type": "wolf_team", "seats": [1]}],
            )
            # logs 与 public_logs 一致（保留旧字段名兼容）
            self.assertEqual(detail["logs"], detail["public_logs"])
            self.assertEqual(detail["day_summary"], {"summary": "ok"})
            self.assertEqual(detail["log_counts"]["speech"], 12)

    def test_record_game_restores_original_public_private_log_order(self):
        with _RepoCtx() as repo:
            record = _make_record("ordered", players=[_wolf(1), _good(2)])
            record["public_logs"] = [
                {"seq": 1, "type": "phase", "content": "入夜", "is_public": True, "time": "2026-07-04T00:00:01Z"},
                {"seq": 3, "type": "death", "content": "天亮", "is_public": True},
            ]
            record["private_logs"] = [
                {"seq": 2, "type": "wolf_action", "content": "狼刀", "is_public": False},
            ]
            repo.record_game(record)
            detail = repo.get_game_detail("ordered")
            combined = sorted(detail["public_logs"] + detail["private_logs"], key=lambda log: log["seq"])
            self.assertEqual([log["type"] for log in combined], ["phase", "wolf_action", "death"])
            self.assertEqual(combined[0]["timestamp"], "2026-07-04T00:00:01Z")

    def test_get_game_detail_missing_returns_none(self):
        with _RepoCtx() as repo:
            self.assertIsNone(repo.get_game_detail("nope"))


class SqliteRepoAdminArchiveTests(unittest.TestCase):
    def test_tag_game_updates_tags_without_losing_existing_meta_and_detects_stale_lock(self):
        with _RepoCtx() as repo:
            repo.record_game(_make_record("tagged"))
            exported = repo.export_game("tagged")
            self.assertIsNotNone(exported)

            tagged = repo.tag_game("tagged", ["finale", "finale", "  wolf  "], exported["updated_at"])

            self.assertEqual(tagged["tags"], ["finale", "wolf"])
            self.assertEqual(tagged["meta"]["day_summary"], {"summary": "ok"})
            self.assertIn("admin_updated_at", tagged["meta"])
            with self.assertRaises(OptimisticLockError) as ctx:
                repo.tag_game("tagged", ["stale"], exported["updated_at"])
            self.assertIn("资源已被其他管理员更新", str(ctx.exception))

    def test_delete_game_removes_game_players_and_logs_in_one_operation(self):
        with _RepoCtx() as repo:
            repo.record_game(_make_record("delete-me", players=[_wolf(1), _good(2)], logs=[
                {"type": "vote", "content": "投票", "is_public": True},
            ]))
            updated_at = repo.export_game("delete-me")["updated_at"]

            deleted = repo.delete_game("delete-me", updated_at)

            self.assertEqual(deleted["game_id"], "delete-me")
            self.assertIsNone(repo.get_game_detail("delete-me"))
            with Session(repo.engine) as session:
                self.assertIsNone(session.get(Game, "delete-me"))
                self.assertEqual(len(session.exec(select(GamePlayer).where(GamePlayer.game_id == "delete-me")).all()), 0)
                self.assertEqual(len(session.exec(select(GameLog).where(GameLog.game_id == "delete-me")).all()), 0)

    def test_cleanup_dry_run_reports_candidates_without_deleting(self):
        with _RepoCtx() as repo:
            repo.record_game(_make_record("old", end_time="2026-01-01T00:00:00Z"))
            repo.record_game(_make_record("new", end_time="2026-07-04T00:00:00Z"))

            result = repo.cleanup_games(keep_last_n=1, dry_run=True)

            self.assertTrue(result["success"])
            self.assertTrue(result["dry_run"])
            self.assertEqual([item["game_id"] for item in result["deleted"]], ["old"])
            self.assertIsNotNone(repo.get_game_detail("old"))

    def test_tail_logs_filters_by_type_and_search(self):
        with _RepoCtx() as repo:
            repo.record_game(_make_record("logs", logs=[
                {"type": "llm_failure", "content": "model timeout", "seat": 3, "is_public": False, "meta": {"model": "m"}},
                {"type": "vote", "content": "normal vote", "is_public": True},
            ]))

            logs = repo.tail_logs(log_type="llm_failure", search="timeout", limit=10)

            self.assertEqual(len(logs), 1)
            self.assertEqual(logs[0]["game_id"], "logs")
            self.assertEqual(logs[0]["type"], "llm_failure")


if __name__ == "__main__":
    unittest.main()
