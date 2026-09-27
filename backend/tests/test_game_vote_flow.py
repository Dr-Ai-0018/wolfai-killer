import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.catalog import Camp, Role
from app.domain.engine import GamePhase, Player
from app.domain.vote_flow import collect_vote_round, resolve_vote_outcome


class VoteFlowEngineStub:
    def __init__(self):
        self.phase = GamePhase.VOTE
        self.day_count = 1
        self.night_count = 0
        self.players = {}
        self.logs = []
        self.restricted_voters_next_day = None
        self.human_votes = {}
        self.ai_votes = {}
        self.eliminate_calls = []
        self.scapegoat_choices = []
        self.scapegoat_was_human = None
        self.state_emits = 0
        self.rules = {"vote": {"tie_resolution": "scapegoat_or_skip", "revote_max_rounds": 2}}
        self.config = {"rules": self.rules}
        self.vote_rounds = []

    def get_rule(self, path, default=None):
        current = self.rules
        for part in path.split("."):
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                return default
        return current

    def get_alive_seats(self):
        return [seat for seat, player in self.players.items() if player.alive]

    def add_log(self, log_type, content, seat=None, is_public=True, meta=None, audience=None):
        self.logs.append(
            {
                "type": log_type,
                "content": content,
                "seat": seat,
                "is_public": is_public,
                "audience": audience,
                "meta": meta or {},
            }
        )

    async def emit_state(self):
        self.state_emits += 1

    async def wait_for_human(self, seat, action_type, options, timeout=120):
        if action_type == "last_words":
            return {"content": f"{seat}号的遗言"}
        if self.vote_rounds and action_type == "vote":
            return {"target": self.vote_rounds[0].get(seat)}
        return {"target": self.human_votes.get(seat)}

    async def generate_ai_vote(self, player, valid_targets, votes):
        if self.vote_rounds:
            value = self.vote_rounds[0].get(player.seat)
            if player.seat == max(seat for seat in self.players):
                self.vote_rounds.pop(0)
            return value
        return self.ai_votes.get(player.seat)

    async def generate_ai_last_words(self, player):
        return f"{player.seat}号的遗言"

    async def eliminate_player(self, seat, cause, allow_hunter=True, context=None):
        self.eliminate_calls.append(
            {"seat": seat, "cause": cause, "allow_hunter": allow_hunter, "context": context or {}}
        )
        self.players[seat].alive = False
        return [seat]

    def get_player_by_role(self, role):
        for player in self.players.values():
            if player.role == role and player.alive:
                return player
        return None

    async def scapegoat_choose_voters(self, scapegoat_seat, *, was_human=None):
        self.scapegoat_choices.append(scapegoat_seat)
        self.scapegoat_was_human = was_human
        self.restricted_voters_next_day = {2, 3}
        self.players[scapegoat_seat].scapegoat_allow_voters = [2, 3]
        self.add_log(
            "scapegoat_choice",
            "1号替罪羊指定下一天仅有2号、3号保有投票权。",
            seat=scapegoat_seat,
            meta={"seat": scapegoat_seat, "allowed_voters": [2, 3]},
        )
        return [2, 3]


class GameVoteFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_ai_without_valid_model_vote_abstains_instead_of_random_target(self):
        engine = VoteFlowEngineStub()
        engine.players = {
            1: Player(seat=1, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }
        engine.ai_votes = {1: None, 2: 1}

        votes, _ = await collect_vote_round(engine)

        self.assertEqual(votes, {2: 1})
        self.assertTrue(any(log["meta"].get("abstained") and log["seat"] == 1 for log in engine.logs))

    async def test_collect_vote_round_respects_restricted_voters_and_logs_skips(self):
        engine = VoteFlowEngineStub()
        engine.players = {
            1: Player(seat=1, role=Role.VILLAGER, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }
        engine.restricted_voters_next_day = {2, 3}
        engine.ai_votes = {2: 3, 3: 2}
        engine.human_votes = {1: 2}

        votes, last_voter_by_target = await collect_vote_round(engine)

        self.assertIsNone(engine.restricted_voters_next_day)
        self.assertEqual(votes, {2: 3, 3: 2})
        self.assertEqual(last_voter_by_target, {3: 2, 2: 3})
        self.assertFalse(engine.players[1].can_vote)
        self.assertTrue(any(log["meta"].get("skipped") for log in engine.logs))

    async def test_resolve_vote_outcome_eliminates_top_target_with_last_voter_context(self):
        engine = VoteFlowEngineStub()
        engine.players = {
            1: Player(seat=1, role=Role.VILLAGER, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        await resolve_vote_outcome(engine, {1: 2, 3: 2}, {2: 3})

        self.assertEqual(engine.eliminate_calls[0]["seat"], 2)
        self.assertEqual(engine.eliminate_calls[0]["context"], {"last_voter": 3})
        self.assertTrue(any(log["type"] == "eliminate" for log in engine.logs))
        self.assertEqual([log["content"] for log in engine.logs if log["type"] == "last_words"], ["2号的遗言"])

    async def test_collect_vote_round_can_forbid_lovers_voting_each_other(self):
        engine = VoteFlowEngineStub()
        engine.rules["lovers"] = {"can_vote_each_other": False}
        engine.players = {
            1: Player(seat=1, role=Role.VILLAGER, camp=Camp.GOOD, is_human=True, lover=2),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False, lover=1),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }
        engine.human_votes = {1: 2}
        engine.ai_votes = {2: 1, 3: 1}

        votes, _ = await collect_vote_round(engine)

        self.assertEqual(votes, {3: 1})

    async def test_resolve_vote_outcome_uses_scapegoat_on_tie(self):
        engine = VoteFlowEngineStub()
        engine.players = {
            1: Player(seat=1, role=Role.SCAPEGOAT, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        await resolve_vote_outcome(engine, {2: 3, 3: 2, 4: 3, 1: 2}, {2: 4, 3: 1})

        self.assertEqual(engine.eliminate_calls[0]["seat"], 1)
        self.assertEqual(engine.eliminate_calls[0]["cause"], "scapegoat")
        self.assertEqual(engine.eliminate_calls[0]["context"], {"tie_targets": [3, 2]})
        self.assertEqual(engine.scapegoat_choices, [1])
        self.assertTrue(engine.scapegoat_was_human)
        self.assertEqual([log["content"] for log in engine.logs if log["type"] == "last_words"], ["1号的遗言"])
        self.assertTrue(any(log["type"] == "scapegoat_choice" for log in engine.logs))
        self.assertTrue(any("替罪羊替死出局" in log["content"] for log in engine.logs))

    async def test_resolve_vote_outcome_revotes_on_tie_when_configured(self):
        engine = VoteFlowEngineStub()
        engine.rules["vote"]["tie_resolution"] = "revote"
        engine.players = {
            1: Player(seat=1, role=Role.VILLAGER, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            4: Player(seat=4, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }
        engine.vote_rounds = [{1: 2, 2: 3, 3: 2, 4: 2}]

        await resolve_vote_outcome(engine, {1: 2, 2: 3, 3: 2, 4: 3}, {2: 3, 3: 4})

        self.assertEqual(engine.eliminate_calls[0]["seat"], 2)
        self.assertEqual(engine.eliminate_calls[0]["cause"], "vote")
        self.assertEqual(engine.eliminate_calls[0]["context"], {"last_voter": 4, "revote": True})


if __name__ == "__main__":
    unittest.main()
