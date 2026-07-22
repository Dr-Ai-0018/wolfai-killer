import asyncio
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.action_pipeline import (
    ActionSource,
    GameAction,
    begin_pending_human_action,
    submit_validated_action,
    validate_action,
)


class DummyPhase:
    def __init__(self, value="vote"):
        self.value = value


class DummyPlayer:
    def __init__(self, *, alive=True, is_human=True):
        self.alive = alive
        self.is_human = is_human


class DummyEngine:
    def __init__(self, action_type="vote", options=None):
        self.phase = DummyPhase()
        self.day_count = 2
        self.night_count = 1
        self.paused = False
        self.players = {3: DummyPlayer(), 5: DummyPlayer(), 6: DummyPlayer()}
        self.waiting_for_human = 3
        self.human_action_type = action_type
        self.human_action_options = options or {"candidates": [5, 6]}
        self.human_action_sequence = 0
        self.human_action_phase_id = begin_pending_human_action(self, action_type)
        self.human_response = None
        self.human_response_event = asyncio.Event()


def make_action(engine, **overrides):
    values = {
        "actor_seat": 3,
        "action_type": engine.human_action_type,
        "payload": {"target": 5},
        "source": ActionSource.HUMAN_WS,
        "phase_id": engine.human_action_phase_id,
    }
    values.update(overrides)
    return GameAction(**values)


class ActionPipelineTests(unittest.TestCase):
    def test_accepts_valid_target_and_normalizes_numeric_string(self):
        engine = DummyEngine()

        result = submit_validated_action(engine, make_action(engine, payload={"target": "5"}))

        self.assertTrue(result)
        self.assertEqual(result.code, "ok")
        self.assertEqual(engine.human_response, {"target": 5})
        self.assertTrue(engine.human_response_event.is_set())

    def test_rejects_wrong_actor_action_type_and_stale_phase(self):
        engine = DummyEngine()

        self.assertEqual(validate_action(engine, make_action(engine, actor_seat=5)).code, "actor_not_waiting")
        self.assertEqual(validate_action(engine, make_action(engine, action_type="wolf")).code, "action_type_mismatch")
        self.assertEqual(validate_action(engine, make_action(engine, phase_id="vote:old")).code, "stale_phase")

    def test_rejects_target_outside_candidates(self):
        engine = DummyEngine()

        result = validate_action(engine, make_action(engine, payload={"target": 4}))

        self.assertFalse(result)
        self.assertEqual(result.code, "target_not_allowed")

        engine.human_action_options = {"candidates": []}
        self.assertEqual(validate_action(engine, make_action(engine)).code, "target_not_allowed")

    def test_rejects_duplicate_submission(self):
        engine = DummyEngine()
        first = submit_validated_action(engine, make_action(engine))
        second = submit_validated_action(engine, make_action(engine))

        self.assertTrue(first)
        self.assertFalse(second)
        self.assertEqual(second.code, "duplicate_action")

    def test_rejects_dead_actor_except_death_trigger_actions(self):
        engine = DummyEngine()
        engine.players[3].alive = False
        self.assertEqual(validate_action(engine, make_action(engine)).code, "actor_dead")

        engine.human_action_type = "hunter"
        engine.human_action_options = {"candidates": [5, 6]}
        engine.human_action_phase_id = begin_pending_human_action(engine, "hunter")
        result = validate_action(engine, make_action(engine, action_type="hunter", payload={"target": 5}))
        self.assertTrue(result)

    def test_validates_cupid_pair_shape_and_candidates(self):
        engine = DummyEngine("cupid", {"candidates": [3, 5, 6]})

        duplicate = validate_action(engine, make_action(engine, payload={"pair": [5, 5]}))
        outside = validate_action(engine, make_action(engine, payload={"pair": [5, 9]}))
        valid = validate_action(engine, make_action(engine, payload={"pair": ["5", 6]}))

        self.assertEqual(duplicate.code, "invalid_pair")
        self.assertEqual(outside.code, "target_not_allowed")
        self.assertTrue(valid)
        self.assertEqual(valid.payload["pair"], [5, 6])

    def test_validates_witch_heal_and_speech_payloads(self):
        witch = DummyEngine("witch_heal", {"victim": 5})
        self.assertEqual(validate_action(witch, make_action(witch, payload={})).code, "use_heal_required")
        self.assertTrue(validate_action(witch, make_action(witch, payload={"use_heal": False})))

        speech = DummyEngine("speech", {"message": "请发言"})
        self.assertEqual(validate_action(speech, make_action(speech, payload={})).code, "content_required")
        self.assertTrue(validate_action(speech, make_action(speech, payload={"content": "听后置位"})))

    def test_rejects_paused_ended_and_ai_controlled_human_source(self):
        engine = DummyEngine()
        engine.paused = True
        self.assertEqual(validate_action(engine, make_action(engine)).code, "game_paused")

        engine.paused = False
        engine.phase.value = "ended"
        self.assertEqual(validate_action(engine, make_action(engine)).code, "game_ended")

        engine.phase.value = "vote"
        engine.players[3].is_human = False
        self.assertEqual(validate_action(engine, make_action(engine)).code, "actor_not_human")


if __name__ == "__main__":
    unittest.main()
