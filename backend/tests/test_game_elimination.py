import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.catalog import Camp, Role
from app.domain.elimination import SettlementEvent, resolve_immediate_elimination
from app.domain.engine import GameEngine, Player
from app.domain.log_audience import filter_logs_for_viewer
from app.services.god_mode import build_god_logs_payload
from app.services.visible_state import build_visible_state_for_seat
from app.services.ws_messages import build_connected_payload


def make_engine(game_id: str) -> tuple[GameEngine, list[dict]]:
    engine = GameEngine(game_id, {})
    emitted: list[dict] = []

    async def capture(event, data, to_seat=None):
        emitted.append({"event": event, "data": data, "to_seat": to_seat})

    engine.set_broadcast(capture)
    return engine, emitted


class GameEliminationTests(unittest.IsolatedAsyncioTestCase):
    def assert_private_survival_projection(self, engine, emitted):
        self.assertEqual(emitted[-1]["to_seat"], 1)
        self.assertEqual(build_visible_state_for_seat(engine, None)["logs"], [])
        self.assertEqual(build_visible_state_for_seat(engine, 2)["logs"], [])
        self.assertEqual(len(build_visible_state_for_seat(engine, 1)["logs"]), 1)
        self.assertEqual(
            build_connected_payload(engine, 2, engine.players[2])["data"]["game_state"]["logs"],
            [],
        )
        self.assertEqual(
            len(build_connected_payload(engine, 1, engine.players[1])["data"]["game_state"]["logs"]),
            1,
        )
        self.assertEqual(build_god_logs_payload(engine, 0, 10)["total"], 1)

    def test_settlement_event_serializes_audit_fields(self):
        event = SettlementEvent(
            target=4,
            reason="hunter_shot",
            source_seat=2,
            source_role=Role.HUNTER.value,
            trigger_death_skill=False,
            allow_hunter=False,
            allow_wolf_king=True,
            context={"root_reason": "vote"},
        )

        self.assertEqual(
            event.to_meta(),
            {
                "event_type": "death",
                "target": 4,
                "reason": "hunter_shot",
                "source_seat": 2,
                "source_role": Role.HUNTER.value,
                "trigger_death_skill": False,
                "allow_hunter": False,
                "allow_wolf_king": True,
                "context": {"root_reason": "vote"},
            },
        )

    async def test_idiot_reveal_repushes_flipped_and_vote_state(self):
        engine, emitted = make_engine("test-idiot-immediate")
        engine.day_count = 2
        engine.players = {
            1: Player(seat=1, role=Role.IDIOT, camp=Camp.GOOD, is_human=True),
        }

        result = await resolve_immediate_elimination(engine, 1, "vote")

        self.assertEqual(result, [])
        self.assertEqual(emitted[-1]["event"], "private_role_update")
        self.assertTrue(emitted[-1]["data"]["idiot_flipped"])
        self.assertFalse(emitted[-1]["data"]["can_vote"])

    async def test_elder_survive_repushes_remaining_lives(self):
        engine, emitted = make_engine("test-elder-immediate")
        engine.players = {
            1: Player(seat=1, role=Role.ELDER, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        result = await resolve_immediate_elimination(engine, 1, "wolf_kill")

        self.assertEqual(result, [])
        self.assertEqual(emitted[-1]["event"], "private_role_update")
        self.assertEqual(emitted[-1]["data"]["elder_lives"], 1)
        self.assertFalse(engine.logs[-1]["is_public"])
        self.assertEqual(
            engine.logs[-1]["audience"],
            [{"type": "seat", "seats": [1]}, {"type": "god"}],
        )
        self.assertEqual(filter_logs_for_viewer(engine.logs, seat=2), [])
        self.assertEqual(len(filter_logs_for_viewer(engine.logs, seat=1)), 1)
        self.assertEqual(len(filter_logs_for_viewer(engine.logs, is_god=True)), 1)
        self.assert_private_survival_projection(engine, emitted)

    async def test_blessed_survive_repushes_consumed_shield_state(self):
        engine, emitted = make_engine("test-blessed-immediate")
        engine.players = {
            1: Player(seat=1, role=Role.BLESSED, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        result = await resolve_immediate_elimination(engine, 1, "wolf_kill")

        self.assertEqual(result, [])
        self.assertEqual(emitted[-1]["event"], "private_role_update")
        self.assertFalse(emitted[-1]["data"]["blessed_shield_active"])
        self.assertFalse(engine.logs[-1]["is_public"])
        self.assertEqual(
            engine.logs[-1]["audience"],
            [{"type": "seat", "seats": [1]}, {"type": "god"}],
        )
        self.assertEqual(filter_logs_for_viewer(engine.logs, seat=2), [])
        self.assertEqual(len(filter_logs_for_viewer(engine.logs, seat=1)), 1)
        self.assertEqual(len(filter_logs_for_viewer(engine.logs, is_god=True)), 1)
        self.assert_private_survival_projection(engine, emitted)

    async def test_cursed_turn_emits_private_notice_and_role_refresh(self):
        engine, emitted = make_engine("test-cursed-immediate")
        engine.day_count = 2
        engine.players = {
            1: Player(seat=1, role=Role.CURSED, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }

        result = await resolve_immediate_elimination(engine, 1, "wolf_kill")

        self.assertEqual(result, [])
        self.assertEqual(engine.players[1].camp, Camp.WOLF)
        self.assertEqual(emitted[0]["event"], "cursed_turned")
        self.assertEqual(emitted[1]["event"], "private_role_update")
        self.assertEqual(emitted[1]["data"]["wolf_peers"], [2])
        self.assertFalse(engine.logs[0]["is_public"])

    async def test_lover_chain_and_elder_power_loss_share_one_queue(self):
        engine, _ = make_engine("test-lover-elder-chain")
        engine.players = {
            1: Player(seat=1, role=Role.ELDER, camp=Camp.GOOD, is_human=True, lover=2),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False, lover=1),
        }

        eliminated = await engine.eliminate_player(1, "vote", allow_hunter=False)

        self.assertEqual(eliminated, [1, 2])
        self.assertFalse(engine.players[1].alive)
        self.assertFalse(engine.players[2].alive)
        self.assertTrue(engine.powers_disabled)
        settlement_targets = [
            log["meta"]["target"] for log in engine.logs if log["type"] == "settlement"
        ]
        self.assertEqual(settlement_targets, [1, 2])
        self.assertTrue(any("情侣殉情" in log["content"] for log in engine.logs))

    async def test_wild_child_awakenings_are_aggregated_after_batch(self):
        engine, _ = make_engine("test-wild-child-batch")
        engine.players = {
            1: Player(seat=1, role=Role.VILLAGER, camp=Camp.GOOD),
            2: Player(seat=2, role=Role.SEER, camp=Camp.GOOD),
            3: Player(seat=3, role=Role.WILD_CHILD, camp=Camp.GOOD, idol=1),
            4: Player(seat=4, role=Role.WILD_CHILD, camp=Camp.GOOD, idol=2),
        }

        eliminated = await engine.settle_elimination_events(
            [
                SettlementEvent(target=1, reason="vote"),
                SettlementEvent(target=2, reason="poison"),
            ]
        )

        self.assertEqual(eliminated, [1, 2])
        self.assertEqual(engine.players[3].camp, Camp.WOLF)
        self.assertEqual(engine.players[4].camp, Camp.WOLF)
        summary = next(
            log
            for log in engine.logs
            if log["type"] == "system" and "秘密转化为狼人" in log["content"]
        )
        self.assertFalse(summary["is_public"])
        self.assertEqual(summary["meta"]["awakened"], [3, 4])
        self.assertEqual(summary["meta"]["eliminated"], [1, 2])

    async def test_super_saint_revenge_is_settled_before_death_skills(self):
        engine, _ = make_engine("test-super-saint-revenge")
        engine.players = {
            1: Player(seat=1, role=Role.SUPER_SAINT, camp=Camp.GOOD, is_human=True),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD),
        }

        eliminated = await engine.eliminate_player(
            1,
            "vote",
            allow_hunter=False,
            context={"last_voter": 4},
        )

        self.assertEqual(eliminated, [1, 4])
        self.assertFalse(engine.players[4].alive)
        revenge = next(log for log in engine.logs if log["type"] == "super_saint")
        self.assertEqual(revenge["meta"]["target"], 4)

    async def test_poisoned_hunter_cannot_shoot(self):
        engine, _ = make_engine("test-poisoned-hunter")
        engine.players = {
            1: Player(seat=1, role=Role.HUNTER, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF),
        }
        hunter_calls: list[int] = []

        async def fake_hunter_action(seat):
            hunter_calls.append(seat)

        engine.hunter_action = fake_hunter_action  # type: ignore[method-assign]

        eliminated = await engine.eliminate_player(1, "poison")

        self.assertEqual(eliminated, [1])
        self.assertEqual(hunter_calls, [])

    async def test_hunter_shot_target_continues_full_lover_chain_without_transient_emit(self):
        engine, emitted = make_engine("test-hunter-followup-chain")
        engine.players = {
            1: Player(seat=1, role=Role.HUNTER, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, lover=3),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, lover=2),
        }

        async def respond(_seat, action_type, _options, timeout=120):
            self.assertEqual(action_type, "hunter")
            return {"target": 2}

        engine.wait_for_human = respond  # type: ignore[method-assign]

        eliminated = await engine.eliminate_player(1, "vote")

        self.assertEqual(eliminated, [1, 2, 3])
        self.assertFalse(engine.players[2].alive)
        self.assertFalse(engine.players[3].alive)
        self.assertEqual(emitted, [])
        settlement_targets = [
            log["meta"]["target"] for log in engine.logs if log["type"] == "settlement"
        ]
        self.assertEqual(settlement_targets, [1, 2, 3])

    async def test_wolf_king_shot_target_continues_full_lover_chain(self):
        engine, _ = make_engine("test-wolf-king-followup-chain")
        engine.players = {
            1: Player(seat=1, role=Role.WOLF_KING, camp=Camp.WOLF, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, lover=4),
            4: Player(seat=4, role=Role.SEER, camp=Camp.GOOD, lover=3),
        }

        async def respond(_seat, action_type, _options, timeout=120):
            self.assertEqual(action_type, "wolf_king")
            return {"target": 3}

        engine.wait_for_human = respond  # type: ignore[method-assign]

        eliminated = await engine.eliminate_player(1, "vote", allow_hunter=False)

        self.assertEqual(eliminated, [1, 3, 4])
        self.assertTrue(any(log["type"] == "wolf_king" for log in engine.logs))

    async def test_white_wolf_explode_target_hunter_can_shoot_through_same_queue(self):
        engine, _ = make_engine("test-white-wolf-target-hunter")
        engine.players = {
            1: Player(seat=1, role=Role.WHITE_WOLF, camp=Camp.WOLF, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF),
            3: Player(seat=3, role=Role.HUNTER, camp=Camp.GOOD, is_human=True),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD),
        }

        async def respond(_seat, action_type, _options, timeout=120):
            self.assertEqual(action_type, "hunter")
            return {"target": 4}

        engine.wait_for_human = respond  # type: ignore[method-assign]

        exploded = await engine.white_wolf_self_explode(1, 3)

        self.assertTrue(exploded)
        self.assertFalse(engine.players[1].alive)
        self.assertFalse(engine.players[3].alive)
        self.assertFalse(engine.players[4].alive)
        self.assertTrue(any(log["type"] == "hunter" for log in engine.logs))

    async def test_white_wolf_explode_lover_hunter_gets_no_death_skill(self):
        engine, _ = make_engine("test-white-wolf-lover-hunter")
        engine.players = {
            1: Player(
                seat=1,
                role=Role.WHITE_WOLF,
                camp=Camp.WOLF,
                is_human=True,
                lover=3,
            ),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF),
            3: Player(
                seat=3,
                role=Role.HUNTER,
                camp=Camp.GOOD,
                is_human=True,
                lover=1,
            ),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD),
        }
        hunter_calls: list[int] = []

        async def fake_hunter_action(seat):
            hunter_calls.append(seat)

        engine.hunter_action = fake_hunter_action  # type: ignore[method-assign]

        exploded = await engine.white_wolf_self_explode(1, 4)

        self.assertTrue(exploded)
        self.assertFalse(engine.players[1].alive)
        self.assertFalse(engine.players[3].alive)
        self.assertFalse(engine.players[4].alive)
        self.assertEqual(hunter_calls, [])

    async def test_last_wolf_king_does_not_shoot(self):
        engine, _ = make_engine("test-last-wolf-king")
        engine.players = {
            1: Player(seat=1, role=Role.WOLF_KING, camp=Camp.WOLF, is_human=True),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD),
            3: Player(seat=3, role=Role.SEER, camp=Camp.GOOD),
        }
        wait_called = False

        async def respond(_seat, _action_type, _options, timeout=120):
            nonlocal wait_called
            wait_called = True
            return {"target": 2}

        engine.wait_for_human = respond  # type: ignore[method-assign]

        eliminated = await engine.eliminate_player(1, "vote", allow_hunter=False)

        self.assertEqual(eliminated, [1])
        self.assertFalse(wait_called)
        self.assertTrue(engine.players[2].alive)
        self.assertTrue(any(log["meta"].get("action") == "skip_last_wolf" for log in engine.logs))

    async def test_duplicate_events_only_eliminate_target_once(self):
        engine, _ = make_engine("test-settlement-idempotent")
        engine.players = {
            1: Player(seat=1, role=Role.VILLAGER, camp=Camp.GOOD),
        }
        event = SettlementEvent(target=1, reason="vote", source_seat=2)

        eliminated = await engine.settle_elimination_events([event, event])

        self.assertEqual(eliminated, [1])
        settlement_logs = [log for log in engine.logs if log["type"] == "settlement"]
        self.assertEqual(len(settlement_logs), 1)
        self.assertFalse(settlement_logs[0]["is_public"])


if __name__ == "__main__":
    unittest.main()
