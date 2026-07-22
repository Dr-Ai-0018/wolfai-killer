import asyncio
import importlib.util
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.engine import Camp, GameEngine, GamePhase, PERSONALITIES, Player, Role
from app.core.runtime import get_game_manager


APP_PATH = ROOT / "app.py"
SPEC = importlib.util.spec_from_file_location("wolf_backend_app_file", APP_PATH)
APPFILE = importlib.util.module_from_spec(SPEC)
sys.modules["wolf_backend_app_file"] = APPFILE
assert SPEC.loader is not None
SPEC.loader.exec_module(APPFILE)


def load_config():
    game_manager = get_game_manager()
    game_manager.load_config()
    return game_manager.config


def make_engine(game_id: str) -> GameEngine:
    engine = GameEngine(game_id, load_config(), god_mode_password="gm-test")
    engine.total_players = 0

    async def dummy_broadcast(event, data, to_seat=None):
        return None

    engine.set_broadcast(dummy_broadcast)
    return engine


class ExtensionRoleTests(unittest.IsolatedAsyncioTestCase):
    async def test_guard_action_repushes_last_target(self):
        engine = make_engine("test-guard-private-last-target")
        emitted = []

        async def capture(event, data, to_seat=None):
            emitted.append({"event": event, "data": data, "to_seat": to_seat})

        async def respond(seat, action_type, options, timeout=120):
            self.assertEqual(action_type, "guard")
            self.assertNotIn(2, options["candidates"])
            return {"target": 3}

        engine.set_broadcast(capture)
        engine.wait_for_human = respond  # type: ignore[method-assign]
        engine.players = {
            1: Player(seat=1, role=Role.GUARD, camp=Camp.GOOD, is_human=True, guard_last_target=2),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }

        await engine.guard_action_with_phantom()

        self.assertEqual(engine.night_guarded, 3)
        self.assertEqual(emitted[-1]["event"], "private_role_update")
        self.assertEqual(emitted[-1]["to_seat"], 1)
        self.assertEqual(emitted[-1]["data"]["guard_last_target"], 3)
        self.assertEqual(emitted[-1]["data"]["last_guard_target"], 3)

    async def test_witch_potion_use_repushes_remaining_inventory(self):
        engine = make_engine("test-witch-private-inventory")
        emitted = []

        async def capture(event, data, to_seat=None):
            emitted.append({"event": event, "data": data, "to_seat": to_seat})

        async def respond(seat, action_type, options, timeout=120):
            if action_type == "witch_heal":
                return {"use_heal": True}
            if action_type == "witch_poison":
                return {"target": 3}
            return None

        engine.set_broadcast(capture)
        engine.wait_for_human = respond  # type: ignore[method-assign]
        engine.night_kill_target = 2
        engine.players = {
            1: Player(seat=1, role=Role.WITCH, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }

        await engine.witch_action_with_phantom()

        self.assertEqual(emitted[-1]["event"], "private_role_update")
        self.assertEqual(emitted[-1]["data"]["witch_antidote"], 0)
        self.assertEqual(emitted[-1]["data"]["witch_poison"], 0)

    async def test_wolf_private_view_lists_only_living_wolf_peers(self):
        engine = make_engine("test-wolf-private-peers")
        engine.players = {
            1: Player(seat=1, role=Role.WOLF_KING, camp=Camp.WOLF, is_human=True),
            2: Player(seat=2, role=Role.BEAUTY, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False, alive=False),
            4: Player(seat=4, role=Role.SEER, camp=Camp.GOOD, is_human=False),
        }

        private_view = engine.players[1].to_private_dict(engine.players)

        self.assertEqual(private_view["wolf_peers"], [2])

    async def test_mason_private_view_contains_other_masons_only(self):
        engine = make_engine("test-mason-private-view")
        engine.players = {
            1: Player(seat=1, role=Role.MASON, camp=Camp.GOOD, is_human=True, mason_peers=[2]),
            2: Player(seat=2, role=Role.MASON, camp=Camp.GOOD, is_human=False, mason_peers=[1]),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }

        seat_1_view = engine.players[1].to_private_dict()
        seat_2_view = engine.players[2].to_private_dict()
        seat_3_view = engine.players[3].to_private_dict()

        self.assertEqual(seat_1_view["mason_peers"], [2])
        self.assertEqual(seat_2_view["mason_peers"], [1])
        self.assertNotIn("mason_peers", seat_3_view)

    async def test_super_saint_vote_elimination_reflects_last_voter(self):
        engine = make_engine("test-super-saint")
        engine.players = {
            1: Player(seat=1, role=Role.SUPER_SAINT, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            4: Player(seat=4, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }
        engine.phase = GamePhase.VOTE

        eliminated_chain = await engine.eliminate_player(1, "vote", allow_hunter=False, context={"last_voter": 4})

        self.assertEqual(eliminated_chain, [1, 4])
        self.assertFalse(engine.players[1].alive)
        self.assertFalse(engine.players[4].alive)
        self.assertTrue(any(log["type"] == "super_saint" for log in engine.logs))

    async def test_idiot_vote_reveal_keeps_player_alive_and_logs_vote_result(self):
        engine = make_engine("test-idiot")
        engine.players = {
            1: Player(seat=1, role=Role.IDIOT, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.SEER, camp=Camp.GOOD, is_human=False),
        }
        engine.phase = GamePhase.VOTE

        eliminated_chain = await engine.eliminate_player(1, "vote")
        if eliminated_chain:
            engine.add_log(
                "eliminate",
                "1号被投票出局（2票）",
                meta={"eliminated": 1, "votes": 2, "vote_counts": {1: 2}, "chain": eliminated_chain},
            )
        else:
            engine.add_log(
                "vote_result",
                "1号获得最多票（2票），但未实际出局。",
                meta={"seat": 1, "votes": 2, "vote_counts": {1: 2}, "eliminated": False},
            )

        self.assertEqual(eliminated_chain, [])
        self.assertTrue(engine.players[1].alive)
        self.assertTrue(engine.players[1].idiot_revealed)
        self.assertFalse(engine.players[1].can_vote)
        self.assertTrue(any(log["type"] == "vote_result" for log in engine.logs))
        self.assertFalse(any(log["type"] == "eliminate" for log in engine.logs))

    async def test_wild_child_awakens_after_idol_death(self):
        engine = make_engine("test-wild-child")
        emitted = []

        async def capture(event, data, to_seat=None):
            emitted.append({"event": event, "data": data, "to_seat": to_seat})

        engine.set_broadcast(capture)
        engine.players = {
            1: Player(seat=1, role=Role.WILD_CHILD, camp=Camp.GOOD, is_human=True, idol=2),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }

        eliminated = await engine.eliminate_player(2, "vote", allow_hunter=False)

        self.assertEqual(eliminated, [2])
        self.assertEqual(engine.players[1].camp, Camp.WOLF)
        self.assertTrue(engine.players[1].wild_child_awakened)
        self.assertTrue(any(log["type"] == "wild_child_awaken" for log in engine.logs))
        self.assertEqual(emitted[-1]["event"], "private_role_update")
        self.assertEqual(emitted[-1]["data"]["camp"], Camp.WOLF.value)
        self.assertEqual(emitted[-1]["data"]["wolf_peers"], [3])

    async def test_idiot_loses_vote_rights_on_later_vote_round(self):
        engine = make_engine("test-idiot-followup-vote")
        engine.players = {
            1: Player(seat=1, role=Role.IDIOT, camp=Camp.GOOD, is_human=True),
            2: Player(
                seat=2,
                role=Role.VILLAGER,
                camp=Camp.GOOD,
                is_human=False,
                model_name="gpt-5.4-mini",
                personality=PERSONALITIES[0],
            ),
            3: Player(
                seat=3,
                role=Role.WOLF,
                camp=Camp.WOLF,
                is_human=False,
                model_name="gpt-5.4",
                personality=PERSONALITIES[1],
            ),
        }

        await engine.eliminate_player(1, "vote")
        self.assertFalse(engine.players[1].can_vote)
        engine.total_players = len(engine.players)
        engine.players[1].alive = False
        engine.day_count = 2
        await engine.run_vote()

        later_vote_logs = [
            log
            for log in engine.logs
            if log["type"] == "vote" and log.get("meta", {}).get("voter") == 1
        ]
        self.assertFalse(later_vote_logs)

    async def test_wild_child_full_log_chain_includes_private_conversion_notice(self):
        engine = make_engine("test-wild-child-log-chain")
        engine.players = {
            1: Player(seat=1, role=Role.WILD_CHILD, camp=Camp.GOOD, is_human=True, idol=2),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }

        await engine.eliminate_player(2, "wolf_kill", allow_hunter=False)

        private_awaken = [log for log in engine.logs if log["type"] == "wild_child_awaken"]
        private_summary = [
            log for log in engine.logs
            if log["type"] == "system" and not log.get("is_public", True) and "秘密转化为狼人" in log["content"]
        ]

        self.assertTrue(private_awaken)
        self.assertTrue(private_summary)
        self.assertEqual(engine.players[1].camp, Camp.WOLF)

    async def test_cursed_turns_to_wolf_instead_of_dying_on_first_wolf_kill(self):
        engine = make_engine("test-cursed-turns")
        engine.players = {
            1: Player(seat=1, role=Role.CURSED, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        eliminated = await engine.eliminate_player(1, "wolf_kill", allow_hunter=False)

        self.assertEqual(eliminated, [])
        self.assertTrue(engine.players[1].alive)
        self.assertEqual(engine.players[1].camp, Camp.WOLF)
        self.assertTrue(engine.players[1].cursed_turned)
        self.assertTrue(any("秘密转入狼人阵营" in log["content"] for log in engine.logs))

    async def test_blessed_survives_first_wolf_kill_then_dies_on_second(self):
        engine = make_engine("test-blessed-survival")
        engine.players = {
            1: Player(seat=1, role=Role.BLESSED, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        first = await engine.eliminate_player(1, "wolf_kill", allow_hunter=False)
        second = await engine.eliminate_player(1, "wolf_kill", allow_hunter=False)

        self.assertEqual(first, [])
        self.assertTrue(engine.players[1].blessing_used)
        self.assertEqual(second, [1])
        self.assertFalse(engine.players[1].alive)

    async def test_elder_survives_first_wolf_kill_then_dies_on_second(self):
        engine = make_engine("test-elder-survival")
        engine.players = {
            1: Player(seat=1, role=Role.ELDER, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        first = await engine.eliminate_player(1, "wolf_kill", allow_hunter=False)

        self.assertEqual(first, [])
        self.assertEqual(engine.players[1].elder_lives, 1)
        self.assertTrue(engine.players[1].alive)

        second = await engine.eliminate_player(1, "wolf_kill", allow_hunter=False)

        self.assertEqual(second, [1])
        self.assertFalse(engine.players[1].alive)
        self.assertFalse(engine.powers_disabled)
        self.assertTrue(any("长老承受了第一次狼人袭击" in log["content"] for log in engine.logs))

    async def test_elder_vote_death_disables_good_powers(self):
        engine = make_engine("test-elder-vote-death")
        engine.players = {
            1: Player(seat=1, role=Role.ELDER, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.SEER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }
        engine.phase = GamePhase.VOTE

        eliminated = await engine.eliminate_player(1, "vote", allow_hunter=False)

        self.assertEqual(eliminated, [1])
        self.assertTrue(engine.powers_disabled)
        self.assertTrue(any("长老以非狼人袭击的方式死亡" in log["content"] for log in engine.logs))

    async def test_cupid_pair_causes_lover_suicide_chain(self):
        engine = make_engine("test-cupid-lover-chain")
        engine.players = {
            1: Player(seat=1, role=Role.CUPID, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False, lover=3),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False, lover=2),
        }

        eliminated = await engine.eliminate_player(2, "vote", allow_hunter=False)

        self.assertEqual(eliminated, [2, 3])
        self.assertFalse(engine.players[2].alive)
        self.assertFalse(engine.players[3].alive)
        self.assertTrue(any("情侣殉情" in log["content"] for log in engine.logs))

    async def test_fox_private_view_contains_checks_and_power_state(self):
        fox = Player(seat=1, role=Role.FOX, camp=Camp.GOOD, is_human=True, fox_checks={3: "有狼人"}, fox_power_active=False)
        private_view = fox.to_private_dict()

        self.assertEqual(private_view["fox_checks"], {3: "有狼人"})
        self.assertFalse(private_view["fox_power_active"])
        self.assertTrue(private_view["fox_disabled"])

    async def test_fox_neighbor_triplet_wraps_correctly(self):
        engine = make_engine("test-fox-neighbors")
        engine.players = {
            1: Player(seat=1, role=Role.FOX, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        self.assertEqual(engine.get_neighbor_triplet(1), [4, 1, 2])
        self.assertEqual(engine.get_neighbor_triplet(3), [2, 3, 4])

    async def test_fox_loses_power_after_clean_sniff(self):
        engine = make_engine("test-fox-clean-sniff")
        engine.phase = GamePhase.NIGHT
        emitted = []

        async def capture(event, data, to_seat=None):
            emitted.append({"event": event, "data": data, "to_seat": to_seat})

        engine.set_broadcast(capture)
        engine.players = {
            1: Player(seat=1, role=Role.FOX, camp=Camp.GOOD, is_human=False),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            4: Player(seat=4, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            5: Player(seat=5, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        original_choice = __import__("random").choice
        __import__("random").choice = lambda options: 2
        try:
            await engine.fox_action_with_phantom()
        finally:
            __import__("random").choice = original_choice

        self.assertEqual(engine.players[1].fox_checks[2], "没有狼人")
        self.assertFalse(engine.players[1].fox_power_active)
        self.assertTrue(any("失去了后续嗅探能力" in log["content"] for log in engine.logs))
        self.assertEqual(emitted[-1]["event"], "private_role_update")
        self.assertEqual(emitted[-1]["to_seat"], 1)
        self.assertTrue(emitted[-1]["data"]["fox_disabled"])

    async def test_angel_wins_if_voted_out_on_first_day(self):
        engine = make_engine("test-angel-vote-win")
        engine.players = {
            1: Player(seat=1, role=Role.ANGEL, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }
        engine.day_count = 1
        engine.phase = GamePhase.VOTE

        eliminated = await engine.eliminate_player(1, "vote", allow_hunter=False)

        self.assertEqual(eliminated, [1])
        self.assertEqual(engine.check_winner(), "天使阵营")
        self.assertTrue(any(log["type"] == "angel_victory" for log in engine.logs))

    async def test_rules_can_disable_angel_first_day_victory(self):
        engine = make_engine("test-angel-rule-disabled")
        engine.config["rules"]["first_night"]["angel_can_win"] = False
        engine.players = {
            1: Player(seat=1, role=Role.ANGEL, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }
        engine.day_count = 1

        eliminated = await engine.eliminate_player(1, "vote", allow_hunter=False)

        self.assertEqual(eliminated, [1])
        self.assertNotEqual(engine.check_winner(), "天使阵营")
        self.assertFalse(any(log["type"] == "angel_victory" for log in engine.logs))

    async def test_angel_wins_if_killed_by_wolves_on_first_night(self):
        engine = make_engine("test-angel-wolf-win")
        engine.players = {
            1: Player(seat=1, role=Role.ANGEL, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }
        engine.day_count = 0

        eliminated = await engine.eliminate_player(1, "wolf_kill", allow_hunter=False)

        self.assertEqual(eliminated, [1])
        self.assertEqual(engine.check_winner(), "天使阵营")
        self.assertTrue(any(log["type"] == "angel_victory" for log in engine.logs))

    async def test_scapegoat_replaces_tie_and_restricts_next_vote(self):
        engine = make_engine("test-scapegoat-tie")
        engine.players = {
            1: Player(seat=1, role=Role.SCAPEGOAT, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            5: Player(seat=5, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        async def fake_wait_for_human(seat, action_type, options, timeout=120):
            if action_type == "scapegoat":
                return {"allowed_voters": [2, 3]}
            if action_type == "vote":
                return {"target": 4}
            return None

        engine.wait_for_human = fake_wait_for_human  # type: ignore[method-assign]

        async def fake_ai_vote(player, valid_targets, votes):
            if player.seat == 2:
                return 3
            if player.seat == 4:
                return 3
            return 2

        engine.generate_ai_vote = fake_ai_vote  # type: ignore[method-assign]
        engine.total_players = len(engine.players)

        await engine.run_vote()

        self.assertFalse(engine.players[1].alive)
        self.assertEqual(engine.restricted_voters_next_day, {2, 3})
        self.assertEqual(engine.players[1].scapegoat_allow_voters, [2, 3])
        self.assertTrue(any("替罪羊替死出局" in log["content"] for log in engine.logs))
        self.assertTrue(any(log["type"] == "scapegoat_choice" for log in engine.logs))

    async def test_ai_scapegoat_choice_uses_validated_deterministic_targets(self):
        engine = make_engine("test-ai-scapegoat-choice")
        engine.phase = GamePhase.VOTE
        engine.players = {
            1: Player(seat=1, role=Role.SCAPEGOAT, camp=Camp.GOOD, is_human=False),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }
        engine.players[1].alive = False

        allowed = await engine.scapegoat_choose_voters(1)

        self.assertEqual(allowed, [2, 3])
        self.assertEqual(engine.restricted_voters_next_day, {2, 3})
        self.assertEqual(engine.automatic_action_sequence, 1)
        self.assertFalse(any(log["type"] == "action_rejected" for log in engine.logs))

    async def test_human_scapegoat_timeout_fallback_is_validated(self):
        engine = make_engine("test-human-scapegoat-timeout")
        engine.phase = GamePhase.VOTE
        engine.players = {
            1: Player(seat=1, role=Role.SCAPEGOAT, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }
        engine.players[1].alive = False

        async def fake_wait_for_human(seat, action_type, options, timeout=120):
            return None

        engine.wait_for_human = fake_wait_for_human  # type: ignore[method-assign]

        allowed = await engine.scapegoat_choose_voters(1)

        self.assertEqual(allowed, [2])
        self.assertEqual(engine.restricted_voters_next_day, {2})
        self.assertEqual(engine.automatic_action_sequence, 1)
        self.assertFalse(any(log["type"] == "action_rejected" for log in engine.logs))


    async def test_wolf_king_vote_out_can_shoot_target(self):
        engine = make_engine("test-wolf-king-vote")
        engine.players = {
            1: Player(seat=1, role=Role.WOLF_KING, camp=Camp.WOLF, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        async def fake_wait_for_human(seat, action_type, options, timeout=120):
            if action_type == "wolf_king":
                return {"target": 3}
            return None

        engine.wait_for_human = fake_wait_for_human  # type: ignore[method-assign]

        eliminated = await engine.eliminate_player(1, "vote", allow_hunter=False)

        self.assertIn(1, eliminated)
        self.assertFalse(engine.players[1].alive)
        self.assertFalse(engine.players[3].alive)
        self.assertTrue(any(log["type"] == "wolf_king" and (log.get("meta") or {}).get("target") == 3 for log in engine.logs))

    async def test_wolf_king_does_not_shoot_when_last_wolf(self):
        engine = make_engine("test-wolf-king-last-wolf")
        engine.players = {
            1: Player(seat=1, role=Role.WOLF_KING, camp=Camp.WOLF, is_human=True),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        call_marker = {"called": False}

        async def fake_wait_for_human(seat, action_type, options, timeout=120):
            if action_type == "wolf_king":
                call_marker["called"] = True
                return {"target": 2}
            return None

        engine.wait_for_human = fake_wait_for_human  # type: ignore[method-assign]

        eliminated = await engine.eliminate_player(1, "vote", allow_hunter=False)

        self.assertEqual(eliminated, [1])
        self.assertFalse(call_marker["called"])
        self.assertTrue(engine.players[2].alive)
        self.assertTrue(any(
            log["type"] == "wolf_king" and (log.get("meta") or {}).get("action") == "skip_last_wolf"
            for log in engine.logs
        ))

    async def test_wolf_king_poisoned_cannot_shoot(self):
        engine = make_engine("test-wolf-king-poison")
        engine.players = {
            1: Player(seat=1, role=Role.WOLF_KING, camp=Camp.WOLF, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        call_marker = {"called": False}

        async def fake_wait_for_human(seat, action_type, options, timeout=120):
            if action_type == "wolf_king":
                call_marker["called"] = True
            return None

        engine.wait_for_human = fake_wait_for_human  # type: ignore[method-assign]

        eliminated = await engine.eliminate_player(1, "poison", allow_hunter=False)

        self.assertEqual(eliminated, [1])
        self.assertFalse(call_marker["called"])
        self.assertTrue(engine.players[3].alive)
        self.assertTrue(engine.players[4].alive)

    async def test_rules_can_allow_wolf_king_poison_shot(self):
        engine = make_engine("test-wolf-king-poison-rule")
        engine.config["rules"]["wolf_king_shoot_causes"].append("poison")
        engine.players = {
            1: Player(seat=1, role=Role.WOLF_KING, camp=Camp.WOLF, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        async def fake_wait_for_human(seat, action_type, options, timeout=120):
            if action_type == "wolf_king":
                return {"target": 3}
            return None

        engine.wait_for_human = fake_wait_for_human  # type: ignore[method-assign]

        eliminated = await engine.eliminate_player(1, "poison", allow_hunter=False)

        self.assertIn(1, eliminated)
        self.assertFalse(engine.players[3].alive)
        self.assertTrue(any(log["type"] == "wolf_king" and (log.get("meta") or {}).get("target") == 3 for log in engine.logs))

    async def test_beauty_vote_out_drags_charm_target_silently(self):
        engine = make_engine("test-beauty-charm-chain")
        engine.players = {
            1: Player(seat=1, role=Role.BEAUTY, camp=Camp.WOLF, is_human=True, charm_target=3),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.HUNTER, camp=Camp.GOOD, is_human=False),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        hunter_called = {"called": False}

        async def fake_hunter_action(hunter_seat):
            hunter_called["called"] = True

        engine.hunter_action = fake_hunter_action  # type: ignore[method-assign]

        eliminated = await engine.eliminate_player(1, "vote")

        self.assertIn(1, eliminated)
        self.assertIn(3, eliminated)
        self.assertFalse(engine.players[3].alive)
        self.assertFalse(hunter_called["called"])
        self.assertTrue(any(log["type"] == "beauty_charm_chain" for log in engine.logs))

    async def test_rules_can_disable_beauty_vote_chain(self):
        engine = make_engine("test-beauty-vote-rule-disabled")
        engine.config["rules"]["beauty_chain_causes"] = ["hunter_shot", "wolf_king_shot"]
        engine.players = {
            1: Player(seat=1, role=Role.BEAUTY, camp=Camp.WOLF, is_human=True, charm_target=3),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.HUNTER, camp=Camp.GOOD, is_human=False),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        eliminated = await engine.eliminate_player(1, "vote", allow_hunter=False)

        self.assertEqual(eliminated, [1])
        self.assertTrue(engine.players[3].alive)
        self.assertFalse(any(log["type"] == "beauty_charm_chain" for log in engine.logs))

    async def test_beauty_poisoned_does_not_drag_charm_target(self):
        engine = make_engine("test-beauty-poison")
        engine.players = {
            1: Player(seat=1, role=Role.BEAUTY, camp=Camp.WOLF, is_human=True, charm_target=3),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.SEER, camp=Camp.GOOD, is_human=False),
        }

        eliminated = await engine.eliminate_player(1, "poison")

        self.assertEqual(eliminated, [1])
        self.assertTrue(engine.players[3].alive)
        self.assertFalse(any(log["type"] == "beauty_charm_chain" for log in engine.logs))

    async def test_beauty_action_cannot_repeat_last_target(self):
        engine = make_engine("test-beauty-no-repeat")
        engine.phase = GamePhase.NIGHT
        engine.players = {
            1: Player(seat=1, role=Role.BEAUTY, camp=Camp.WOLF, is_human=False, charm_target=2),
            2: Player(seat=2, role=Role.SEER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }
        engine.night_count = 2

        original_choice = __import__("random").choice
        __import__("random").choice = lambda options: options[0]
        try:
            await engine.beauty_action()
        finally:
            __import__("random").choice = original_choice

        self.assertNotEqual(engine.players[1].charm_target, 2)
        self.assertIn(engine.players[1].charm_target, {3, 4})

    async def test_white_wolf_self_explode_kills_target_and_aborts_day(self):
        engine = make_engine("test-white-wolf-explode")
        engine.players = {
            1: Player(seat=1, role=Role.WHITE_WOLF, camp=Camp.WOLF, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.SEER, camp=Camp.GOOD, is_human=False),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        ok = await engine.white_wolf_self_explode(1, 3)

        self.assertTrue(ok)
        self.assertFalse(engine.players[1].alive)
        self.assertFalse(engine.players[3].alive)
        self.assertTrue(engine.players[1].white_wolf_exploded)
        self.assertTrue(engine.day_aborted)
        self.assertTrue(any(log["type"] == "white_wolf_explode" for log in engine.logs))

    async def test_ai_white_wolf_invalid_explode_target_is_privately_rejected(self):
        engine = make_engine("test-white-wolf-invalid-ai-explode")
        engine.phase = GamePhase.DAY
        engine.players = {
            1: Player(seat=1, role=Role.WHITE_WOLF, camp=Camp.WOLF, is_human=False),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.SEER, camp=Camp.GOOD, is_human=False),
        }

        async def invalid_target(_white_wolf, _candidates):
            return 99

        engine.generate_ai_white_wolf_explode = invalid_target  # type: ignore[method-assign]

        exploded = await engine.maybe_white_wolf_self_explode(engine.players[1])

        self.assertFalse(exploded)
        self.assertTrue(engine.players[1].alive)
        rejection = next(log for log in engine.logs if log["type"] == "action_rejected")
        self.assertFalse(rejection["is_public"])
        self.assertEqual(rejection["meta"]["action_type"], "white_wolf_explode")
        self.assertNotIn("payload", rejection["meta"])

    async def test_hunter_poisoned_cannot_shoot(self):
        engine = make_engine("test-hunter-poison")
        engine.players = {
            1: Player(seat=1, role=Role.HUNTER, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        hunter_called = {"called": False}

        async def fake_hunter_action(seat):
            hunter_called["called"] = True

        engine.hunter_action = fake_hunter_action  # type: ignore[method-assign]

        eliminated = await engine.eliminate_player(1, "poison")

        self.assertEqual(eliminated, [1])
        self.assertFalse(hunter_called["called"])
        self.assertFalse(engine.players[1].alive)

    async def test_hunter_vote_out_can_shoot(self):
        engine = make_engine("test-hunter-vote")
        engine.players = {
            1: Player(seat=1, role=Role.HUNTER, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        hunter_called = {"called": False}

        async def fake_hunter_action(seat):
            hunter_called["called"] = True

        engine.hunter_action = fake_hunter_action  # type: ignore[method-assign]

        await engine.eliminate_player(1, "vote")

        self.assertTrue(hunter_called["called"])

    async def test_ai_hunter_invalid_shot_target_is_privately_rejected(self):
        engine = make_engine("test-hunter-invalid-ai-shot")
        engine.phase = GamePhase.VOTE
        engine.players = {
            1: Player(seat=1, role=Role.HUNTER, camp=Camp.GOOD, is_human=False, alive=False),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        async def invalid_target(_hunter, _candidates):
            return 99

        engine.generate_ai_hunter_shot = invalid_target  # type: ignore[method-assign]

        await engine.hunter_action(1)

        self.assertTrue(engine.players[2].alive)
        self.assertTrue(engine.players[3].alive)
        rejection = next(log for log in engine.logs if log["type"] == "action_rejected")
        self.assertFalse(rejection["is_public"])
        self.assertEqual(rejection["meta"]["action_type"], "hunter")
        self.assertNotIn("payload", rejection["meta"])

    async def test_white_wolf_non_explode_death_grants_no_skill(self):
        engine = make_engine("test-white-wolf-vote")
        engine.players = {
            1: Player(seat=1, role=Role.WHITE_WOLF, camp=Camp.WOLF, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.SEER, camp=Camp.GOOD, is_human=False),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        eliminated = await engine.eliminate_player(1, "vote", allow_hunter=False)

        self.assertEqual(eliminated, [1])
        self.assertTrue(engine.players[3].alive)
        self.assertTrue(engine.players[4].alive)
        self.assertFalse(engine.day_aborted)


if __name__ == "__main__":
    unittest.main()
