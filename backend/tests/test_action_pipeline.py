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
    validate_automatic_payload,
)
from app.domain.catalog import Camp, Role
from app.domain.log_audience import normalize_log_audience
from app.domain.engine import Player
from app.domain.engine.controller import Controller


class DummyPhase:
    def __init__(self, value="vote"):
        self.value = value


class DummyPlayer:
    def __init__(
        self,
        seat=3,
        *,
        alive=True,
        is_human=True,
        role=Role.VILLAGER,
        camp=Camp.GOOD,
    ):
        self.seat = seat
        self.alive = alive
        self.is_human = is_human
        self.role = role
        self.camp = camp
        self.can_vote = True
        self.guard_last_target = None
        self.has_heal = True
        self.has_poison = True
        self.seer_results = {}
        self.fox_power_active = True
        self.charm_target = None
        self.idol = None
        self.lover = None


class DummyEngine:
    def __init__(self, action_type="vote", options=None):
        self.phase = DummyPhase()
        self.day_count = 2
        self.night_count = 1
        self.paused = False
        self.players = {3: DummyPlayer(3), 5: DummyPlayer(5), 6: DummyPlayer(6)}
        self.waiting_for_human = 3
        self.human_action_type = action_type
        self.human_action_options = options or {"candidates": [5, 6]}
        self.human_action_sequence = 0
        self.human_action_phase_id = begin_pending_human_action(self, action_type)
        self.human_response = None
        self.human_response_event = asyncio.Event()
        self.automatic_action_sequence = 0
        self.current_vote_candidates = None
        self.night_kill_target = 5
        self.logs = []
        self.config = {}

    def get_alive_seats(self):
        return [seat for seat, player in self.players.items() if player.alive]

    def add_log(self, log_type, content, seat=None, is_public=True, meta=None, audience=None):
        scopes = normalize_log_audience(audience, is_public=is_public)
        self.logs.append(
            {
                "type": log_type,
                "content": content,
                "seat": seat,
                "is_public": any(scope["type"] == "public" for scope in scopes),
                "audience": scopes,
                "meta": meta or {},
            }
        )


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
    def test_voted_original_human_can_leave_last_words_after_entering_afterlife(self):
        engine = DummyEngine("last_words", {"message": "请留下遗言"})
        speaker = Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=True, alive=False)
        speaker.controller = Controller.OBSERVER_DEAD
        engine.players[3] = speaker
        result = validate_action(engine, make_action(engine, payload={"content": "请回看票型"}))
        self.assertTrue(result)
        self.assertEqual(result.payload["content"], "请回看票型")
        self.assertEqual(validate_action(engine, make_action(engine, payload={"self_explode": True})).code, "content_required")

    def test_dead_human_scapegoat_can_choose_voters_after_afterlife_transition(self):
        engine = DummyEngine("scapegoat", {"candidates": [5, 6]})
        player = Player(seat=3, role=Role.SCAPEGOAT, camp=Camp.GOOD, is_human=True, alive=False)
        player.controller = Controller.OBSERVER_DEAD
        engine.players[3] = player
        result = validate_action(engine, make_action(engine, payload={"allowed_voters": [5]}))
        self.assertTrue(result)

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
        self.assertEqual(validate_action(engine, make_action(engine, phase_id=None)).code, "phase_id_required")
        self.assertEqual(validate_action(engine, make_action(engine, phase_id="  ")).code, "phase_id_required")
        self.assertEqual(validate_action(engine, make_action(engine, phase_id="vote:old")).code, "stale_phase")

    def test_rejects_target_outside_candidates(self):
        engine = DummyEngine()

        result = validate_action(engine, make_action(engine, payload={"target": 4}))

        self.assertFalse(result)
        self.assertEqual(result.code, "target_not_allowed")

        engine.human_action_options = {"candidates": []}
        self.assertEqual(validate_action(engine, make_action(engine)).code, "target_not_allowed")

    def test_wolf_can_explicitly_skip_only_when_pending_contract_allows_it(self):
        engine = DummyEngine("wolf", {"candidates": [5, 6], "allow_skip": True})
        engine.phase.value = "night"
        engine.players[3].camp = Camp.WOLF
        engine.players[3].role = Role.WOLF

        allowed = validate_action(engine, make_action(engine, payload={"skip": True}))
        self.assertTrue(allowed)
        self.assertEqual(allowed.payload, {"skip": True})

        engine.human_action_options["allow_skip"] = False
        denied = validate_action(engine, make_action(engine, payload={"skip": True}))
        self.assertEqual(denied.code, "skip_not_allowed")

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

    def test_timeout_source_uses_pending_contract_and_preserves_skip_payload(self):
        engine = DummyEngine()
        result = validate_action(
            engine,
            make_action(engine, payload={}, source=ActionSource.TIMEOUT),
        )

        self.assertTrue(result)
        self.assertEqual(result.payload, {})

    def test_ai_guard_action_uses_derived_role_phase_and_candidates(self):
        engine = DummyEngine("guard")
        engine.phase.value = "night"
        engine.players[3] = DummyPlayer(3, is_human=False, role=Role.GUARD)
        engine.players[3].guard_last_target = 5

        rejected = validate_automatic_payload(engine, 3, "guard", {"target": 5})
        accepted = validate_automatic_payload(engine, 3, "guard", {"target": 6})

        self.assertEqual(rejected.code, "target_not_allowed")
        self.assertTrue(accepted)
        self.assertEqual(accepted.payload, {"target": 6})
        self.assertEqual(engine.logs[0]["type"], "action_rejected")
        self.assertFalse(engine.logs[0]["is_public"])
        self.assertEqual(engine.logs[0]["audience"], [{"type": "god"}])

    def test_ai_wolf_vote_cupid_and_witch_actions_are_role_checked(self):
        engine = DummyEngine("wolf")
        engine.phase.value = "night"
        engine.players[3] = DummyPlayer(3, is_human=False, role=Role.WOLF, camp=Camp.WOLF)
        engine.players[5].camp = Camp.WOLF
        self.assertEqual(validate_automatic_payload(engine, 3, "wolf", {"target": 5}).code, "target_not_allowed")
        self.assertTrue(validate_automatic_payload(engine, 3, "wolf", {"target": 6}))

        engine.phase.value = "vote"
        engine.current_vote_candidates = [5]
        engine.players[3].role = Role.VILLAGER
        engine.players[3].camp = Camp.GOOD
        self.assertEqual(validate_automatic_payload(engine, 3, "vote", {"target": 6}).code, "target_not_allowed")
        self.assertTrue(validate_automatic_payload(engine, 3, "vote", {"target": 5}))

        engine.phase.value = "night"
        engine.players[3].role = Role.CUPID
        self.assertTrue(validate_automatic_payload(engine, 3, "cupid", {"pair": [5, 6]}))

        engine.players[3].role = Role.WITCH
        self.assertTrue(validate_automatic_payload(engine, 3, "witch_heal", {"use_heal": True}))
        self.assertTrue(validate_automatic_payload(engine, 3, "witch_poison", {"target": 5}))

    def test_automatic_vote_candidates_can_forbid_lover_target(self):
        engine = DummyEngine("vote")
        engine.phase.value = "vote"
        engine.players[3].is_human = False
        engine.players[3].lover = 5
        engine.players[5].lover = 3
        engine.config = {"rules": {"lovers": {"can_vote_each_other": False}}}

        self.assertEqual(
            validate_automatic_payload(engine, 3, "vote", {"target": 5}).code,
            "target_not_allowed",
        )
        self.assertTrue(validate_automatic_payload(engine, 3, "vote", {"target": 6}))

    def test_ai_action_rejects_human_controller_wrong_phase_and_wrong_role(self):
        engine = DummyEngine("guard")
        engine.phase.value = "night"
        engine.players[3].role = Role.GUARD
        self.assertEqual(validate_automatic_payload(engine, 3, "guard", {"target": 5}).code, "actor_not_ai")

        engine.players[3].is_human = False
        engine.phase.value = "day"
        self.assertEqual(validate_automatic_payload(engine, 3, "guard", {"target": 5}).code, "phase_mismatch")

        engine.phase.value = "night"
        engine.players[3].role = Role.SEER
        self.assertEqual(validate_automatic_payload(engine, 3, "guard", {"target": 5}).code, "role_not_allowed")

    def test_ai_night_role_actions_use_server_derived_abilities_and_candidates(self):
        engine = DummyEngine("seer")
        engine.phase.value = "night"
        actor = DummyPlayer(3, is_human=False, role=Role.SEER)
        actor.seer_results = {5: "好人"}
        engine.players[3] = actor

        self.assertEqual(validate_automatic_payload(engine, 3, "seer", {"target": 5}).code, "target_not_allowed")
        self.assertTrue(validate_automatic_payload(engine, 3, "seer", {"target": 6}))

        actor.role = Role.FOX
        actor.fox_power_active = False
        self.assertEqual(validate_automatic_payload(engine, 3, "fox", {"target": 5}).code, "ability_unavailable")
        actor.fox_power_active = True
        self.assertTrue(validate_automatic_payload(engine, 3, "fox", {"target": 5}))

        actor.role = Role.BEAUTY
        actor.charm_target = 5
        self.assertEqual(validate_automatic_payload(engine, 3, "beauty", {"target": 5}).code, "target_not_allowed")
        self.assertTrue(validate_automatic_payload(engine, 3, "beauty", {"target": 6}))

        actor.role = Role.WILD_CHILD
        self.assertTrue(validate_automatic_payload(engine, 3, "wild_child", {"target": 5}))
        actor.idol = 5
        self.assertEqual(validate_automatic_payload(engine, 3, "wild_child", {"target": 6}).code, "ability_unavailable")

    def test_scapegoat_ai_and_timeout_fallback_use_server_candidates(self):
        engine = DummyEngine("scapegoat")
        engine.phase.value = "vote"
        actor = DummyPlayer(3, alive=False, is_human=False, role=Role.SCAPEGOAT)
        engine.players[3] = actor

        ai_result = validate_automatic_payload(
            engine,
            3,
            "scapegoat",
            {"allowed_voters": ["5", 6, 5]},
        )
        self.assertTrue(ai_result)
        self.assertEqual(ai_result.payload, {"allowed_voters": [5, 6]})
        self.assertEqual(
            validate_automatic_payload(engine, 3, "scapegoat", {"allowed_voters": [9]}).code,
            "target_not_allowed",
        )

        actor.is_human = True
        engine.waiting_for_human = None
        engine.human_action_type = None
        timeout_result = validate_automatic_payload(
            engine,
            3,
            "scapegoat",
            {"allowed_voters": [5]},
            source=ActionSource.TIMEOUT,
        )
        self.assertTrue(timeout_result)
        self.assertEqual(timeout_result.payload, {"allowed_voters": [5]})

        actor.role = Role.VILLAGER
        self.assertEqual(
            validate_automatic_payload(
                engine,
                3,
                "scapegoat",
                {"allowed_voters": [5]},
                source=ActionSource.TIMEOUT,
            ).code,
            "role_not_allowed",
        )

    def test_ai_death_actions_white_wolf_and_speech_use_typed_contracts(self):
        engine = DummyEngine("hunter")
        actor = DummyPlayer(3, alive=False, is_human=False, role=Role.HUNTER)
        engine.players[3] = actor

        engine.phase.value = "night"
        self.assertTrue(validate_automatic_payload(engine, 3, "hunter", {"target": 5}))
        self.assertEqual(validate_automatic_payload(engine, 3, "hunter", {"target": 9}).code, "target_not_allowed")

        actor.role = Role.WOLF_KING
        engine.phase.value = "vote"
        self.assertTrue(validate_automatic_payload(engine, 3, "wolf_king", {"target": 6}))

        actor.role = Role.WHITE_WOLF
        actor.alive = True
        engine.phase.value = "day"
        self.assertEqual(
            validate_automatic_payload(engine, 3, "white_wolf_explode", {"target": 3}).code,
            "target_not_allowed",
        )
        self.assertTrue(validate_automatic_payload(engine, 3, "white_wolf_explode", {"target": 5}))

        actor.role = Role.VILLAGER
        self.assertEqual(validate_automatic_payload(engine, 3, "speech", {"content": None}).code, "content_required")
        speech = validate_automatic_payload(engine, 3, "speech", {"content": "先听后置位"})
        self.assertTrue(speech)
        self.assertEqual(speech.payload, {"content": "先听后置位"})


if __name__ == "__main__":
    unittest.main()
