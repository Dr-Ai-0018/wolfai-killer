"""验证：当 LLMClient 抛错时，engine.call_llm 写 llm_failure 日志并返回 None。

这是 fail-loud 铁律的回归测试：
项目里不能再出现"LLM 静默失败 → random 兜底 → 复盘以为是模型决策"的链路。
"""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from unittest import mock
from unittest.mock import AsyncMock

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.services.llm_client import LLMHttpError, LLMResult, LLMTimeoutError  # noqa: E402
from app.domain.catalog import Camp, PERSONALITIES, Role  # noqa: E402
from app.domain.day_ai import SpeechGeneration  # noqa: E402
from app.domain.engine import GameEngine, GamePhase, Player  # noqa: E402


def _build_engine() -> GameEngine:
    engine = GameEngine(
        "test-llm-failure",
        {"api": {"base_url": "https://example.test", "api_key": "sk-test", "default_timeout": 5}},
    )
    engine.players[1] = Player(
        seat=1, role=Role.WOLF, camp=Camp.WOLF, is_human=False,
        model_name="gpt-test", personality=PERSONALITIES[0],
    )
    return engine


class EngineLLMFailureLogTests(unittest.TestCase):
    def test_first_night_ai_choices_use_model_output_and_invalid_choice_is_audited(self):
        engine = _build_engine()
        engine.players[1].role = Role.CUPID
        engine.call_llm = AsyncMock(side_effect=['{"pair": [2, 3]}', '{"target": 9}'])

        pair = asyncio.run(engine.generate_ai_cupid_pair(engine.players[1], [1, 2, 3]))
        engine.players[1].role = Role.WILD_CHILD
        idol = asyncio.run(engine.generate_ai_wild_child_idol(engine.players[1], [2, 3]))

        self.assertEqual(pair, [2, 3])
        self.assertIsNone(idol)
        self.assertEqual(engine.call_llm.await_count, 2)
        audit = next(log for log in engine.logs if log["type"] == "ai_action_abstain")
        self.assertEqual(audit["meta"]["cache_namespace"], "first-night-wild-child")

    def test_guard_without_model_target_does_not_randomly_protect_a_seat(self):
        engine = _build_engine()
        engine.players[1].role = Role.GUARD
        engine.players[2] = Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD,
                                   is_human=False, model_name="gpt-test",
                                   personality=PERSONALITIES[1])
        engine.call_llm = AsyncMock(return_value=None)

        target = asyncio.run(engine.generate_ai_guard_action(engine.players[1], [1, 2]))

        self.assertIsNone(target)
        audit = next(log for log in engine.logs if log["type"] == "ai_action_abstain")
        self.assertEqual(audit["meta"]["cache_namespace"], "night-guard")
        self.assertEqual(audit["audience"], [{"type": "god"}])

    def test_invalid_ai_vote_abstains_with_god_only_audit(self):
        engine = _build_engine()
        engine.players[2] = Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD,
                                   is_human=False, model_name="gpt-test",
                                   personality=PERSONALITIES[1])
        engine.call_llm = AsyncMock(return_value='{"target": 9, "note": "先出2"}')

        target = asyncio.run(engine.generate_ai_vote(engine.players[1], [2], {}))

        self.assertIsNone(target)
        audit = next(log for log in engine.logs if log["type"] == "ai_vote_abstain")
        self.assertEqual(audit["meta"]["reason"], "invalid_llm_output")
        self.assertEqual(audit["audience"], [{"type": "god"}])

    def test_engines_share_process_llm_runtime(self):
        config = {
            "api": {
                "base_url": "https://example.test",
                "api_key": "sk-test",
                "max_concurrent_requests": 2,
                "circuit_breaker": {
                    "failure_threshold": 3,
                    "cooldown_seconds": 12,
                    "half_open_max_probes": 1,
                },
            }
        }
        first = GameEngine("shared-runtime-1", config)
        second = GameEngine("shared-runtime-2", config)

        self.assertIs(first.llm_client.runtime, second.llm_client.runtime)
        self.assertEqual(first.llm_client.runtime.max_concurrent_requests, 2)
        self.assertEqual(first.llm_client.runtime.circuit_failure_threshold, 3)

    def test_environment_fallback_is_active_only_when_url_and_key_are_available(self):
        config = {
            "api": {
                "api_key": "sk-primary",
                "fallbacks": [{
                    "id": "secondary",
                    "label": "Secondary",
                    "base_url_ref": "TEST_GAME_FALLBACK_URL",
                    "api_key_ref": "TEST_GAME_FALLBACK_KEY",
                    "priority": 10,
                    "active": True,
                }],
            }
        }
        with mock.patch.dict(
            os.environ,
            {
                "TEST_GAME_FALLBACK_URL": "https://secondary.example/v1",
                "TEST_GAME_FALLBACK_KEY": "sk-secondary",
            },
            clear=False,
        ):
            engine = GameEngine("fallback-enabled", config)

        self.assertEqual([endpoint.id for endpoint in engine.llm_client.endpoints], ["primary", "secondary"])
        self.assertEqual(engine.llm_client.endpoints[1].base_url, "https://secondary.example/v1")
        self.assertNotIn("sk-secondary", repr(config))

    def test_incomplete_primary_is_excluded_when_fallback_is_routable(self):
        config = {
            "models": ["gpt-test"],
            "api": {
                "primary": {
                    "base_url": "https://primary.example/v1",
                    "api_key_ref": "TEST_MISSING_PRIMARY_KEY",
                    "priority": 20,
                    "active": True,
                },
                "fallbacks": [{
                    "id": "secondary",
                    "label": "Secondary",
                    "base_url_ref": "TEST_ONLY_FALLBACK_URL",
                    "api_key_ref": "TEST_ONLY_FALLBACK_KEY",
                    "priority": 10,
                    "active": True,
                }],
            },
        }
        with mock.patch.dict(
            os.environ,
            {
                "TEST_ONLY_FALLBACK_URL": "https://secondary.example/v1",
                "TEST_ONLY_FALLBACK_KEY": "sk-secondary",
            },
            clear=False,
        ):
            os.environ.pop("TEST_MISSING_PRIMARY_KEY", None)
            engine = GameEngine("fallback-only", config)

        self.assertEqual(
            [endpoint.id for endpoint in engine.llm_client.endpoints],
            ["secondary"],
        )
        self.assertEqual(engine.llm_client.endpoints[0].priority, 10)

    def test_timeout_writes_llm_failure_log(self):
        engine = _build_engine()
        engine.llm_client.complete_with_retry = AsyncMock(
            side_effect=LLMTimeoutError("slow"))

        result = asyncio.run(engine.call_llm(
            engine.players[1],
            [{"role": "user", "content": "hi"}],
            cache_namespace="night-wolf",
        ))

        self.assertIsNone(result)
        failures = [log for log in engine.logs if log.get("type") == "llm_failure"]
        self.assertEqual(len(failures), 1, "应当恰好一条 llm_failure 日志")
        meta = failures[0]["meta"]
        self.assertEqual(meta["seat"], 1)
        self.assertEqual(meta["model"], "gpt-test")
        self.assertEqual(meta["cache_namespace"], "night-wolf")
        self.assertEqual(meta["error_type"], "LLMTimeoutError")
        self.assertEqual(failures[0]["audience"], [{"type": "god"}])

    def test_http_error_records_status_code(self):
        engine = _build_engine()
        engine.llm_client.complete_with_retry = AsyncMock(
            side_effect=LLMHttpError(503, "overloaded"))

        result = asyncio.run(engine.call_llm(
            engine.players[1],
            [{"role": "user", "content": "hi"}],
            cache_namespace="night-seer",
        ))

        self.assertIsNone(result)
        failures = [log for log in engine.logs if log.get("type") == "llm_failure"]
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]["meta"]["status_code"], 503)
        self.assertEqual(failures[0]["meta"]["error_type"], "LLMHttpError")
        self.assertEqual(failures[0]["audience"], [{"type": "god"}])

    def test_success_writes_llm_trace_not_failure(self):
        engine = _build_engine()
        engine.llm_client.complete_with_retry = AsyncMock(return_value=LLMResult(
            text="pick 3",
            input_tokens=20, output_tokens=2, cached_tokens=10,
            prompt_cache_key="wolf-deadbeef",
        ))

        result = asyncio.run(engine.call_llm(
            engine.players[1],
            [{"role": "system", "content": "be terse"}, {"role": "user", "content": "?"}],
            cache_namespace="night-wolf",
        ))

        self.assertEqual(result, "pick 3")
        failures = [log for log in engine.logs if log.get("type") == "llm_failure"]
        traces = [log for log in engine.logs if log.get("type") == "llm_trace"]
        self.assertEqual(failures, [])
        self.assertEqual(len(traces), 1)
        meta = traces[0]["meta"]
        self.assertEqual(meta["input_tokens"], 20)
        self.assertEqual(meta["output_tokens"], 2)
        self.assertEqual(meta["cached_tokens"], 10)
        self.assertEqual(meta["prompt_cache_key"], "wolf-deadbeef")
        self.assertEqual(traces[0]["audience"], [{"type": "god"}])

    def test_ai_speech_success_is_marked_as_normal_llm_output(self):
        engine = _build_engine()
        engine.players[2] = Player(
            seat=2,
            role=Role.VILLAGER,
            camp=Camp.GOOD,
            is_human=False,
            model_name="gpt-test",
            personality=PERSONALITIES[1],
        )
        engine.day_count = 1
        engine.call_llm = AsyncMock(return_value="我是1号，先听2号怎么聊。")

        result = asyncio.run(engine.generate_ai_speech(engine.players[1]))

        self.assertIsInstance(result, SpeechGeneration)
        self.assertEqual(result.content, "先听2号怎么聊。")
        self.assertFalse(result.degraded)
        self.assertEqual(result.to_log_meta()["generation_status"], "normal")
        self.assertEqual(result.to_log_meta()["generation_source"], "llm")

    def test_ai_speech_failure_is_marked_degraded_and_uses_fallback(self):
        engine = _build_engine()
        for seat in range(2, 6):
            engine.players[seat] = Player(
                seat=seat,
                role=Role.VILLAGER,
                camp=Camp.GOOD,
                is_human=False,
                model_name="gpt-test",
                personality=PERSONALITIES[seat % len(PERSONALITIES)],
            )
        engine.day_count = 1
        engine.call_llm = AsyncMock(return_value=None)

        result = asyncio.run(engine.generate_ai_speech(engine.players[1]))

        self.assertIsInstance(result, SpeechGeneration)
        self.assertTrue(result.degraded)
        self.assertEqual(result.degraded_reason, "llm_unavailable")
        self.assertEqual(result.source, "fallback_template")
        self.assertIsNotNone(result.fallback_template_id)
        self.assertIn(result.fallback_target, {2, 3, 4, 5})

    def test_invalid_ai_speech_output_has_distinct_degraded_reason(self):
        engine = _build_engine()
        engine.players[2] = Player(
            seat=2,
            role=Role.VILLAGER,
            camp=Camp.GOOD,
            is_human=False,
            model_name="gpt-test",
            personality=PERSONALITIES[1],
        )
        engine.day_count = 2
        engine.call_llm = AsyncMock(return_value="   ")

        result = asyncio.run(engine.generate_ai_speech(engine.players[1]))

        self.assertTrue(result.degraded)
        self.assertEqual(result.degraded_reason, "invalid_llm_output")

    def test_inflight_llm_result_waits_for_resume_before_writing_trace(self):
        engine = _build_engine()

        async def scenario():
            request_started = asyncio.Event()
            release_response = asyncio.Event()

            async def complete_with_retry(**_kwargs):
                request_started.set()
                await release_response.wait()
                return LLMResult(text="pick 3")

            engine.llm_client.complete_with_retry = complete_with_retry
            task = asyncio.create_task(engine.call_llm(
                engine.players[1],
                [{"role": "user", "content": "hi"}],
                cache_namespace="night-wolf",
            ))
            await request_started.wait()
            engine.paused = True
            release_response.set()
            await asyncio.sleep(0.03)

            self.assertFalse(task.done())
            self.assertEqual([log for log in engine.logs if log.get("type") == "llm_trace"], [])

            engine.paused = False
            result = await asyncio.wait_for(task, timeout=0.2)
            self.assertEqual(result, "pick 3")
            self.assertEqual(len([log for log in engine.logs if log.get("type") == "llm_trace"]), 1)

        asyncio.run(scenario())

    def test_inflight_llm_result_is_discarded_after_game_ends(self):
        engine = _build_engine()

        async def complete_with_retry(**_kwargs):
            engine.phase = GamePhase.ENDED
            return LLMResult(text="pick 3")

        engine.llm_client.complete_with_retry = complete_with_retry

        with self.assertRaises(asyncio.CancelledError):
            asyncio.run(engine.call_llm(
                engine.players[1],
                [{"role": "user", "content": "hi"}],
                cache_namespace="night-wolf",
            ))
        self.assertEqual([log for log in engine.logs if log.get("type") == "llm_trace"], [])

    def test_call_llm_passes_template_override_params(self):
        engine = _build_engine()
        engine.llm_client.complete_with_retry = AsyncMock(return_value=LLMResult(text="ok"))

        result = asyncio.run(engine.call_llm(
            engine.players[1],
            [
                {"role": "system", "content": "sys"},
                {"role": "user", "content": "user"},
                {"role": "_meta", "llm_params": {"temperature": 0.5, "max_output_tokens": 64}},
            ],
            cache_namespace="override",
        ))

        self.assertEqual(result, "ok")
        kwargs = engine.llm_client.complete_with_retry.await_args.kwargs
        self.assertEqual(kwargs["temperature"], 0.5)
        self.assertEqual(kwargs["max_output_tokens"], 64)

    def test_no_api_key_returns_none_without_log(self):
        with mock.patch.dict(os.environ, {"WEREWOLF_API_KEY": ""}):
            engine = GameEngine("no-key", {"api": {"api_key": ""}})
            engine.players[1] = Player(
                seat=1, role=Role.WOLF, camp=Camp.WOLF, is_human=False,
                model_name="gpt-test", personality=PERSONALITIES[0],
            )
            engine.llm_client.complete_with_retry = AsyncMock(
                side_effect=AssertionError("should not be called when api_key missing"))

            result = asyncio.run(engine.call_llm(
                engine.players[1], [{"role": "user", "content": "?"}]))
        self.assertIsNone(result)
        self.assertEqual([l for l in engine.logs if l.get("type") in ("llm_failure", "llm_trace")], [])


if __name__ == "__main__":
    unittest.main()
