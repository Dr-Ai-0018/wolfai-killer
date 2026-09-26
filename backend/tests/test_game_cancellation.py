from __future__ import annotations

import asyncio
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.cancellation import resumable_sleep, wait_if_paused_or_ended


class DummyPhase:
    def __init__(self, value: str = "day"):
        self.value = value


class DummyEngine:
    def __init__(self):
        self.phase = DummyPhase()
        self.paused = False


class GameCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_resumable_sleep_does_not_finish_while_paused(self):
        engine = DummyEngine()
        engine.paused = True

        task = asyncio.create_task(resumable_sleep(engine, 0.03, poll_interval=0.01))
        await asyncio.sleep(0.04)
        self.assertFalse(task.done())

        engine.paused = False
        # Windows full-suite scheduling can exceed 200 ms even for this
        # 30 ms resumed wait; keep a bounded completion check without flaking.
        await asyncio.wait_for(task, timeout=1.0)

    async def test_wait_guard_cancels_when_game_has_ended(self):
        engine = DummyEngine()
        engine.phase.value = "ended"

        with self.assertRaises(asyncio.CancelledError):
            await wait_if_paused_or_ended(engine)

    async def test_resumable_sleep_cancels_if_game_ends_during_pause(self):
        engine = DummyEngine()
        engine.paused = True

        task = asyncio.create_task(resumable_sleep(engine, 1, poll_interval=0.01))
        await asyncio.sleep(0.02)
        engine.phase.value = "ended"

        with self.assertRaises(asyncio.CancelledError):
            await task


if __name__ == "__main__":
    unittest.main()
