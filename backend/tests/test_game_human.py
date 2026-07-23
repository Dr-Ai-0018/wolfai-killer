import asyncio
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.human import submit_human_action_response, wait_for_human_action


class DummyEvent:
    def __init__(self):
        self._event = asyncio.Event()

    def clear(self):
        self._event.clear()

    def set(self):
        self._event.set()

    def is_set(self):
        return self._event.is_set()

    async def wait(self):
        await self._event.wait()


class DummyPhase:
    def __init__(self, value="day"):
        self.value = value


class HumanActionEngineStub:
    def __init__(self):
        self.phase = DummyPhase()
        self.paused = False
        self.waiting_for_human = None
        self.human_action_type = None
        self.human_action_options = {}
        self.human_action_phase_id = None
        self.human_action_sequence = 0
        self.day_count = 1
        self.night_count = 0
        self.human_response = None
        self.human_response_event = DummyEvent()
        self.logs = []
        self.emits = []
        self.state_emits = 0

    async def emit_state(self):
        self.state_emits += 1

    async def emit(self, event, data, to_seat=None):
        self.emits.append({"event": event, "data": data, "to_seat": to_seat})

    def add_log(self, log_type, content, seat=None):
        self.logs.append({"type": log_type, "content": content, "seat": seat})


class GameHumanTests(unittest.IsolatedAsyncioTestCase):
    async def test_wait_for_human_action_returns_submitted_response(self):
        engine = HumanActionEngineStub()

        async def submit_later():
            await asyncio.sleep(0)
            engine.human_response = {"target": 3}
            engine.human_response_event.set()

        task = asyncio.create_task(submit_later())
        response = await wait_for_human_action(engine, 1, "vote", {"candidates": [2, 3]}, timeout=1)
        await task

        self.assertEqual(response, {"target": 3})
        self.assertEqual(engine.state_emits, 2)
        self.assertEqual(engine.emits[0]["event"], "action_required")
        self.assertEqual(engine.emits[0]["data"]["phase_id"], "day:1:0:vote:1")
        self.assertIsNone(engine.waiting_for_human)
        self.assertEqual(engine.human_action_options, {})

    async def test_wait_for_human_action_logs_timeout(self):
        engine = HumanActionEngineStub()

        response = await wait_for_human_action(engine, 2, "speech", {"message": "请发言"}, timeout=0)

        self.assertIsNone(response)
        self.assertTrue(any("超时，自动跳过" in log["content"] for log in engine.logs))
        self.assertEqual(engine.state_emits, 2)

    async def test_wait_for_human_action_uses_internal_timeout_message_without_exposing_it(self):
        engine = HumanActionEngineStub()

        response = await wait_for_human_action(
            engine,
            2,
            "scapegoat",
            {
                "candidates": [3],
                "_timeout_log_message": "2号替罪羊超时，系统按规则处理",
            },
            timeout=0,
        )

        self.assertIsNone(response)
        self.assertTrue(any(log["content"] == "2号替罪羊超时，系统按规则处理" for log in engine.logs))
        self.assertNotIn("_timeout_log_message", engine.emits[0]["data"]["options"])

    async def test_wait_for_human_action_does_not_timeout_while_paused(self):
        engine = HumanActionEngineStub()
        engine.paused = True

        async def resume_and_submit():
            await asyncio.sleep(0.05)
            engine.paused = False
            engine.human_response = {"target": 5}
            engine.human_response_event.set()

        task = asyncio.create_task(resume_and_submit())
        response = await wait_for_human_action(engine, 2, "vote", {"candidates": [5]}, timeout=1)
        await task

        self.assertEqual(response, {"target": 5})
        self.assertFalse(any("超时，自动跳过" in log["content"] for log in engine.logs))

    async def test_wait_for_human_action_clears_pending_when_game_ends(self):
        engine = HumanActionEngineStub()

        task = asyncio.create_task(
            wait_for_human_action(engine, 2, "vote", {"candidates": [5]}, timeout=1)
        )
        while engine.waiting_for_human is None:
            await asyncio.sleep(0)
        engine.phase.value = "ended"

        with self.assertRaises(asyncio.CancelledError):
            await task

        self.assertIsNone(engine.waiting_for_human)
        self.assertIsNone(engine.human_action_type)
        self.assertEqual(engine.human_action_options, {})
        self.assertIsNone(engine.human_action_phase_id)

    def test_submit_human_action_response_validates_waiting_seat(self):
        engine = HumanActionEngineStub()
        engine.waiting_for_human = 4
        engine.human_action_type = "speech"
        engine.human_action_options = {"message": "请发言"}
        engine.human_action_phase_id = "day:1:0:speech:1"

        self.assertFalse(
            submit_human_action_response(
                engine,
                3,
                {"content": "skip"},
                phase_id=engine.human_action_phase_id,
            )
        )
        self.assertTrue(
            submit_human_action_response(
                engine,
                4,
                {"content": "ok"},
                phase_id=engine.human_action_phase_id,
            )
        )
        self.assertEqual(engine.human_response, {"content": "ok"})


if __name__ == "__main__":
    unittest.main()
