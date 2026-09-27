import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.night.flow import execute_night_phase
from app.domain.catalog import Role
from app.domain.catalog import Camp
from app.domain.engine import GamePhase, Player
from app.domain.engine.controller import Controller
from app.domain.night.roles import run_guard_action


class DummyNightPhase:
    NIGHT = "night"


class DummyNightPlayer:
    def __init__(self, role, alive=True):
        self.role = role
        self.alive = alive


class NightFlowEngineStub:
    def __init__(self):
        self.night_count = 0
        self.phase = DummyNightPhase()
        self.night_kill_target = 9
        self.night_healed = True
        self.night_poisoned = 8
        self.night_guarded = 7
        self.cupid_paired = False
        self.powers_disabled = False
        self.logs = []
        self.calls = []
        self.state_emits = 0
        self.players = {
            1: DummyNightPlayer(Role.WILD_CHILD),
            2: DummyNightPlayer(Role.CUPID),
            3: DummyNightPlayer(Role.GUARD),
            4: DummyNightPlayer(Role.WOLF),
            5: DummyNightPlayer(Role.BEAUTY),
            6: DummyNightPlayer(Role.FOX),
            7: DummyNightPlayer(Role.SEER),
            8: DummyNightPlayer(Role.WITCH),
            9: DummyNightPlayer(Role.VILLAGER),
        }

    def add_log(self, log_type, content, **kwargs):
        self.logs.append({"type": log_type, "content": content, **kwargs})

    async def emit_state(self):
        self.state_emits += 1

    async def announce_role_action(self, role, message, duration=None):
        self.calls.append(("announce", role, message, duration))

    async def wild_child_action(self):
        self.calls.append(("wild_child",))

    async def cupid_action(self):
        self.calls.append(("cupid",))
        self.cupid_paired = True

    async def guard_action_with_phantom(self):
        self.calls.append(("guard",))

    async def wolf_action(self):
        self.calls.append(("wolf",))

    async def beauty_action(self):
        self.calls.append(("beauty",))

    async def fox_action_with_phantom(self):
        self.calls.append(("fox",))

    async def seer_action_with_phantom(self):
        self.calls.append(("seer",))

    async def witch_action_with_phantom(self):
        self.calls.append(("witch",))

    async def clear_role_announcement(self):
        self.calls.append(("clear",))

    async def resolve_night(self):
        self.calls.append(("resolve",))


class GameNightFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_guard_takeover_during_ai_request_waits_for_new_controller(self):
        class Engine:
            def __init__(self):
                self.phase = GamePhase.NIGHT
                self.day_count = 2
                self.night_count = 3
                self.players = {
                    1: Player(seat=1, role=Role.GUARD, camp=Camp.GOOD),
                    2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD),
                }
                self.night_guarded = None
                self.logs = []

            def get_player_by_role_any(self, role):
                return self.players[1]

            def get_alive_seats(self):
                return [1, 2]

            async def generate_ai_guard_action(self, guard, candidates):
                guard.controller = Controller.HUMAN_TAKEOVER
                return 1

            async def wait_for_human(self, seat, action_type, options):
                assert (seat, action_type) == (1, "guard")
                return {"target": 2}

            def add_log(self, log_type, content, **kwargs):
                self.logs.append({"type": log_type, "content": content, **kwargs})

            async def emit_private_role_update(self, seat):
                pass

        engine = Engine()
        await run_guard_action(engine)
        self.assertEqual(engine.night_guarded, 2)
        self.assertEqual(engine.players[1].guard_last_target, 2)
        self.assertFalse(any(log["type"] == "action_rejected" for log in engine.logs))

    async def test_execute_night_phase_runs_first_night_sequence(self):
        engine = NightFlowEngineStub()

        await execute_night_phase(engine)

        self.assertEqual(engine.night_count, 1)
        self.assertEqual(engine.night_kill_target, None)
        self.assertFalse(engine.night_healed)
        self.assertIsNone(engine.night_poisoned)
        self.assertIsNone(engine.night_guarded)
        self.assertEqual(engine.logs[0]["type"], "phase")
        self.assertEqual(
            [call[0] for call in engine.calls if call[0] != "announce"],
            ["cupid", "wild_child", "guard", "wolf", "beauty", "fox", "seer", "witch", "clear", "resolve"],
        )
        announcements = [call for call in engine.calls if call[0] == "announce"]
        cupid_close_index = next(
            index for index, call in enumerate(announcements) if call[1:3] == ("丘比特", "丘比特请闭眼")
        )
        self.assertEqual(announcements[cupid_close_index + 1][1:3], ("情侣", "情侣请睁眼，确认彼此"))
        self.assertEqual(announcements[cupid_close_index + 2][1:3], ("情侣", "情侣请闭眼"))

    async def test_execute_night_phase_skips_power_roles_when_disabled(self):
        engine = NightFlowEngineStub()
        engine.night_count = 1
        engine.cupid_paired = True
        engine.powers_disabled = True

        await execute_night_phase(engine)

        non_announce = [call[0] for call in engine.calls if call[0] != "announce"]
        self.assertEqual(non_announce, ["wolf", "beauty", "clear", "resolve"])

    async def test_execute_night_phase_only_runs_roles_in_this_setup(self):
        engine = NightFlowEngineStub()
        engine.players = {
            1: DummyNightPlayer(Role.WOLF),
            2: DummyNightPlayer(Role.SEER),
            3: DummyNightPlayer(Role.VILLAGER),
            4: DummyNightPlayer(Role.VILLAGER),
        }

        await execute_night_phase(engine)

        non_announce = [call[0] for call in engine.calls if call[0] != "announce"]
        self.assertEqual(non_announce, ["wolf", "seer", "clear", "resolve"])

    async def test_execute_night_phase_keeps_dead_setup_roles_to_hide_death(self):
        engine = NightFlowEngineStub()
        engine.players = {
            1: DummyNightPlayer(Role.WOLF),
            2: DummyNightPlayer(Role.SEER, alive=False),
            3: DummyNightPlayer(Role.VILLAGER),
            4: DummyNightPlayer(Role.VILLAGER),
        }

        await execute_night_phase(engine)

        non_announce = [call[0] for call in engine.calls if call[0] != "announce"]
        self.assertEqual(non_announce, ["wolf", "seer", "clear", "resolve"])


if __name__ == "__main__":
    unittest.main()
