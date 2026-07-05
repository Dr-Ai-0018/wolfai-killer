"""LLMClient 单元测试：mock httpx 流式响应，覆盖成功/重试/不可重试错误。"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import unittest
from typing import List

import httpx

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.services.llm_client import (  # noqa: E402
    Endpoint,
    LLMClient,
    LLMHttpError,
    LLMProtocolError,
    LLMTimeoutError,
)


def _sse_completed(text: str = "5") -> bytes:
    """构造一个最小合法的 Responses 流：created → completed → DONE。"""
    blocks = [
        'event: response.created\n'
        'data: {"response": {"prompt_cache_key": "wolf-x"}}\n'
        '\n',
        'event: response.completed\n'
        'data: {"response": {"output_text": "' + text + '", '
        '"usage": {"input_tokens": 11, "output_tokens": 3, '
        '"input_tokens_details": {"cached_tokens": 4}}, '
        '"prompt_cache_key": "wolf-x"}}\n'
        '\n',
        'data: [DONE]\n\n',
    ]
    return ("".join(blocks)).encode("utf-8")


def _make_client(handler, *, backoff_schedule=(0.0, 0.0), max_attempts: int = 3) -> LLMClient:
    transport = httpx.MockTransport(handler)
    return LLMClient(
        api_base_url="https://example.test/v1",
        api_key="sk-test",
        default_timeout=5.0,
        max_attempts=max_attempts,
        backoff_schedule=backoff_schedule,
        http_client_factory=lambda: httpx.AsyncClient(transport=transport),
    )


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro) if False else asyncio.run(coro)


class LLMClientSuccessTests(unittest.TestCase):
    def test_complete_parses_sse(self):
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=_sse_completed("8"))

        client = _make_client(handler)
        result = _run(client.complete(
            model="gpt-test",
            instructions="be terse",
            input_messages=[{"role": "user", "content": "say a digit"}],
            prompt_cache_key="wolf-x",
        ))

        self.assertEqual(result.text, "8")
        self.assertEqual(result.input_tokens, 11)
        self.assertEqual(result.output_tokens, 3)
        self.assertEqual(result.cached_tokens, 4)
        self.assertEqual(result.prompt_cache_key, "wolf-x")

    def test_complete_sends_instructions_and_payload(self):
        captured: List[httpx.Request] = []

        async def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return httpx.Response(200, content=_sse_completed("ok"))

        client = _make_client(handler)
        _run(client.complete(
            model="m1",
            instructions="sys1\n\nsys2",
            input_messages=[{"role": "user", "content": "u1"}],
            prompt_cache_key="ck",
            temperature=0.5,
            max_output_tokens=120,
            response_format="json",
        ))

        self.assertEqual(len(captured), 1)
        req = captured[0]
        self.assertEqual(req.url.path, "/v1/responses")
        body = req.read()
        self.assertIn(b"sys1", body)
        self.assertIn(b"\"prompt_cache_key\": \"ck\"", body)
        self.assertIn(b"\"stream\": true", body)
        parsed = json.loads(body)
        self.assertEqual(parsed["temperature"], 0.5)
        self.assertEqual(parsed["max_output_tokens"], 120)
        self.assertEqual(parsed["text"], {"format": {"type": "json_object"}})


class LLMClientRetryTests(unittest.TestCase):
    def test_retries_on_timeout_then_succeeds(self):
        attempts = {"n": 0}

        async def handler(request: httpx.Request) -> httpx.Response:
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise httpx.ReadTimeout("slow", request=request)
            return httpx.Response(200, content=_sse_completed("ok"))

        client = _make_client(handler, max_attempts=3, backoff_schedule=(0.0, 0.0))
        result = _run(client.complete_with_retry(
            model="m1", instructions="", input_messages=[{"role": "user", "content": "?"}],
            prompt_cache_key="k",
        ))
        self.assertEqual(result.text, "ok")
        self.assertEqual(attempts["n"], 3)

    def test_retries_on_503_then_gives_up(self):
        attempts = {"n": 0}

        async def handler(request: httpx.Request) -> httpx.Response:
            attempts["n"] += 1
            return httpx.Response(503, text="overloaded")

        client = _make_client(handler, max_attempts=3, backoff_schedule=(0.0, 0.0))
        with self.assertRaises(LLMHttpError) as cm:
            _run(client.complete_with_retry(
                model="m1", instructions="", input_messages=[{"role": "user", "content": "?"}],
                prompt_cache_key="k",
            ))
        self.assertEqual(cm.exception.status_code, 503)
        self.assertEqual(attempts["n"], 3)

    def test_does_not_retry_on_400(self):
        attempts = {"n": 0}

        async def handler(request: httpx.Request) -> httpx.Response:
            attempts["n"] += 1
            return httpx.Response(400, text="bad input")

        client = _make_client(handler, max_attempts=3, backoff_schedule=(0.0, 0.0))
        with self.assertRaises(LLMHttpError) as cm:
            _run(client.complete_with_retry(
                model="m1", instructions="", input_messages=[{"role": "user", "content": "?"}],
                prompt_cache_key="k",
            ))
        self.assertEqual(cm.exception.status_code, 400)
        self.assertEqual(attempts["n"], 1, "4xx 必须立即放弃，不应重试")

    def test_protocol_error_when_no_completed_event(self):
        # 只发 created，不发 completed —— 应抛 LLMProtocolError
        broken_sse = (
            b'event: response.created\n'
            b'data: {"response": {"prompt_cache_key": "x"}}\n'
            b'\n'
            b'data: [DONE]\n\n'
        )

        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=broken_sse)

        client = _make_client(handler, max_attempts=2, backoff_schedule=(0.0,))
        with self.assertRaises(LLMProtocolError):
            _run(client.complete_with_retry(
                model="m1", instructions="", input_messages=[{"role": "user", "content": "?"}],
                prompt_cache_key="k",
            ))

    def test_primary_three_failures_fails_over_to_fallback(self):
        attempts = {"primary": 0, "fallback": 0}
        logs = []

        async def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "primary.test":
                attempts["primary"] += 1
                raise httpx.ReadTimeout("primary slow", request=request)
            attempts["fallback"] += 1
            return httpx.Response(200, content=_sse_completed("fallback-ok"))

        transport = httpx.MockTransport(handler)
        client = LLMClient(
            endpoints=[
                Endpoint(id="primary", label="Primary", base_url="https://primary.test/v1", api_key="sk-primary", priority=0),
                Endpoint(id="backup", label="Backup", base_url="https://fallback.test/v1", api_key="sk-fallback", priority=10),
            ],
            max_attempts_per_endpoint=3,
            backoff_schedule=(0.0, 0.0),
            add_log=lambda *args, **kwargs: logs.append((args, kwargs)),
            http_client_factory=lambda: httpx.AsyncClient(transport=transport),
        )

        result = _run(client.complete_with_retry(
            model="m1", instructions="", input_messages=[{"role": "user", "content": "?"}],
            prompt_cache_key="k",
        ))

        self.assertEqual(result.text, "fallback-ok")
        self.assertEqual(attempts, {"primary": 3, "fallback": 1})
        self.assertEqual(logs[0][0][0], "llm_failure")
        self.assertEqual(logs[0][1]["meta"]["from_endpoint"], "primary")
        self.assertEqual(logs[0][1]["meta"]["to_endpoint"], "backup")

    def test_all_endpoints_fail_raises_original_timeout_error(self):
        attempts = {"n": 0}

        async def handler(request: httpx.Request) -> httpx.Response:
            attempts["n"] += 1
            raise httpx.ReadTimeout("still slow", request=request)

        transport = httpx.MockTransport(handler)
        client = LLMClient(
            endpoints=[
                Endpoint(id="primary", label="Primary", base_url="https://primary.test/v1", api_key="sk-primary", priority=0),
                Endpoint(id="backup", label="Backup", base_url="https://fallback.test/v1", api_key="sk-fallback", priority=10),
            ],
            max_attempts_per_endpoint=2,
            backoff_schedule=(0.0,),
            http_client_factory=lambda: httpx.AsyncClient(transport=transport),
        )

        with self.assertRaises(LLMTimeoutError) as cm:
            _run(client.complete_with_retry(
                model="m1", instructions="", input_messages=[{"role": "user", "content": "?"}],
                prompt_cache_key="k",
            ))
        self.assertIn("still slow", str(cm.exception))
        self.assertEqual(attempts["n"], 4)


class LLMClientConfigTests(unittest.TestCase):
    def test_is_configured_false_without_key(self):
        client = LLMClient(api_base_url="https://x.example", api_key="")
        self.assertFalse(client.is_configured)

    def test_api_v1_base_url_normalization(self):
        c1 = LLMClient(api_base_url="https://x.example", api_key="k")
        self.assertEqual(c1.api_v1_base_url, "https://x.example/v1")
        c2 = LLMClient(api_base_url="https://x.example/v1", api_key="k")
        self.assertEqual(c2.api_v1_base_url, "https://x.example/v1")
        c3 = LLMClient(api_base_url="https://x.example/v1/", api_key="k")
        self.assertEqual(c3.api_v1_base_url, "https://x.example/v1")


if __name__ == "__main__":
    unittest.main()
