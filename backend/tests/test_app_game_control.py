import pathlib
import sys
import unittest
from unittest import mock

from fastapi import HTTPException


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.game_control import (
    pause_game_response,
    resume_game_response,
    start_game_response,
    submit_action_response,
    terminate_game_response,
)


class DummyEngine:
    def __init__(self, waiting_for_human=None, submit_result=True):
        self.phase = mock.Mock(value="day")
        self.waiting_for_human = waiting_for_human
        self.human_action_type = "vote" if waiting_for_human else None
        self.human_action_options = {"candidates": [1, 2]} if waiting_for_human else {}
        self.human_response_event = mock.Mock()
        self.submit_result = submit_result
        self.pause_called = False
        self.resume_called = False
        self.submit_calls = []
        self.start_called = False
        self.end_calls = []

    async def start(self):
        self.start_called = True

    async def end_game(self, winner, *, end_reason="completed"):
        self.phase.value = "ended"
        self.end_calls.append({"winner": winner, "end_reason": end_reason})

    def pause(self):
        self.pause_called = True

    def resume(self):
        self.resume_called = True

    def submit_human_action(self, seat, action_data, **kwargs):
        self.submit_calls.append((seat, action_data, kwargs))
        return self.submit_result


class DummyGameManager:
    def __init__(self, engine=None):
        self.engine = engine
        self.start_calls = []
        self.resume_calls = []
        self.stop_calls = []

    def get_game(self, _game_id: str):
        return self.engine

    def start_engine(self, engine):
        self.start_calls.append(engine)
        return True

    def resume_engine(self, engine):
        self.resume_calls.append(engine)
        engine.resume()
        return True

    async def stop_engine_task(self, game_id):
        self.stop_calls.append(game_id)
        return True


class AppGameControlTests(unittest.IsolatedAsyncioTestCase):
    async def test_start_game_response_schedules_engine_start(self):
        engine = DummyEngine()
        manager = DummyGameManager(engine)

        payload = await start_game_response(manager, "game-1")

        self.assertEqual(payload, {"success": True, "message": "Game started"})
        self.assertEqual(manager.start_calls, [engine])

    async def test_pause_resume_and_submit_action_responses(self):
        engine = DummyEngine(waiting_for_human=3, submit_result=True)
        manager = DummyGameManager(engine)

        pause_payload = pause_game_response(manager, "game-1")
        resume_payload = resume_game_response(manager, "game-1")
        submit_payload = submit_action_response(manager, "game-1", {"target": 5})

        self.assertTrue(engine.pause_called)
        self.assertTrue(engine.resume_called)
        self.assertEqual(manager.resume_calls, [engine])
        self.assertEqual(engine.submit_calls[0][0:2], (3, {"target": 5}))
        self.assertEqual(pause_payload, {"success": True, "message": "Game paused"})
        self.assertEqual(resume_payload, {"success": True, "message": "对局已继续"})
        self.assertEqual(submit_payload, {"success": True})

    async def test_terminate_game_response_ends_game_and_clears_pending_action(self):
        engine = DummyEngine(waiting_for_human=3)
        manager = DummyGameManager(engine)
        payload = await terminate_game_response(manager, "game-1")

        self.assertEqual(payload, {"success": True, "message": "对局已终止"})
        self.assertEqual(
            engine.end_calls,
            [{"winner": None, "end_reason": "manual_termination"}],
        )
        self.assertIsNone(engine.waiting_for_human)
        self.assertIsNone(engine.human_action_type)
        self.assertEqual(engine.human_action_options, {})
        engine.human_response_event.set.assert_called_once()
        self.assertEqual(manager.stop_calls, ["game-1"])

    async def test_terminate_game_response_is_idempotent_for_ended_game(self):
        engine = DummyEngine()
        engine.phase.value = "ended"
        manager = DummyGameManager(engine)

        payload = await terminate_game_response(manager, "game-1")

        self.assertEqual(payload, {"success": True, "message": "对局已结束"})
        self.assertEqual(engine.end_calls, [])
        self.assertEqual(manager.stop_calls, ["game-1"])

    async def test_missing_game_still_raises_http_exception(self):
        with self.assertRaises(HTTPException):
            await start_game_response(DummyGameManager(None), "missing")
        with self.assertRaises(HTTPException):
            pause_game_response(DummyGameManager(None), "missing")


if __name__ == "__main__":
    unittest.main()
