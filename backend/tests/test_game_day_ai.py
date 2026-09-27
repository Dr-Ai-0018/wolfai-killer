import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain import day_ai as game_day_ai
from app.domain.catalog import Camp, Role
from app.domain.engine import Player
from app.domain.day_ai import (
    build_day_speech_user_prompt,
    build_day_vote_scores,
    build_day_vote_user_prompt,
    build_llm_messages,
    build_speech_fallback,
    choose_speech_fallback,
    choose_vote_fallback,
    normalize_ai_speech,
    parse_ai_vote_response,
)


class GameDayAiTests(unittest.TestCase):
    def test_build_day_speech_user_prompt_includes_context_and_extra_info(self):
        prompt = build_day_speech_user_prompt(3, "局面摘要", "隐藏信息")

        self.assertIn("3 号玩家", prompt)
        self.assertIn("局面摘要", prompt)
        self.assertIn("隐藏信息", prompt)

    def test_build_day_vote_user_prompt_includes_context(self):
        prompt = build_day_vote_user_prompt(2, "当前投票上下文")

        self.assertIn("2 号玩家", prompt)
        self.assertIn("当前投票上下文", prompt)
        self.assertIn('{"target": 座位号整数}', prompt)

    def test_build_llm_messages_returns_system_and_user_messages(self):
        messages = build_llm_messages("sys", "user")

        self.assertEqual(messages, [{"role": "system", "content": "sys"}, {"role": "user", "content": "user"}])

    def test_parse_ai_vote_response_returns_first_valid_candidate(self):
        self.assertEqual(parse_ai_vote_response('{"target": 5, "note": "先出3"}', [3, 4]), 3)

    def test_parse_ai_vote_response_returns_none_when_no_candidate_matches(self):
        self.assertIsNone(parse_ai_vote_response('{"target": 7}', [1, 2, 3]))
        self.assertIsNone(parse_ai_vote_response(None, [1, 2, 3]))

    def test_choose_speech_fallback_handles_no_targets(self):
        self.assertIn("我是4号", choose_speech_fallback(4, []))

    def test_speech_fallback_is_deterministic_for_same_game_position(self):
        first = build_speech_fallback(3, [1, 2, 4, 5], day_count=2)
        second = build_speech_fallback(3, [5, 4, 2, 1], day_count=2)

        self.assertEqual(first, second)
        self.assertTrue(first.degraded)
        self.assertEqual(first.source, "fallback_template")

    def test_speech_fallback_varies_templates_and_targets_across_table(self):
        seats = list(range(1, 8))
        fallbacks = [
            build_speech_fallback(
                seat,
                [candidate for candidate in seats if candidate != seat],
                day_count=1,
            )
            for seat in seats
        ]

        self.assertEqual(len({fallback.fallback_template_id for fallback in fallbacks}), len(seats))
        self.assertEqual(len({fallback.fallback_target for fallback in fallbacks}), len(seats))
        self.assertNotEqual({fallback.fallback_target for fallback in fallbacks}, {1})
        self.assertTrue(all("先轻踩一下1号" not in fallback.content for fallback in fallbacks))

    def test_speech_fallback_exposes_safe_degraded_metadata(self):
        fallback = build_speech_fallback(
            2,
            [1, 3, 4],
            day_count=1,
            degraded_reason="invalid_llm_output",
        )

        self.assertEqual(
            fallback.to_log_meta(),
            {
                "speaker_kind": "ai",
                "generation_status": "degraded",
                "generation_source": "fallback_template",
                "degraded": True,
                "degraded_reason": "invalid_llm_output",
                "fallback_template_id": fallback.fallback_template_id,
                "fallback_target": fallback.fallback_target,
            },
        )

    def test_normalize_ai_speech_keeps_only_a_few_short_sentences(self):
        speech = normalize_ai_speech(
            "我是6号，先说结论我暂时不想冲3号。"
            "1号跳预言家但信息还不够，我想再听2号怎么聊。"
            "如果后面有人硬带票我会反踩。"
            "至于5号和4号我暂时都放一放。"
        )

        self.assertEqual(
            speech,
            "先说结论我暂时不想冲3号。"
            "1号跳预言家但信息还不够，我想再听2号怎么聊。"
            "如果后面有人硬带票我会反踩。",
        )

    def test_normalize_ai_speech_keeps_meaningful_role_claim(self):
        self.assertEqual(
            normalize_ai_speech("我是3号预言家，昨夜查到4号是狼人。"),
            "我是3号预言家，昨夜查到4号是狼人。",
        )

    def test_normalize_ai_speech_truncates_overlong_model_output(self):
        speech = normalize_ai_speech(
            "我是2号，先不跟着前置位直接冲票，因为现在第一天信息很少，"
            "大家都还没聊开，我更想听一下3号和5号的反应再决定今天怎么投，"
            "如果有人只会重复别人观点或者突然把一个短发言的人打死，我会更怀疑那个人。"
        )

        self.assertLessEqual(len(speech), 96)
        self.assertTrue(speech.endswith(("。", "，")))

    def test_choose_vote_fallback_prefers_top_score_above_threshold(self):
        original_choice = game_day_ai.random.choice
        game_day_ai.random.choice = lambda options: options[-1]
        try:
            target = choose_vote_fallback([2, 3, 4], {2: 1, 3: 1, 4: -3})
        finally:
            game_day_ai.random.choice = original_choice

        self.assertEqual(target, 3)

    def test_choose_vote_fallback_falls_back_to_candidate_list(self):
        original_choice = game_day_ai.random.choice
        game_day_ai.random.choice = lambda options: options[0]
        try:
            target = choose_vote_fallback([2, 3], {2: -60, 3: -70})
        finally:
            game_day_ai.random.choice = original_choice

        self.assertEqual(target, 2)

    def test_build_day_vote_scores_protects_single_claimed_power_role_for_good_camp(self):
        player = Player(seat=1, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False)
        logs = [
            {
                "type": "speech",
                "seat": 2,
                "content": "我是2号，身份是预言家。今天先听发言，先不出2号。",
                "is_public": True,
                "day": 1,
                "meta": {"claimed_role": "预言家"},
            }
        ]

        scores = build_day_vote_scores(
            player=player,
            candidates=[2, 3],
            current_votes={},
            claims={"预言家": [2]},
            logs=logs,
            day_count=1,
            total_players=6,
            get_neighbor_triplet=lambda seat: [seat - 1, seat, seat + 1],
            alive_wolf_seats=[],
        )

        self.assertLess(scores[2], scores[3])

    def test_build_day_vote_scores_seer_check_overrides_to_wolf_target(self):
        player = Player(
            seat=1,
            role=Role.SEER,
            camp=Camp.GOOD,
            is_human=False,
            seer_results={3: "狼人", 4: "好人"},
        )

        scores = build_day_vote_scores(
            player=player,
            candidates=[2, 3, 4],
            current_votes={},
            claims={},
            logs=[],
            day_count=2,
            total_players=6,
            get_neighbor_triplet=lambda seat: [seat - 1, seat, seat + 1],
            alive_wolf_seats=[],
        )

        self.assertGreater(scores[3], scores[2])
        self.assertLess(scores[4], scores[2])

    def test_build_day_vote_scores_wolf_avoids_alive_teammates(self):
        player = Player(seat=1, role=Role.WOLF, camp=Camp.WOLF, is_human=False)

        scores = build_day_vote_scores(
            player=player,
            candidates=[2, 3],
            current_votes={},
            claims={},
            logs=[],
            day_count=1,
            total_players=6,
            get_neighbor_triplet=lambda seat: [seat - 1, seat, seat + 1],
            alive_wolf_seats=[2],
        )

        self.assertLess(scores[2], scores[3])


if __name__ == "__main__":
    unittest.main()
