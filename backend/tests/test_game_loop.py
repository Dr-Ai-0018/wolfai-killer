import asyncio
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.catalog import Role
from app.domain.loop import emit_initial_roles, run_game_round


class DummyLoopPlayer:
    def __init__(self, seat, role=Role.VILLAGER):
        self.seat = seat
        self.role = role

    def to_private_dict(self, players=None):
        return {"seat": self.seat, "role": self.role.value}


class DummyPhase:
    def __init__(self, value="day"):
        self.value = value


class LoopEngineStub:
    def __init__(self):
        self.players = {}
        self.phase = DummyPhase()
        self.paused = False
        self.night_runs = 0
        self.day_runs = 0
        self.emits = []
        self.logs = []
        self.end_calls = []
        self._winner_sequence = []
        self.end_during_night = False

    def add_log(self, log_type, content, **kwargs):
        self.logs.append({"type": log_type, "content": content, **kwargs})

    async def emit_state(self):
        self.emits.append({"event": "state", "data": None, "to_seat": None})

    async def emit(self, event, data, to_seat=None):
        self.emits.append({"event": event, "data": data, "to_seat": to_seat})

    async def run_night(self):
        self.night_runs += 1
        if self.end_during_night:
            self.phase.value = "ended"

    async def run_day(self):
        self.day_runs += 1

    def check_winner(self):
        if self._winner_sequence:
            return self._winner_sequence.pop(0)
        return None

    async def end_game(self, winner):
        self.end_calls.append(winner)


class GameLoopTests(unittest.IsolatedAsyncioTestCase):
    async def test_emit_initial_roles_sends_private_role_to_each_seat(self):
        engine = LoopEngineStub()
        engine.players = {
            1: DummyLoopPlayer(1, Role.WOLF),
            2: DummyLoopPlayer(2, Role.SEER),
        }

        await emit_initial_roles(engine)

        self.assertEqual(engine.logs[0]["type"], "system")
        self.assertIn("狼人x1", engine.logs[0]["content"])
        self.assertIn("预言家x1", engine.logs[0]["content"])
        self.assertEqual(len(engine.emits), 3)
        self.assertEqual(engine.emits[0]["event"], "state")
        self.assertEqual(engine.emits[1]["event"], "your_role")
        self.assertEqual(engine.emits[2]["to_seat"], 2)

    async def test_run_game_round_stops_after_night_winner(self):
        engine = LoopEngineStub()
        engine._winner_sequence = ["狼人阵营"]

        ended = await run_game_round(engine)

        self.assertTrue(ended)
        self.assertEqual(engine.night_runs, 1)
        self.assertEqual(engine.day_runs, 0)
        self.assertEqual(engine.end_calls, ["狼人阵营"])

    async def test_run_game_round_runs_day_when_no_night_winner(self):
        engine = LoopEngineStub()
        engine._winner_sequence = [None, "好人阵营"]

        ended = await run_game_round(engine)

        self.assertTrue(ended)
        self.assertEqual(engine.night_runs, 1)
        self.assertEqual(engine.day_runs, 1)
        self.assertEqual(engine.end_calls, ["好人阵营"])

    async def test_run_game_round_continues_when_no_winner(self):
        engine = LoopEngineStub()
        engine._winner_sequence = [None, None]

        ended = await run_game_round(engine)

        self.assertFalse(ended)
        self.assertEqual(engine.night_runs, 1)
        self.assertEqual(engine.day_runs, 1)
        self.assertEqual(engine.end_calls, [])

    async def test_run_game_round_does_not_advance_after_external_termination(self):
        engine = LoopEngineStub()
        engine.end_during_night = True

        with self.assertRaises(asyncio.CancelledError):
            await run_game_round(engine)

        self.assertEqual(engine.night_runs, 1)
        self.assertEqual(engine.day_runs, 0)
        self.assertEqual(engine.end_calls, [])


if __name__ == "__main__":
    unittest.main()
