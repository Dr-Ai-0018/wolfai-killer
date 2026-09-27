import asyncio
import json
import pathlib
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from unittest import mock


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.game_manager import (
    GameManager,
    RecoveryAction,
    decide_recovery_action,
    format_recovery_summary_lines,
    list_avatar_files,
    load_game_manager_config,
    normalize_model_ids,
    normalize_recovery_policy,
    parse_model_timeout_overrides,
)
from app.domain.engine import GameEngine, GamePhase


class AppManagerTests(unittest.IsolatedAsyncioTestCase):
    def test_normalize_model_ids_and_timeout_overrides(self):
        self.assertEqual(
            normalize_model_ids([" gpt-5.4 ", {"id": "gpt-5.4-mini"}, {"name": "gpt-5.4"}]),
            ["gpt-5.4", "gpt-5.4-mini"],
        )
        self.assertEqual(
            parse_model_timeout_overrides("gpt-5.4-mini=15,gpt-5.4=20,broken"),
            {"gpt-5.4-mini": 15, "gpt-5.4": 20},
        )

    def test_recovery_policy_and_decisions(self):
        policy = normalize_recovery_policy({
            "auto_resume": True,
            "auto_resume_max_age_minutes": "30",
            "max_auto_resume_games": "1",
            "auto_resume_phases": ["day", "night", "day", "waiting", "bad"],
        })
        now = datetime(2026, 7, 20, 11, 0, tzinfo=UTC)

        self.assertEqual(policy["auto_resume_phases"], ["day", "night"])
        self.assertEqual(
            decide_recovery_action({"phase": "waiting"}, now, policy, now=now).action,
            RecoveryAction.LOAD_ONLY,
        )
        self.assertEqual(
            decide_recovery_action({"phase": "day"}, now - timedelta(minutes=5), policy, now=now).action,
            RecoveryAction.AUTO_RESUME,
        )
        self.assertEqual(
            decide_recovery_action({"phase": "day"}, now - timedelta(days=1), policy, now=now).action,
            RecoveryAction.PAUSED_STALE,
        )
        self.assertEqual(
            decide_recovery_action({"phase": "day", "paused": True}, now, policy, now=now).reason,
            "snapshot_already_paused",
        )
        self.assertEqual(
            decide_recovery_action({"phase": "night", "task_failed": True}, now, policy, now=now).reason,
            "task_failed",
        )
        self.assertEqual(
            decide_recovery_action({"phase": "bad"}, now, policy, now=now).action,
            RecoveryAction.REJECT_INVALID,
        )
        self.assertEqual(
            decide_recovery_action({"phase": "ended"}, now, policy, now=now).action,
            RecoveryAction.SKIP_ENDED,
        )
        self.assertEqual(
            decide_recovery_action({"phase": "night"}, None, policy, now=now).reason,
            "missing_snapshot_at",
        )

    def test_format_recovery_summary_lines_is_classified_and_secret_free(self):
        lines = format_recovery_summary_lines({
            "scanned": 3,
            "loaded": 2,
            "auto_resumed": 1,
            "load_only": 0,
            "paused": 1,
            "skipped": 0,
            "failed": 1,
            "items": [{
                "game_id": "safe-game",
                "phase": "day",
                "snapshot_age_seconds": 120,
                "decision": "paused_stale",
                "reason": "snapshot_too_old",
                "outcome": "loaded",
            }],
        })

        self.assertIn("自动续跑 1", lines[0])
        self.assertIn("暂停待确认 1", lines[0])
        self.assertIn("game_id=safe-game", lines[1])
        self.assertNotIn("seat_secret", "\n".join(lines))

    def test_load_game_manager_config_applies_env_overrides(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = pathlib.Path(tmpdir) / "config.yaml"
            config_path.write_text(
                "api:\n  base_url: https://old.example/v1\nmodels:\n  - base-model\n",
                encoding="utf-8",
            )
            with mock.patch.dict(
                "os.environ",
                {
                    "WEREWOLF_API_BASE_URL": "https://new.example/v1",
                    "WEREWOLF_API_DEFAULT_TIMEOUT": "42",
                    "WEREWOLF_API_MODEL_TIMEOUTS": "gpt-5.4=18",
                },
                clear=False,
            ):
                config = load_game_manager_config(tmpdir)

            self.assertEqual(config["api"]["base_url"], "https://new.example/v1")
            self.assertEqual(config["api"]["default_timeout"], 42)
            self.assertEqual(config["api"]["model_timeout_map"], {"gpt-5.4": 18})
            self.assertEqual(config["models"], ["base-model"])
            self.assertEqual(config["recovery"]["auto_resume_max_age_minutes"], 30)
            self.assertEqual(config["recovery"]["max_auto_resume_games"], 1)

    def test_list_avatar_files_filters_webp_only(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            emojis_dir = pathlib.Path(tmpdir) / "Emojis"
            emojis_dir.mkdir()
            (emojis_dir / "a.webp").write_text("", encoding="utf-8")
            (emojis_dir / "b.png").write_text("", encoding="utf-8")

            self.assertEqual(list_avatar_files(tmpdir), ["a.webp"])

    async def test_game_manager_broadcast_to_specific_seat_and_all(self):
        class DummyWs:
            def __init__(self):
                self.messages = []

            async def send_text(self, message):
                self.messages.append(json.loads(message))

        manager = GameManager(str(ROOT))
        manager.connections["game-1"] = {1: DummyWs(), 2: DummyWs()}

        await manager.broadcast_to_game("game-1", "state", {"phase": "day"}, to_seat=1)
        await manager.broadcast_to_game("game-1", "ping", {"ok": True})

        self.assertEqual(manager.connections["game-1"][1].messages[0]["event"], "state")
        self.assertEqual(len(manager.connections["game-1"][1].messages), 2)
        self.assertEqual(len(manager.connections["game-1"][2].messages), 1)

    async def test_game_task_registry_prevents_duplicates_and_clears_completion(self):
        manager = GameManager(str(ROOT))
        engine = GameEngine("task-owned", {"api": {"api_key": "sk-test"}})
        started = asyncio.Event()
        release = asyncio.Event()

        async def controlled_start():
            started.set()
            await release.wait()

        engine.start = controlled_start  # type: ignore[method-assign]

        self.assertTrue(manager.start_engine(engine))
        await started.wait()
        self.assertTrue(manager.has_running_task(engine.game_id))
        self.assertFalse(manager.start_engine(engine))

        release.set()
        await manager.game_tasks[engine.game_id]
        await asyncio.sleep(0)
        self.assertFalse(manager.has_running_task(engine.game_id))

    async def test_stop_and_shutdown_cancel_owned_tasks(self):
        manager = GameManager(str(ROOT))
        engines = [
            GameEngine("cancel-one", {"api": {"api_key": "sk-test"}}),
            GameEngine("cancel-two", {"api": {"api_key": "sk-test"}}),
        ]
        releases = {engine.game_id: asyncio.Event() for engine in engines}

        for engine in engines:
            async def controlled_start(target=engine):
                await releases[target.game_id].wait()

            engine.start = controlled_start  # type: ignore[method-assign]
            self.assertTrue(manager.start_engine(engine))

        self.assertTrue(await manager.stop_engine_task("cancel-one"))
        self.assertNotIn("cancel-one", manager.game_tasks)
        self.assertIn("cancel-two", manager.game_tasks)

        await manager.shutdown()
        self.assertEqual(manager.game_tasks, {})

    async def test_resume_engine_creates_one_task_for_loaded_paused_game(self):
        manager = GameManager(str(ROOT))
        engine = GameEngine("resume-loaded", {"api": {"api_key": "sk-test"}})
        engine.phase = GamePhase.DAY
        engine.paused = True
        started = asyncio.Event()
        release = asyncio.Event()

        async def controlled_resume(target):
            self.assertIs(target, engine)
            started.set()
            await release.wait()

        manager._resume_recovered_game = controlled_resume  # type: ignore[method-assign]

        self.assertTrue(manager.resume_engine(engine))
        await started.wait()
        self.assertFalse(engine.paused)
        self.assertFalse(manager.resume_engine(engine))

        release.set()
        await manager.game_tasks[engine.game_id]
        await asyncio.sleep(0)
        self.assertFalse(manager.has_running_task(engine.game_id))

    async def test_recover_active_games_loads_waiting_without_scheduling(self):
        manager = GameManager(str(ROOT))
        manager.config = {"api": {"api_key": "sk-test"}}
        snap1 = GameEngine("recover-1", manager.config).to_snapshot()
        snap2 = GameEngine("recover-2", manager.config).to_snapshot()

        class FakeRepo:
            def __init__(self):
                self.items = [
                    {"game_id": "recover-1", "snapshot": snap1, "at": None},
                    {"game_id": "recover-2", "snapshot": snap2, "at": None},
                ]
                self.failed = []

            def load_active_snapshots(self):
                return list(self.items)

            def mark_recovery_failed(self, game_id, reason):
                self.failed.append((game_id, reason))

        repo = FakeRepo()
        manager.stats_manager = type("FakeStats", (), {"repo": repo})()
        scheduled = []

        def fake_spawn(coro, engine, *, label):
            scheduled.append((coro, engine.game_id, label))
            coro.close()
            task = mock.Mock(spec=asyncio.Task)
            task.done.return_value = False
            return task

        with mock.patch("app.services.game_manager.spawn_engine_task", side_effect=fake_spawn):
            summary = await manager.recover_active_games()

        self.assertEqual(summary["scanned"], 2)
        self.assertEqual(summary["loaded"], 2)
        self.assertEqual(summary["load_only"], 2)
        self.assertEqual(set(manager.games.keys()), {"recover-1", "recover-2"})
        self.assertEqual(scheduled, [])
        self.assertEqual(repo.failed, [])

    async def test_recover_active_games_auto_resumes_recent_and_pauses_stale_or_over_limit(self):
        manager = GameManager(str(ROOT))
        manager.config = {
            "api": {"api_key": "sk-test"},
            "recovery": {
                "auto_resume": True,
                "auto_resume_max_age_minutes": 30,
                "max_auto_resume_games": 1,
                "auto_resume_phases": ["day"],
            },
        }
        now = datetime.now(UTC)

        recent = GameEngine("recover-recent", manager.config)
        recent.phase = GamePhase.DAY
        stale = GameEngine("recover-stale", manager.config)
        stale.phase = GamePhase.DAY
        over_limit = GameEngine("recover-over-limit", manager.config)
        over_limit.phase = GamePhase.DAY

        class FakeRepo:
            def __init__(self):
                self.failed = []

            def load_active_snapshots(self):
                return [
                    {"game_id": recent.game_id, "snapshot": recent.to_snapshot(), "at": now},
                    {"game_id": stale.game_id, "snapshot": stale.to_snapshot(), "at": now - timedelta(days=1)},
                    {"game_id": over_limit.game_id, "snapshot": over_limit.to_snapshot(), "at": now},
                ]

            def mark_recovery_failed(self, game_id, reason):
                self.failed.append((game_id, reason))

        repo = FakeRepo()
        manager.stats_manager = type("FakeStats", (), {"repo": repo})()
        scheduled = []

        def fake_spawn(coro, engine, *, label):
            scheduled.append((engine, label))
            coro.close()
            task = mock.Mock(spec=asyncio.Task)
            task.done.return_value = False
            return task

        with mock.patch("app.services.game_manager.spawn_engine_task", side_effect=fake_spawn):
            summary = await manager.recover_active_games()

        self.assertEqual(summary["loaded"], 3)
        self.assertEqual(summary["auto_resumed"], 1)
        self.assertEqual(summary["paused"], 2)
        self.assertEqual([engine.game_id for engine, _ in scheduled], ["recover-recent"])
        self.assertFalse(manager.games["recover-recent"].paused)
        self.assertTrue(manager.games["recover-stale"].paused)
        self.assertTrue(manager.games["recover-over-limit"].paused)
        self.assertEqual(repo.failed, [])

    async def test_recover_active_games_marks_bad_snapshot_failed_and_continues(self):
        manager = GameManager(str(ROOT))
        manager.config = {"api": {"api_key": "sk-test"}}
        snap = GameEngine("recover-ok", manager.config).to_snapshot()
        snap["phase"] = GamePhase.DAY.value

        class FakeRepo:
            def __init__(self):
                self.failed = []

            def load_active_snapshots(self):
                return [
                    {"game_id": "broken", "snapshot": {"game_id": "broken", "phase": "bad"}, "at": None},
                    {"game_id": "recover-ok", "snapshot": snap, "at": datetime.now(UTC)},
                ]

            def mark_recovery_failed(self, game_id, reason):
                self.failed.append((game_id, reason))

        repo = FakeRepo()
        manager.stats_manager = type("FakeStats", (), {"repo": repo})()

        def fake_spawn(coro, engine, *, label):
            coro.close()
            task = mock.Mock(spec=asyncio.Task)
            task.done.return_value = False
            return task

        with mock.patch("app.services.game_manager.spawn_engine_task", side_effect=fake_spawn):
            summary = await manager.recover_active_games()

        self.assertEqual(summary["loaded"], 1)
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["scanned"], 2)
        self.assertEqual(list(manager.games.keys()), ["recover-ok"])
        self.assertEqual(repo.failed[0][0], "broken")

    async def test_resume_recovered_vote_snapshot_continues_next_round(self):
        manager = GameManager(str(ROOT))
        engine = GameEngine("recover-vote", {"api": {"api_key": "sk-test"}})
        engine.phase = GamePhase.VOTE
        called = {"vote": False}

        async def fake_run_vote():
            called["vote"] = True

        engine.run_vote = fake_run_vote  # type: ignore[method-assign]

        with mock.patch("app.services.game_manager.run_game_round", mock.AsyncMock(return_value=True)) as run_round:
            await manager._resume_recovered_game(engine)

        self.assertFalse(called["vote"])
        run_round.assert_awaited_once_with(engine)

    async def test_resume_recovered_game_checks_pause_before_day_work(self):
        manager = GameManager(str(ROOT))
        engine = GameEngine("recover-paused-day", {"api": {"api_key": "sk-test"}})
        engine.phase = GamePhase.DAY
        engine.paused = True
        engine.run_day = mock.AsyncMock()  # type: ignore[method-assign]

        async def finish_while_waiting(target):
            self.assertTrue(target.paused)
            target.phase = GamePhase.ENDED

        with mock.patch("app.services.game_manager.wait_if_paused", side_effect=finish_while_waiting) as wait:
            await manager._resume_recovered_game(engine)

        wait.assert_awaited_once_with(engine)
        engine.run_day.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
