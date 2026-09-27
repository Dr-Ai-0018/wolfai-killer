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
    LLMCircuitOpenError,
    LLMClient,
    LLMHttpError,
    LLMProtocolError,
    LLMRuntime,
    LLMTimeoutError,
    parse_retry_after,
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


def _make_client(
    handler,
    *,
    backoff_schedule=(0.0, 0.0),
    max_attempts: int = 3,
    runtime: LLMRuntime | None = None,
    should_abort=None,
    attempt_budgets=None,
    jitter_ratio: float = 0.0,
    sleep_fn=asyncio.sleep,
    random_fn=lambda: 0.0,
) -> LLMClient:
    transport = httpx.MockTransport(handler)
    return LLMClient(
        api_base_url="https://example.test/v1",
        api_key="sk-test",
        default_timeout=5.0,
        max_attempts=max_attempts,
        attempt_budgets=attempt_budgets,
        backoff_schedule=backoff_schedule,
        jitter_ratio=jitter_ratio,
        http_client_factory=lambda: httpx.AsyncClient(transport=transport),
        runtime=runtime or LLMRuntime(circuit_failure_threshold=99),
        should_abort=should_abort,
        sleep_fn=sleep_fn,
        random_fn=random_fn,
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

    def test_401_and_403_never_retry(self):
        for status_code in (401, 403):
            with self.subTest(status_code=status_code):
                attempts = {"n": 0}

                async def handler(request: httpx.Request) -> httpx.Response:
                    attempts["n"] += 1
                    return httpx.Response(status_code, text="denied")

                client = _make_client(handler, max_attempts=3)
                with self.assertRaises(LLMHttpError) as cm:
                    _run(client.complete_with_retry(
                        model="m1",
                        instructions="",
                        input_messages=[{"role": "user", "content": "?"}],
                        prompt_cache_key="k",
                    ))
                self.assertEqual(cm.exception.status_code, status_code)
                self.assertEqual(attempts["n"], 1)

    def test_retry_after_takes_priority_over_backoff_and_jitter(self):
        attempts = {"n": 0}
        sleeps = []

        async def handler(request: httpx.Request) -> httpx.Response:
            attempts["n"] += 1
            if attempts["n"] == 1:
                return httpx.Response(429, text="slow down", headers={"Retry-After": "2.5"})
            return httpx.Response(200, content=_sse_completed("ok"))

        async def fake_sleep(delay: float):
            sleeps.append(delay)

        client = _make_client(
            handler,
            max_attempts=2,
            backoff_schedule=(1.0,),
            jitter_ratio=0.5,
            random_fn=lambda: 1.0,
            sleep_fn=fake_sleep,
        )
        result = _run(client.complete_with_retry(
            model="m1",
            instructions="",
            input_messages=[{"role": "user", "content": "?"}],
            prompt_cache_key="k",
        ))

        self.assertEqual(result.text, "ok")
        self.assertEqual(sleeps, [2.5])

    def test_jitter_is_applied_deterministically(self):
        attempts = {"n": 0}
        sleeps = []

        async def handler(request: httpx.Request) -> httpx.Response:
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise httpx.ReadTimeout("slow", request=request)
            return httpx.Response(200, content=_sse_completed("ok"))

        async def fake_sleep(delay: float):
            sleeps.append(delay)

        client = _make_client(
            handler,
            max_attempts=2,
            backoff_schedule=(2.0,),
            jitter_ratio=0.4,
            random_fn=lambda: 0.5,
            sleep_fn=fake_sleep,
        )
        _run(client.complete_with_retry(
            model="m1",
            instructions="",
            input_messages=[{"role": "user", "content": "?"}],
            prompt_cache_key="k",
        ))

        self.assertEqual(sleeps, [2.4])

    def test_background_and_realtime_use_distinct_attempt_budgets(self):
        attempts = {"background": 0, "realtime": 0}

        def build_handler(kind):
            async def handler(request: httpx.Request) -> httpx.Response:
                attempts[kind] += 1
                return httpx.Response(500, text="broken")
            return handler

        budgets = {"realtime": 3, "background": 1}
        background = _make_client(build_handler("background"), attempt_budgets=budgets)
        realtime = _make_client(build_handler("realtime"), attempt_budgets=budgets)

        with self.assertRaises(LLMHttpError):
            _run(background.complete_with_retry(
                model="m1",
                instructions="",
                input_messages=[{"role": "user", "content": "?"}],
                prompt_cache_key="k",
                request_class="background",
            ))
        with self.assertRaises(LLMHttpError):
            _run(realtime.complete_with_retry(
                model="m1",
                instructions="",
                input_messages=[{"role": "user", "content": "?"}],
                prompt_cache_key="k",
                request_class="realtime",
            ))

        self.assertEqual(attempts, {"background": 1, "realtime": 3})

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

    def test_primary_exhausts_retry_budget_then_fails_over_to_fallback(self):
        attempts = {"primary": 0, "fallback": 0}
        logs = []

        async def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "primary.test":
                attempts["primary"] += 1
                raise httpx.ReadTimeout("primary slow", request=request)
            attempts["fallback"] += 1
            return httpx.Response(200, content=_sse_completed("fallback-ok"))

        transport = httpx.MockTransport(handler)
        runtime = LLMRuntime(circuit_failure_threshold=2)
        client = LLMClient(
            endpoints=[
                Endpoint(id="primary", label="Primary", base_url="https://primary.test/v1", api_key="sk-primary", priority=0),
                Endpoint(id="backup", label="Backup", base_url="https://fallback.test/v1", api_key="sk-fallback", priority=10),
            ],
            max_attempts_per_endpoint=3,
            backoff_schedule=(0.0, 0.0),
            add_log=lambda *args, **kwargs: logs.append((args, kwargs)),
            http_client_factory=lambda: httpx.AsyncClient(transport=transport),
            runtime=runtime,
        )

        result = _run(client.complete_with_retry(
            model="m1", instructions="", input_messages=[{"role": "user", "content": "?"}],
            prompt_cache_key="k",
        ))

        self.assertEqual(result.text, "fallback-ok")
        self.assertEqual(attempts, {"primary": 3, "fallback": 1})
        self.assertEqual(logs[0][0][0], "llm_trace")
        self.assertEqual(logs[0][1]["meta"]["from_endpoint"], "primary")
        self.assertEqual(logs[0][1]["meta"]["to_endpoint"], "backup")
        self.assertEqual(logs[0][1]["meta"]["event"], "endpoint_failover")
        self.assertEqual(logs[0][1]["audience"].value, "god")
        aggregates = {item["endpoint_id"]: item for item in runtime.snapshot_all()["aggregates"]}
        self.assertEqual(aggregates["primary"]["fallback_switches"], 1)
        self.assertEqual(aggregates["backup"]["successes"], 1)

    def test_404_skips_same_channel_retries_and_tries_bound_backup(self):
        hosts = []
        logs = []

        async def handler(request: httpx.Request) -> httpx.Response:
            hosts.append(request.url.host)
            if request.url.host == "primary.test":
                return httpx.Response(404, text="model missing on primary")
            return httpx.Response(200, content=_sse_completed("backup-ok"))

        transport = httpx.MockTransport(handler)
        client = LLMClient(
            endpoints=[
                Endpoint(id="primary", label="Primary", base_url="https://primary.test/v1", api_key="sk-primary", priority=0, supported_models=frozenset({"m1"})),
                Endpoint(id="backup", label="Backup", base_url="https://fallback.test/v1", api_key="sk-fallback", priority=10, supported_models=frozenset({"m1"})),
            ],
            max_attempts_per_endpoint=3,
            add_log=lambda *args, **kwargs: logs.append((args, kwargs)),
            http_client_factory=lambda: httpx.AsyncClient(transport=transport),
        )

        result = _run(client.complete_with_retry(
            model="m1", instructions="", input_messages=[{"role": "user", "content": "?"}],
            prompt_cache_key="k",
        ))
        self.assertEqual(result.text, "backup-ok")
        self.assertEqual(hosts, ["primary.test", "fallback.test"])
        self.assertEqual(logs[0][1]["meta"]["event"], "endpoint_failover")
        self.assertEqual(logs[0][1]["meta"]["status_code"], 404)

    def test_404_without_bound_backup_fails_after_one_attempt(self):
        attempts = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            return httpx.Response(404, text="model missing")

        client = _make_client(handler, max_attempts=3)
        with self.assertRaises(LLMHttpError) as cm:
            _run(client.complete_with_retry(
                model="m1", instructions="", input_messages=[{"role": "user", "content": "?"}],
                prompt_cache_key="k",
            ))
        self.assertEqual(cm.exception.status_code, 404)
        self.assertEqual(attempts, 1)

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
            runtime=LLMRuntime(circuit_failure_threshold=99),
        )

        with self.assertRaises(LLMTimeoutError) as cm:
            _run(client.complete_with_retry(
                model="m1", instructions="", input_messages=[{"role": "user", "content": "?"}],
                prompt_cache_key="k",
            ))
        self.assertIn("still slow", str(cm.exception))
        self.assertEqual(attempts["n"], 4)

    def test_model_route_skips_channel_without_binding(self):
        hosts = []

        async def handler(request: httpx.Request) -> httpx.Response:
            hosts.append(request.url.host)
            return httpx.Response(200, content=_sse_completed("backup-only"))

        transport = httpx.MockTransport(handler)
        client = LLMClient(
            endpoints=[
                Endpoint(
                    id="primary",
                    label="Primary",
                    base_url="https://primary.test/v1",
                    api_key="sk-primary",
                    priority=0,
                    supported_models=frozenset({"m2"}),
                ),
                Endpoint(
                    id="backup",
                    label="Backup",
                    base_url="https://fallback.test/v1",
                    api_key="sk-fallback",
                    priority=10,
                    supported_models=frozenset({"m1"}),
                ),
            ],
            http_client_factory=lambda: httpx.AsyncClient(transport=transport),
            runtime=LLMRuntime(circuit_failure_threshold=99),
        )

        result = _run(client.complete_with_retry(
            model="m1",
            instructions="",
            input_messages=[{"role": "user", "content": "?"}],
            prompt_cache_key="k",
        ))

        self.assertEqual(result.text, "backup-only")
        self.assertEqual(hosts, ["fallback.test"])

    def test_model_priority_override_beats_default_channel_priority(self):
        hosts = []

        async def handler(request: httpx.Request) -> httpx.Response:
            hosts.append(request.url.host)
            return httpx.Response(200, content=_sse_completed("ok"))

        transport = httpx.MockTransport(handler)
        client = LLMClient(
            endpoints=[
                Endpoint(
                    id="primary",
                    label="Primary",
                    base_url="https://primary.test/v1",
                    api_key="sk-primary",
                    priority=0,
                    supported_models=frozenset({"m1"}),
                ),
                Endpoint(
                    id="backup",
                    label="Backup",
                    base_url="https://fallback.test/v1",
                    api_key="sk-fallback",
                    priority=10,
                    supported_models=frozenset({"m1"}),
                    model_priority_overrides={"m1": -1},
                ),
            ],
            http_client_factory=lambda: httpx.AsyncClient(transport=transport),
            runtime=LLMRuntime(circuit_failure_threshold=99),
        )

        _run(client.complete_with_retry(
            model="m1",
            instructions="",
            input_messages=[{"role": "user", "content": "?"}],
            prompt_cache_key="k",
        ))

        self.assertEqual(hosts, ["fallback.test"])

    def test_model_without_route_fails_before_network(self):
        attempts = {"n": 0}

        async def handler(request: httpx.Request) -> httpx.Response:
            attempts["n"] += 1
            return httpx.Response(200, content=_sse_completed("unexpected"))

        transport = httpx.MockTransport(handler)
        client = LLMClient(
            endpoints=[
                Endpoint(
                    id="primary",
                    label="Primary",
                    base_url="https://primary.test/v1",
                    api_key="sk-primary",
                    supported_models=frozenset({"other"}),
                ),
            ],
            http_client_factory=lambda: httpx.AsyncClient(transport=transport),
        )

        with self.assertRaisesRegex(LLMProtocolError, "model_has_no_route"):
            _run(client.complete_with_retry(
                model="m1",
                instructions="",
                input_messages=[{"role": "user", "content": "?"}],
                prompt_cache_key="k",
            ))
        self.assertEqual(attempts["n"], 0)


class LLMSharedRuntimeTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _request(client: LLMClient, model: str = "m1"):
        return client.complete_with_retry(
            model=model,
            instructions="",
            input_messages=[{"role": "user", "content": "?"}],
            prompt_cache_key="k",
        )

    async def test_shared_runtime_limits_outbound_concurrency_across_clients(self):
        runtime = LLMRuntime(max_concurrent_requests=2, circuit_failure_threshold=99)
        active = 0
        max_active = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal active, max_active
            active += 1
            max_active = max(max_active, active)
            try:
                await asyncio.sleep(0.03)
                return httpx.Response(200, content=_sse_completed("ok"))
            finally:
                active -= 1

        clients = [
            _make_client(handler, max_attempts=1, runtime=runtime)
            for _ in range(6)
        ]
        results = await asyncio.gather(*(self._request(client) for client in clients))

        endpoint = clients[0].endpoints[0]
        endpoint_key = endpoint.runtime_key
        snapshot = runtime.snapshot(endpoint_key, circuit_key=endpoint.circuit_key("m1"))
        self.assertEqual([result.text for result in results], ["ok"] * 6)
        self.assertLessEqual(max_active, 2)
        self.assertLessEqual(snapshot["max_active_requests"], 2)
        self.assertEqual(snapshot["outbound_requests"], 6)
        self.assertGreater(snapshot["queue_wait_seconds_total"], 0)
        self.assertGreater(snapshot["request_seconds_total"], 0)

    async def test_circuit_state_is_shared_and_stops_parallel_503_storm(self):
        runtime = LLMRuntime(
            max_concurrent_requests=1,
            circuit_failure_threshold=2,
            circuit_cooldown_seconds=60,
        )
        attempts = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            await asyncio.sleep(0)
            return httpx.Response(503, text="overloaded")

        clients = [
            _make_client(handler, max_attempts=3, runtime=runtime)
            for _ in range(3)
        ]
        results = await asyncio.gather(
            *(self._request(client) for client in clients),
            return_exceptions=True,
        )

        endpoint = clients[0].endpoints[0]
        endpoint_key = endpoint.runtime_key
        snapshot = runtime.snapshot(endpoint_key, circuit_key=endpoint.circuit_key("m1"))
        # Queue scheduling can admit one or two callers before the shared
        # circuit opens; each admitted caller may finish its three retries.
        self.assertIn(attempts, (3, 6))
        self.assertEqual(sum(isinstance(result, LLMHttpError) for result in results), attempts // 3)
        self.assertEqual(sum(isinstance(result, LLMCircuitOpenError) for result in results), 3 - attempts // 3)
        self.assertEqual(snapshot["state"], "open")
        self.assertEqual(snapshot["circuit_opened"], 1)
        self.assertGreaterEqual(snapshot["circuit_rejected"], 1)
        aggregate = runtime.snapshot_all()["aggregates"][0]
        self.assertEqual(aggregate["endpoint_id"], "primary")
        self.assertEqual(aggregate["model"], "m1")
        self.assertEqual(aggregate["cache_namespace"], "generic")
        self.assertEqual(aggregate["http_statuses"], {"503": attempts})
        self.assertEqual(aggregate["success_rate"], 0.0)

    async def test_model_503_circuit_does_not_reject_other_models_on_same_endpoint(self):
        runtime = LLMRuntime(
            max_concurrent_requests=1,
            circuit_failure_threshold=2,
            circuit_cooldown_seconds=60,
        )
        attempts = {"bad": 0, "good": 0}

        async def handler(request: httpx.Request) -> httpx.Response:
            model = json.loads(request.content)["model"]
            attempts[model] += 1
            if model == "bad":
                return httpx.Response(503, text="unsupported model")
            return httpx.Response(200, content=_sse_completed("good-ok"))

        client = _make_client(handler, max_attempts=3, runtime=runtime)
        with self.assertRaises(LLMHttpError):
            await self._request(client, "bad")

        result = await self._request(client, "good")
        endpoint = client.endpoints[0]
        bad_snapshot = runtime.snapshot(
            endpoint.runtime_key,
            circuit_key=endpoint.circuit_key("bad"),
        )
        good_snapshot = runtime.snapshot(
            endpoint.runtime_key,
            circuit_key=endpoint.circuit_key("good"),
        )

        self.assertEqual(result.text, "good-ok")
        self.assertEqual(attempts, {"bad": 3, "good": 1})
        self.assertEqual(bad_snapshot["state"], "open")
        self.assertEqual(good_snapshot["state"], "closed")
        endpoint_snapshot = runtime.snapshot_all()["endpoints"][endpoint.runtime_key]
        self.assertEqual(endpoint_snapshot["state"], "closed")
        self.assertEqual(endpoint_snapshot["open_model_circuits"], 1)

    async def test_cross_model_503_opens_transport_circuit_and_skips_channel(self):
        runtime = LLMRuntime(
            circuit_failure_threshold=99,
            endpoint_failure_model_threshold=2,
            circuit_cooldown_seconds=60,
        )
        primary_models = []
        fallback_models = []

        async def handler(request: httpx.Request) -> httpx.Response:
            model = json.loads(request.content)["model"]
            if request.url.host == "primary.test":
                primary_models.append(model)
                return httpx.Response(503, text="channel unavailable")
            fallback_models.append(model)
            return httpx.Response(200, content=_sse_completed(f"{model}-ok"))

        transport = httpx.MockTransport(handler)
        endpoints = [
            Endpoint("primary", "Primary", "https://primary.test/v1", "sk-primary", priority=0),
            Endpoint("backup", "Backup", "https://fallback.test/v1", "sk-backup", priority=10),
        ]
        client = LLMClient(
            endpoints=endpoints,
            max_attempts_per_endpoint=1,
            http_client_factory=lambda: httpx.AsyncClient(transport=transport),
            runtime=runtime,
        )

        self.assertEqual((await self._request(client, "bad-a")).text, "bad-a-ok")
        self.assertEqual((await self._request(client, "bad-b")).text, "bad-b-ok")
        self.assertEqual((await self._request(client, "good-c")).text, "good-c-ok")

        self.assertEqual(primary_models, ["bad-a", "bad-b"])
        self.assertEqual(fallback_models, ["bad-a", "bad-b", "good-c"])
        primary_snapshot = runtime.snapshot_all()["endpoints"][endpoints[0].runtime_key]
        self.assertEqual(primary_snapshot["transport_state"], "open")

    async def test_network_failures_open_transport_circuit_for_later_models(self):
        runtime = LLMRuntime(
            circuit_failure_threshold=2,
            circuit_cooldown_seconds=60,
        )
        primary_attempts = 0
        fallback_models = []

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal primary_attempts
            model = json.loads(request.content)["model"]
            if request.url.host == "primary.test":
                primary_attempts += 1
                raise httpx.ConnectError("gateway offline", request=request)
            fallback_models.append(model)
            return httpx.Response(200, content=_sse_completed("fallback-ok"))

        transport = httpx.MockTransport(handler)
        endpoints = [
            Endpoint("primary", "Primary", "https://primary.test/v1", "sk-primary", priority=0),
            Endpoint("backup", "Backup", "https://fallback.test/v1", "sk-backup", priority=10),
        ]
        client = LLMClient(
            endpoints=endpoints,
            max_attempts_per_endpoint=2,
            backoff_schedule=(0.0,),
            http_client_factory=lambda: httpx.AsyncClient(transport=transport),
            runtime=runtime,
        )

        await self._request(client, "m1")
        await self._request(client, "m2")

        self.assertEqual(primary_attempts, 2)
        self.assertEqual(fallback_models, ["m1", "m2"])
        primary_snapshot = runtime.snapshot_all()["endpoints"][endpoints[0].runtime_key]
        self.assertEqual(primary_snapshot["transport_state"], "open")

    async def test_transport_half_open_success_restores_channel(self):
        now = [100.0]
        runtime = LLMRuntime(
            circuit_failure_threshold=2,
            circuit_cooldown_seconds=30,
            clock=lambda: now[0],
        )
        primary_attempts = 0
        primary_recovered = False

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal primary_attempts
            if request.url.host == "primary.test":
                primary_attempts += 1
                if not primary_recovered:
                    raise httpx.ConnectError("offline", request=request)
                return httpx.Response(200, content=_sse_completed("primary-ok"))
            return httpx.Response(200, content=_sse_completed("backup-ok"))

        transport = httpx.MockTransport(handler)
        endpoint = Endpoint("primary", "Primary", "https://primary.test/v1", "sk-primary", priority=0)
        client = LLMClient(
            endpoints=[
                endpoint,
                Endpoint("backup", "Backup", "https://fallback.test/v1", "sk-backup", priority=10),
            ],
            max_attempts_per_endpoint=2,
            backoff_schedule=(0.0,),
            http_client_factory=lambda: httpx.AsyncClient(transport=transport),
            runtime=runtime,
        )

        self.assertEqual((await self._request(client, "m1")).text, "backup-ok")
        self.assertEqual(runtime.snapshot_all()["endpoints"][endpoint.runtime_key]["transport_state"], "open")

        now[0] += 31
        primary_recovered = True
        self.assertEqual((await self._request(client, "m2")).text, "primary-ok")
        self.assertEqual(runtime.snapshot_all()["endpoints"][endpoint.runtime_key]["transport_state"], "closed")

    async def test_admitted_request_can_recover_after_circuit_opens_during_retries(self):
        runtime = LLMRuntime(
            max_concurrent_requests=1,
            circuit_failure_threshold=2,
            circuit_cooldown_seconds=30,
        )
        attempts = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            if attempts <= 2:
                return httpx.Response(503, text="overloaded")
            return httpx.Response(200, content=_sse_completed("recovered"))

        client = _make_client(handler, max_attempts=3, runtime=runtime)
        result = await self._request(client)
        endpoint = client.endpoints[0]

        self.assertEqual(result.text, "recovered")
        self.assertEqual(attempts, 3)
        self.assertEqual(
            runtime.snapshot(
                endpoint.runtime_key,
                circuit_key=endpoint.circuit_key("m1"),
            )["state"],
            "closed",
        )

    async def test_cooldown_allows_one_half_open_probe_and_success_closes_circuit(self):
        now = [100.0]
        runtime = LLMRuntime(
            max_concurrent_requests=1,
            circuit_failure_threshold=2,
            circuit_cooldown_seconds=30,
            clock=lambda: now[0],
        )
        attempts = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            if attempts <= 3:
                return httpx.Response(503, text="overloaded")
            return httpx.Response(200, content=_sse_completed("recovered"))

        client = _make_client(handler, max_attempts=3, runtime=runtime)
        with self.assertRaises(LLMHttpError):
            await self._request(client)

        endpoint = client.endpoints[0]
        endpoint_key = endpoint.runtime_key
        circuit_key = endpoint.circuit_key("m1")
        self.assertEqual(runtime.snapshot(endpoint_key, circuit_key=circuit_key)["state"], "open")
        now[0] += 31

        result = await self._request(client)
        self.assertEqual(result.text, "recovered")
        self.assertEqual(attempts, 4)
        self.assertEqual(runtime.snapshot(endpoint_key, circuit_key=circuit_key)["state"], "closed")

    async def test_paused_game_aborts_while_waiting_for_shared_slot(self):
        runtime = LLMRuntime(max_concurrent_requests=1, circuit_failure_threshold=99)
        first_started = asyncio.Event()
        release_first = asyncio.Event()
        paused = False
        attempts = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            first_started.set()
            await release_first.wait()
            return httpx.Response(200, content=_sse_completed("ok"))

        first = _make_client(handler, max_attempts=1, runtime=runtime)
        queued = _make_client(
            handler,
            max_attempts=1,
            runtime=runtime,
            should_abort=lambda: paused,
        )

        first_task = asyncio.create_task(self._request(first))
        await first_started.wait()
        queued_task = asyncio.create_task(self._request(queued))
        await asyncio.sleep(0.01)
        paused = True
        with self.assertRaises(asyncio.CancelledError):
            await queued_task

        release_first.set()
        self.assertEqual((await first_task).text, "ok")
        self.assertEqual(attempts, 1)


class LLMClientConfigTests(unittest.TestCase):
    def test_parse_retry_after_numeric_and_invalid_values(self):
        self.assertEqual(parse_retry_after("3.5"), 3.5)
        self.assertIsNone(parse_retry_after("not-a-date"))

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
