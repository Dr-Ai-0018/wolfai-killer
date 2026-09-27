"""
LLM 客户端：封装对 killerbest.com /v1/responses 流式接口的调用。

设计要点：
- 只关心"模型 + 消息 → 文本"，不感知 Player / 对局状态 / 日志格式。
- 用结构化异常（LLMTimeoutError / LLMHttpError / LLMProtocolError）表示失败原因，
  让上层（engine）能精准记 llm_failure 日志，替代静默的 random 降级。
- 内置 complete_with_retry：对超时 / 网络错 / 429 / 5xx / SSE 损坏自动指数退避；
  4xx（非 429）不重试，直接抛。
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Dict, List, Optional, Sequence

import httpx

from app.domain.log_audience import LogAudienceType

logger = logging.getLogger(__name__)


# ========== 错误类型 ==========


class LLMError(Exception):
    """LLM 调用失败的基类。"""


class LLMTimeoutError(LLMError):
    """超时（连接 / 读取 / 写入）。"""


class LLMNetworkError(LLMError):
    """连接/DNS/TLS 等网络层错误。"""


class LLMHttpError(LLMError):
    """HTTP 响应非 2xx。"""

    def __init__(
        self,
        status_code: int,
        message: str = "",
        *,
        retry_after_seconds: Optional[float] = None,
    ) -> None:
        super().__init__(message or f"HTTP {status_code}")
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


class LLMProtocolError(LLMError):
    """SSE 解析失败 / 缺少 response.completed / JSON 损坏。"""


class LLMCircuitOpenError(LLMError):
    """目标 endpoint 已熔断，本次调用未发出网络请求。"""

    def __init__(self, endpoint_id: str, state: str = "open") -> None:
        super().__init__(f"endpoint {endpoint_id} circuit is {state}")
        self.endpoint_id = endpoint_id
        self.state = state


class LLMRequestAbortedError(asyncio.CancelledError):
    """对局在等待共享并发槽位时已暂停或终止。"""


# ========== 返回结构 ==========


@dataclass
class LLMResult:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    prompt_cache_key: Optional[str] = None
    raw_response: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Endpoint:
    id: str
    label: str
    base_url: str
    api_key: str
    priority: int = 0
    active: bool = True
    supported_models: Optional[frozenset[str]] = None
    model_priority_overrides: Dict[str, int] = field(default_factory=dict, compare=False)

    @property
    def api_v1_base_url(self) -> str:
        base = (self.base_url or "").rstrip("/")
        return base if base.endswith("/v1") else f"{base}/v1"

    @property
    def runtime_key(self) -> str:
        return f"{self.id}|{self.api_v1_base_url}"

    def circuit_key(self, model: str) -> str:
        """HTTP/model faults are isolated so one unsupported model cannot poison an endpoint."""
        return f"{self.runtime_key}|model={model}"

    def supports_model(self, model: str) -> bool:
        return self.supported_models is None or model in self.supported_models

    def priority_for(self, model: str) -> int:
        return int(self.model_priority_overrides.get(model, self.priority))


@dataclass
class _CircuitState:
    state: str = "closed"
    consecutive_failures: int = 0
    opened_at: float = 0.0
    half_open_in_flight: int = 0


@dataclass
class _RuntimeMetrics:
    queue_wait_seconds_total: float = 0.0
    request_seconds_total: float = 0.0
    slot_acquisitions: int = 0
    outbound_requests: int = 0
    active_requests: int = 0
    max_active_requests: int = 0
    circuit_opened: int = 0
    circuit_rejected: int = 0


@dataclass
class _AggregateMetrics:
    endpoint_id: str
    model: str
    cache_namespace: str
    attempts: int = 0
    successes: int = 0
    failures: int = 0
    retries: int = 0
    circuit_rejections: int = 0
    circuit_opened: int = 0
    fallback_switches: int = 0
    http_statuses: Dict[str, int] = field(default_factory=dict)


class _SlotLease:
    def __init__(self, runtime: "LLMRuntime", semaphore: asyncio.Semaphore, endpoint_key: str, queue_wait: float) -> None:
        self.runtime = runtime
        self.semaphore = semaphore
        self.endpoint_key = endpoint_key
        self.queue_wait = queue_wait
        self.released = False

    def release(self, request_seconds: float = 0.0) -> None:
        if self.released:
            return
        self.released = True
        self.runtime._release_slot(self.semaphore, self.endpoint_key, request_seconds)


class LLMRuntime:
    """单进程内由所有对局共享的并发闸门与 endpoint 熔断状态。"""

    def __init__(
        self,
        *,
        max_concurrent_requests: int = 4,
        circuit_failure_threshold: int = 2,
        circuit_cooldown_seconds: float = 30.0,
        half_open_max_probes: int = 1,
        endpoint_failure_model_threshold: int = 2,
        endpoint_failure_window_seconds: float = 15.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_concurrent_requests = max(1, int(max_concurrent_requests))
        self.circuit_failure_threshold = max(1, int(circuit_failure_threshold))
        self.circuit_cooldown_seconds = max(0.0, float(circuit_cooldown_seconds))
        self.half_open_max_probes = max(1, int(half_open_max_probes))
        self.endpoint_failure_model_threshold = max(2, int(endpoint_failure_model_threshold))
        self.endpoint_failure_window_seconds = max(1.0, float(endpoint_failure_window_seconds))
        self._clock = clock
        self._lock = threading.Lock()
        self._semaphores: Dict[asyncio.AbstractEventLoop, asyncio.Semaphore] = {}
        self._circuits: Dict[str, _CircuitState] = {}
        self._circuit_endpoints: Dict[str, str] = {}
        self._endpoint_circuits: Dict[str, _CircuitState] = {}
        self._endpoint_failure_models: Dict[str, Dict[str, float]] = {}
        self._metrics: Dict[str, _RuntimeMetrics] = {}
        self._aggregates: Dict[tuple[str, str, str], _AggregateMetrics] = {}

    def configure(
        self,
        *,
        max_concurrent_requests: int,
        circuit_failure_threshold: int,
        circuit_cooldown_seconds: float,
        half_open_max_probes: int = 1,
        endpoint_failure_model_threshold: int = 2,
        endpoint_failure_window_seconds: float = 15.0,
    ) -> None:
        """启动阶段刷新策略；不会清空已经积累的熔断状态。"""
        with self._lock:
            self.max_concurrent_requests = max(1, int(max_concurrent_requests))
            self.circuit_failure_threshold = max(1, int(circuit_failure_threshold))
            self.circuit_cooldown_seconds = max(0.0, float(circuit_cooldown_seconds))
            self.half_open_max_probes = max(1, int(half_open_max_probes))
            self.endpoint_failure_model_threshold = max(2, int(endpoint_failure_model_threshold))
            self.endpoint_failure_window_seconds = max(1.0, float(endpoint_failure_window_seconds))

    def _semaphore_for_running_loop(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        with self._lock:
            semaphore = self._semaphores.get(loop)
            if semaphore is None:
                semaphore = asyncio.Semaphore(self.max_concurrent_requests)
                self._semaphores[loop] = semaphore
            return semaphore

    def _metrics_for(self, endpoint_key: str) -> _RuntimeMetrics:
        return self._metrics.setdefault(endpoint_key, _RuntimeMetrics())

    async def acquire_slot(
        self,
        endpoint_key: str,
        should_abort: Optional[Callable[[], bool]] = None,
    ) -> _SlotLease:
        semaphore = self._semaphore_for_running_loop()
        queued_at = self._clock()
        while True:
            if should_abort is not None and should_abort():
                raise LLMRequestAbortedError("game paused or ended while waiting for LLM capacity")
            try:
                await asyncio.wait_for(semaphore.acquire(), timeout=0.05)
                break
            except TimeoutError:
                continue

        queue_wait = max(0.0, self._clock() - queued_at)
        with self._lock:
            metrics = self._metrics_for(endpoint_key)
            metrics.queue_wait_seconds_total += queue_wait
            metrics.slot_acquisitions += 1
            metrics.active_requests += 1
            metrics.max_active_requests = max(metrics.max_active_requests, metrics.active_requests)
        return _SlotLease(self, semaphore, endpoint_key, queue_wait)

    def _release_slot(self, semaphore: asyncio.Semaphore, endpoint_key: str, request_seconds: float) -> None:
        with self._lock:
            metrics = self._metrics_for(endpoint_key)
            metrics.request_seconds_total += max(0.0, request_seconds)
            metrics.active_requests = max(0, metrics.active_requests - 1)
        semaphore.release()

    def begin_endpoint_request(
        self,
        endpoint_key: str,
        *,
        circuit_key: Optional[str] = None,
    ) -> tuple[bool, str]:
        now = self._clock()
        selected_circuit_key = circuit_key or endpoint_key
        with self._lock:
            self._circuit_endpoints[selected_circuit_key] = endpoint_key
            circuit = self._circuits.setdefault(selected_circuit_key, _CircuitState())
            endpoint_circuit = self._endpoint_circuits.setdefault(endpoint_key, _CircuitState())
            metrics = self._metrics_for(endpoint_key)
            if circuit.state == "open":
                if now - circuit.opened_at < self.circuit_cooldown_seconds:
                    metrics.circuit_rejected += 1
                    return False, "open"
                circuit.state = "half_open"
                circuit.half_open_in_flight = 0
            if circuit.state == "half_open":
                if circuit.half_open_in_flight >= self.half_open_max_probes:
                    metrics.circuit_rejected += 1
                    return False, "half_open"
                circuit.half_open_in_flight += 1
            if endpoint_circuit.state == "open":
                if now - endpoint_circuit.opened_at < self.circuit_cooldown_seconds:
                    if circuit.state == "half_open":
                        circuit.half_open_in_flight = max(0, circuit.half_open_in_flight - 1)
                    metrics.circuit_rejected += 1
                    return False, "endpoint_open"
                endpoint_circuit.state = "half_open"
                endpoint_circuit.half_open_in_flight = 0
            if endpoint_circuit.state == "half_open":
                if endpoint_circuit.half_open_in_flight >= self.half_open_max_probes:
                    if circuit.state == "half_open":
                        circuit.half_open_in_flight = max(0, circuit.half_open_in_flight - 1)
                    metrics.circuit_rejected += 1
                    return False, "endpoint_half_open"
                endpoint_circuit.half_open_in_flight += 1
            metrics.outbound_requests += 1
            return True, circuit.state

    def record_retry_request(self, endpoint_key: str) -> None:
        """Count an admitted logical request's retry without re-checking its circuit.

        Once the first attempt has passed the circuit gate, that same caller must
        be allowed to exhaust its configured retry budget. Newly arriving logical
        requests still go through ``begin_endpoint_request`` and can be rejected
        after the model circuit opens.
        """
        with self._lock:
            self._metrics_for(endpoint_key).outbound_requests += 1

    def record_success(self, circuit_key: str) -> None:
        with self._lock:
            circuit = self._circuits.setdefault(circuit_key, _CircuitState())
            circuit.state = "closed"
            circuit.consecutive_failures = 0
            circuit.opened_at = 0.0
            circuit.half_open_in_flight = 0
            endpoint_key = self._circuit_endpoints.get(circuit_key)
            if endpoint_key:
                endpoint_circuit = self._endpoint_circuits.setdefault(endpoint_key, _CircuitState())
                endpoint_circuit.state = "closed"
                endpoint_circuit.consecutive_failures = 0
                endpoint_circuit.opened_at = 0.0
                endpoint_circuit.half_open_in_flight = 0
                self._endpoint_failure_models.pop(endpoint_key, None)

    def record_failure(self, endpoint_key: str, *, circuit_key: Optional[str] = None) -> bool:
        now = self._clock()
        selected_circuit_key = circuit_key or endpoint_key
        with self._lock:
            self._circuit_endpoints[selected_circuit_key] = endpoint_key
            circuit = self._circuits.setdefault(selected_circuit_key, _CircuitState())
            metrics = self._metrics_for(endpoint_key)
            if circuit.state == "half_open":
                circuit.state = "open"
                circuit.opened_at = now
                circuit.half_open_in_flight = 0
                metrics.circuit_opened += 1
                return True
            if circuit.state == "open":
                return False
            circuit.consecutive_failures += 1
            if circuit.consecutive_failures >= self.circuit_failure_threshold:
                circuit.state = "open"
                circuit.opened_at = now
                circuit.half_open_in_flight = 0
                metrics.circuit_opened += 1
                return True
            return False

    def record_inconclusive_probe(self, circuit_key: str) -> None:
        """取消或非熔断类错误不能把 half-open 卡在探测占用态。"""
        with self._lock:
            circuit = self._circuits.setdefault(circuit_key, _CircuitState())
            if circuit.state == "half_open":
                circuit.state = "open"
                circuit.opened_at = self._clock()
                circuit.half_open_in_flight = 0

    def record_endpoint_transport_failure(
        self,
        endpoint_key: str,
        model: str,
        error: BaseException,
    ) -> bool:
        """记录渠道整体故障证据。

        网络/超时及 502/504 可由同一模型的连续失败触发；503 只有在短窗口
        内跨多个不同模型出现时才打开渠道层，避免不支持型号污染整个渠道。
        """

        now = self._clock()
        direct_transport_failure = isinstance(error, (LLMTimeoutError, LLMNetworkError))
        if isinstance(error, LLMHttpError) and error.status_code in {502, 504}:
            direct_transport_failure = True
        is_ambiguous_503 = isinstance(error, LLMHttpError) and error.status_code == 503
        if not direct_transport_failure and not is_ambiguous_503:
            return False

        with self._lock:
            circuit = self._endpoint_circuits.setdefault(endpoint_key, _CircuitState())
            metrics = self._metrics_for(endpoint_key)
            if circuit.state == "half_open":
                circuit.state = "open"
                circuit.opened_at = now
                circuit.half_open_in_flight = 0
                metrics.circuit_opened += 1
                return True
            if circuit.state == "open":
                return False

            if direct_transport_failure:
                circuit.consecutive_failures += 1
            else:
                recent = self._endpoint_failure_models.setdefault(endpoint_key, {})
                cutoff = now - self.endpoint_failure_window_seconds
                recent = {
                    model_id: failed_at
                    for model_id, failed_at in recent.items()
                    if failed_at >= cutoff
                }
                recent[model] = now
                self._endpoint_failure_models[endpoint_key] = recent
                circuit.consecutive_failures = len(recent)

            threshold = (
                self.circuit_failure_threshold
                if direct_transport_failure
                else self.endpoint_failure_model_threshold
            )
            if circuit.consecutive_failures >= threshold:
                circuit.state = "open"
                circuit.opened_at = now
                circuit.half_open_in_flight = 0
                metrics.circuit_opened += 1
                return True
            return False

    def record_endpoint_inconclusive_probe(self, endpoint_key: str) -> None:
        with self._lock:
            circuit = self._endpoint_circuits.setdefault(endpoint_key, _CircuitState())
            if circuit.state == "half_open":
                circuit.state = "open"
                circuit.opened_at = self._clock()
                circuit.half_open_in_flight = 0

    def snapshot(self, endpoint_key: str, *, circuit_key: Optional[str] = None) -> Dict[str, Any]:
        selected_circuit_key = circuit_key or endpoint_key
        with self._lock:
            circuit = self._circuits.setdefault(selected_circuit_key, _CircuitState())
            metrics = self._metrics_for(endpoint_key)
            return {
                "state": circuit.state,
                "consecutive_failures": circuit.consecutive_failures,
                "half_open_in_flight": circuit.half_open_in_flight,
                **vars(metrics),
            }

    def record_event(
        self,
        endpoint: Endpoint,
        model: str,
        cache_namespace: str,
        event: str,
        *,
        status_code: Optional[int] = None,
    ) -> None:
        key = (endpoint.runtime_key, model, cache_namespace)
        with self._lock:
            aggregate = self._aggregates.get(key)
            if aggregate is None:
                aggregate = _AggregateMetrics(
                    endpoint_id=endpoint.id,
                    model=model,
                    cache_namespace=cache_namespace,
                )
                self._aggregates[key] = aggregate
            field_name = {
                "attempt": "attempts",
                "success": "successes",
                "failure": "failures",
                "retry": "retries",
                "circuit_rejected": "circuit_rejections",
                "circuit_opened": "circuit_opened",
                "fallback": "fallback_switches",
            }.get(event)
            if field_name:
                setattr(aggregate, field_name, getattr(aggregate, field_name) + 1)
            if status_code is not None:
                status_key = str(status_code)
                aggregate.http_statuses[status_key] = aggregate.http_statuses.get(status_key, 0) + 1

    def snapshot_all(self) -> Dict[str, Any]:
        with self._lock:
            endpoints = {}
            for endpoint_key, metrics in self._metrics.items():
                circuits = [
                    circuit
                    for key, circuit in self._circuits.items()
                    if self._circuit_endpoints.get(key, key) == endpoint_key
                ]
                open_count = sum(circuit.state == "open" for circuit in circuits)
                half_open_count = sum(circuit.state == "half_open" for circuit in circuits)
                transport = self._endpoint_circuits.get(endpoint_key, _CircuitState())
                endpoint_state = (
                    "open"
                    if transport.state == "open"
                    else "half_open"
                    if transport.state == "half_open"
                    else "open"
                    if circuits and open_count == len(circuits)
                    else "half_open"
                    if half_open_count
                    else "closed"
                )
                endpoints[endpoint_key] = {
                    "state": endpoint_state,
                    "consecutive_failures": max(
                        (circuit.consecutive_failures for circuit in circuits),
                        default=0,
                    ),
                    "model_circuit_count": len(circuits),
                    "open_model_circuits": open_count,
                    "transport_state": transport.state,
                    "transport_consecutive_failures": transport.consecutive_failures,
                    **vars(metrics),
                }
            model_circuits = {
                key: {
                    "endpoint_key": self._circuit_endpoints.get(key, key),
                    "state": circuit.state,
                    "consecutive_failures": circuit.consecutive_failures,
                    "half_open_in_flight": circuit.half_open_in_flight,
                }
                for key, circuit in self._circuits.items()
                if key in self._circuit_endpoints
            }
            aggregates = []
            for metrics in self._aggregates.values():
                row = vars(metrics).copy()
                row["http_statuses"] = dict(metrics.http_statuses)
                row["success_rate"] = (
                    metrics.successes / metrics.attempts
                    if metrics.attempts
                    else 0.0
                )
                aggregates.append(row)
            aggregates.sort(key=lambda item: (item["endpoint_id"], item["model"], item["cache_namespace"]))
            return {
                "endpoints": endpoints,
                "model_circuits": model_circuits,
                "aggregates": aggregates,
            }


_PROCESS_LLM_RUNTIME: Optional[LLMRuntime] = None
_PROCESS_LLM_RUNTIME_LOCK = threading.Lock()


def get_process_llm_runtime(
    *,
    max_concurrent_requests: int = 4,
    circuit_failure_threshold: int = 2,
    circuit_cooldown_seconds: float = 30.0,
    half_open_max_probes: int = 1,
    endpoint_failure_model_threshold: int = 2,
    endpoint_failure_window_seconds: float = 15.0,
) -> LLMRuntime:
    global _PROCESS_LLM_RUNTIME
    with _PROCESS_LLM_RUNTIME_LOCK:
        if _PROCESS_LLM_RUNTIME is None:
            _PROCESS_LLM_RUNTIME = LLMRuntime(
                max_concurrent_requests=max_concurrent_requests,
                circuit_failure_threshold=circuit_failure_threshold,
                circuit_cooldown_seconds=circuit_cooldown_seconds,
                half_open_max_probes=half_open_max_probes,
                endpoint_failure_model_threshold=endpoint_failure_model_threshold,
                endpoint_failure_window_seconds=endpoint_failure_window_seconds,
            )
        else:
            _PROCESS_LLM_RUNTIME.configure(
                max_concurrent_requests=max_concurrent_requests,
                circuit_failure_threshold=circuit_failure_threshold,
                circuit_cooldown_seconds=circuit_cooldown_seconds,
                half_open_max_probes=half_open_max_probes,
                endpoint_failure_model_threshold=endpoint_failure_model_threshold,
                endpoint_failure_window_seconds=endpoint_failure_window_seconds,
            )
        return _PROCESS_LLM_RUNTIME


def peek_process_llm_runtime() -> Optional[LLMRuntime]:
    return _PROCESS_LLM_RUNTIME


# ========== 工具：拆 system / 非 system ==========


def split_instructions(messages: Sequence[Dict[str, Any]]) -> tuple[str, List[Dict[str, Any]]]:
    """把 messages 拆成 (合并后的 system 文本, 其余消息)。"""
    instructions = "\n\n".join(
        str(m.get("content", "")).strip()
        for m in messages
        if m.get("role") == "system" and str(m.get("content", "")).strip()
    ).strip()
    input_messages = [
        {"role": m.get("role", "user"), "content": m.get("content", "")}
        for m in messages
        if m.get("role") != "system"
    ]
    return instructions, input_messages


def extract_response_text(response: Dict[str, Any]) -> str:
    output_text = response.get("output_text")
    if isinstance(output_text, str) and output_text:
        return output_text
    parts: List[str] = []
    for item in response.get("output", []) or []:
        for content in item.get("content", []) or []:
            if content.get("type") == "output_text":
                parts.append(content.get("text", ""))
    return "".join(parts).strip()


def extract_cached_tokens(response: Dict[str, Any]) -> int:
    usage = response.get("usage") or {}
    return int(
        ((usage.get("input_tokens_details") or {}).get("cached_tokens"))
        or ((usage.get("prompt_tokens_details") or {}).get("cached_tokens"))
        or 0
    )


# ========== 客户端 ==========


# 4xx 中只有 429 视为可重试（限流）。
_RETRYABLE_HTTP_STATUSES = {408, 425, 429, 500, 502, 503, 504}


def parse_retry_after(value: Optional[str], *, now: Optional[datetime] = None) -> Optional[float]:
    if not value:
        return None
    raw = value.strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        pass
    try:
        retry_at = parsedate_to_datetime(raw)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        current = now or datetime.now(UTC)
        return max(0.0, (retry_at - current).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


class LLMClient:
    """对 Responses 风格流式接口的薄封装。"""

    def __init__(
        self,
        api_base_url: str = "",
        api_key: str = "",
        *,
        endpoints: Optional[List[Endpoint]] = None,
        default_timeout: float = 60.0,
        model_timeout_map: Optional[Dict[str, float]] = None,
        max_attempts: int = 3,
        max_attempts_per_endpoint: Optional[int] = None,
        attempt_budgets: Optional[Dict[str, int]] = None,
        backoff_schedule: Sequence[float] = (0.6, 1.8),
        jitter_ratio: float = 0.2,
        retryable_http: Optional[Sequence[int]] = None,
        add_log: Optional[Callable[..., Any]] = None,
        http_client_factory=None,
        runtime: Optional[LLMRuntime] = None,
        should_abort: Optional[Callable[[], bool]] = None,
        sleep_fn: Callable[[float], Any] = asyncio.sleep,
        random_fn: Callable[[], float] = random.random,
    ) -> None:
        if endpoints is None:
            endpoints = [
                Endpoint(
                    id="primary",
                    label="Primary",
                    base_url=api_base_url,
                    api_key=api_key,
                    priority=0,
                    active=True,
                )
            ]
        self.endpoints = sorted(
            [endpoint for endpoint in endpoints if endpoint.active],
            key=lambda endpoint: endpoint.priority,
        )
        first_endpoint = self.endpoints[0] if self.endpoints else Endpoint(
            id="primary",
            label="Primary",
            base_url=api_base_url,
            api_key=api_key,
            priority=0,
            active=True,
        )
        self.api_v1_base_url = first_endpoint.api_v1_base_url
        self.api_key = first_endpoint.api_key or ""
        self.default_timeout = float(default_timeout)
        self.model_timeout_map = dict(model_timeout_map or {})
        configured_attempts = max_attempts_per_endpoint if max_attempts_per_endpoint is not None else max_attempts
        self.max_attempts = max(1, int(configured_attempts))
        self.attempt_budgets = {
            "realtime": self.max_attempts,
            "background": 1,
            **{
                str(key): max(1, int(value))
                for key, value in (attempt_budgets or {}).items()
            },
        }
        self.backoff_schedule = tuple(backoff_schedule)
        self.jitter_ratio = max(0.0, float(jitter_ratio))
        self.retryable_http = set(int(status) for status in (retryable_http or _RETRYABLE_HTTP_STATUSES))
        self._add_log = add_log
        # 测试用：注入 httpx.AsyncClient 工厂（通常返回 AsyncClient(transport=MockTransport(...))).
        self._http_client_factory = http_client_factory or (lambda: httpx.AsyncClient())
        self.runtime = runtime or LLMRuntime()
        self._should_abort = should_abort
        self._sleep = sleep_fn
        self._random = random_fn

    def timeout_for(self, model: str) -> float:
        return float(self.model_timeout_map.get(model, self.default_timeout))

    @property
    def is_configured(self) -> bool:
        return any(endpoint.api_key for endpoint in self.endpoints)

    async def complete(
        self,
        *,
        model: str,
        instructions: str,
        input_messages: List[Dict[str, Any]],
        prompt_cache_key: str,
        temperature: Optional[float] = None,
        max_output_tokens: Optional[int] = None,
        response_format: Optional[str] = None,
        json_schema_name: Optional[str] = None,
        endpoint: Optional[Endpoint] = None,
        cache_namespace: str = "generic",
        admitted_retry: bool = False,
    ) -> LLMResult:
        """单次调用；失败抛 LLMError 子类。"""
        selected_endpoint = endpoint or (self.endpoints[0] if self.endpoints else None)
        if selected_endpoint is None:
            raise LLMProtocolError("no active LLM endpoint configured")
        payload: Dict[str, Any] = {
            "model": model,
            "input": input_messages,
            "temperature": 0.8 if temperature is None else temperature,
            "stream": True,
            "store": False,
            "prompt_cache_key": prompt_cache_key,
        }
        if instructions:
            payload["instructions"] = instructions
        if max_output_tokens is not None:
            payload["max_output_tokens"] = int(max_output_tokens)
        if response_format:
            if response_format == "json":
                payload["text"] = {"format": {"type": "json_object"}}
            elif response_format == "json_schema":
                schema_name = json_schema_name or "response_schema"
                payload["text"] = {"format": {"type": "json_schema", "name": schema_name}}
            elif response_format != "text":
                raise ValueError("response_format must be one of: text, json, json_schema")

        timeout = self.timeout_for(model)
        endpoint_key = selected_endpoint.runtime_key
        circuit_key = selected_endpoint.circuit_key(model)
        lease = await self.runtime.acquire_slot(endpoint_key, self._should_abort)
        request_started = time.monotonic()
        request_began = False
        try:
            if admitted_retry:
                self.runtime.record_retry_request(endpoint_key)
            else:
                allowed, circuit_state = self.runtime.begin_endpoint_request(
                    endpoint_key,
                    circuit_key=circuit_key,
                )
                if not allowed:
                    self.runtime.record_event(
                        selected_endpoint,
                        model,
                        cache_namespace,
                        "circuit_rejected",
                    )
                    raise LLMCircuitOpenError(selected_endpoint.id, circuit_state)
            request_began = True
            self.runtime.record_event(selected_endpoint, model, cache_namespace, "attempt")
            try:
                async with self._http_client_factory() as client:
                    async with client.stream(
                        "POST",
                        f"{selected_endpoint.api_v1_base_url}/responses",
                        headers={
                            "Authorization": f"Bearer {selected_endpoint.api_key}",
                            "Content-Type": "application/json",
                            "Accept": "text/event-stream",
                        },
                        json=payload,
                        timeout=timeout,
                    ) as resp:
                        if resp.status_code >= 400:
                            # 把 body 读出来供日志，但不要因为读取再次抛。
                            body_snippet = ""
                            try:
                                chunk = await resp.aread()
                                body_snippet = chunk.decode("utf-8", errors="replace")[:500]
                            except Exception:
                                pass
                            raise LLMHttpError(
                                resp.status_code,
                                f"HTTP {resp.status_code}: {body_snippet}".strip(),
                                retry_after_seconds=parse_retry_after(resp.headers.get("Retry-After")),
                            )
                        completed, created = await self._consume_sse(resp)
            except httpx.TimeoutException as e:
                raise LLMTimeoutError(str(e) or "timeout") from e
            except httpx.RequestError as e:
                raise LLMNetworkError(str(e) or e.__class__.__name__) from e

            if completed is None:
                raise LLMProtocolError("missing response.completed event")

            usage = completed.get("usage") or {}
            result = LLMResult(
                text=extract_response_text(completed),
                input_tokens=int(usage.get("input_tokens") or 0),
                output_tokens=int(usage.get("output_tokens") or 0),
                cached_tokens=extract_cached_tokens(completed),
                prompt_cache_key=(
                    completed.get("prompt_cache_key")
                    or (created or {}).get("prompt_cache_key")
                ),
                raw_response=completed,
            )
        except BaseException as exc:
            if request_began:
                status_code = getattr(exc, "status_code", None)
                self.runtime.record_event(
                    selected_endpoint,
                    model,
                    cache_namespace,
                    "failure",
                    status_code=status_code,
                )
                if self._trips_circuit(exc):
                    model_opened = self.runtime.record_failure(
                        endpoint_key,
                        circuit_key=circuit_key,
                    )
                    endpoint_opened = self.runtime.record_endpoint_transport_failure(
                        endpoint_key,
                        model,
                        exc,
                    )
                    if model_opened or endpoint_opened:
                        self.runtime.record_event(
                            selected_endpoint,
                            model,
                            cache_namespace,
                            "circuit_opened",
                        )
                else:
                    self.runtime.record_inconclusive_probe(circuit_key)
                    self.runtime.record_endpoint_inconclusive_probe(endpoint_key)
            raise
        else:
            self.runtime.record_success(circuit_key)
            self.runtime.record_event(selected_endpoint, model, cache_namespace, "success")
            return result
        finally:
            request_seconds = max(0.0, time.monotonic() - request_started) if request_began else 0.0
            lease.release(request_seconds)
            logger.debug(
                "llm endpoint=%s queue_wait_ms=%.1f request_ms=%.1f",
                selected_endpoint.id,
                lease.queue_wait * 1000,
                request_seconds * 1000,
            )

    async def complete_with_retry(
        self,
        *,
        model: str,
        instructions: str,
        input_messages: List[Dict[str, Any]],
        prompt_cache_key: str,
        temperature: Optional[float] = None,
        max_output_tokens: Optional[int] = None,
        response_format: Optional[str] = None,
        json_schema_name: Optional[str] = None,
        request_class: str = "realtime",
        cache_namespace: str = "generic",
    ) -> LLMResult:
        """带端点级退避重试；当前端点耗尽后降级到下一端点。"""
        last_exc: Optional[LLMError] = None
        max_attempts = self.attempt_budgets.get(request_class, self.max_attempts)
        candidate_endpoints = sorted(
            [endpoint for endpoint in self.endpoints if endpoint.supports_model(model)],
            key=lambda endpoint: (endpoint.priority_for(model), endpoint.priority, endpoint.id),
        )
        if not candidate_endpoints:
            raise LLMProtocolError(f"model_has_no_route: {model}")
        for endpoint_index, endpoint in enumerate(candidate_endpoints):
            retry_delay = 0.0
            for attempt in range(max_attempts):
                if self._should_abort is not None and self._should_abort():
                    raise LLMRequestAbortedError("game paused or ended before LLM attempt")
                if attempt > 0:
                    await self._sleep(retry_delay)
                    if self._should_abort is not None and self._should_abort():
                        raise LLMRequestAbortedError("game paused or ended during LLM retry backoff")
                try:
                    return await self.complete(
                        model=model,
                        instructions=instructions,
                        input_messages=input_messages,
                        prompt_cache_key=prompt_cache_key,
                        temperature=temperature,
                        max_output_tokens=max_output_tokens,
                        response_format=response_format,
                        json_schema_name=json_schema_name,
                        endpoint=endpoint,
                        cache_namespace=cache_namespace,
                        admitted_retry=attempt > 0,
                    )
                except LLMCircuitOpenError as e:
                    last_exc = e
                    logger.warning(
                        "llm endpoint=%s circuit=%s, skipping remaining attempts",
                        endpoint.id,
                        e.state,
                    )
                    break
                except LLMHttpError as e:
                    last_exc = e
                    # A 404 can be specific to this channel's model route. Do not
                    # retry the same URL, but give another bound channel a chance.
                    if e.status_code == 404:
                        break
                    if e.status_code not in self.retryable_http:
                        raise
                    if attempt + 1 < max_attempts:
                        retry_delay = self._retry_delay(attempt + 1, e)
                        self._log_retry(endpoint, model, cache_namespace, attempt + 1, max_attempts, retry_delay, e)
                except (LLMTimeoutError, LLMNetworkError, LLMProtocolError) as e:
                    last_exc = e
                    if attempt + 1 < max_attempts:
                        retry_delay = self._retry_delay(attempt + 1, e)
                        self._log_retry(endpoint, model, cache_namespace, attempt + 1, max_attempts, retry_delay, e)

            next_endpoint = (
                candidate_endpoints[endpoint_index + 1]
                if endpoint_index + 1 < len(candidate_endpoints)
                else None
            )
            if next_endpoint is not None:
                self.runtime.record_event(endpoint, model, cache_namespace, "fallback")
                self._log_endpoint_failure(endpoint, next_endpoint, model, cache_namespace, last_exc)
        assert last_exc is not None  # 进了循环就不可能没有异常
        raise last_exc

    @staticmethod
    def _trips_circuit(error: BaseException) -> bool:
        if isinstance(error, (LLMTimeoutError, LLMNetworkError)):
            return True
        return isinstance(error, LLMHttpError) and error.status_code in {502, 503, 504}

    def _retry_delay(self, attempt: int, error: Optional[LLMError]) -> float:
        delays = self.backoff_schedule or (0.6,)
        base_delay = float(delays[min(attempt - 1, len(delays) - 1)])
        jitter = base_delay * self.jitter_ratio * max(0.0, min(1.0, float(self._random())))
        retry_after = getattr(error, "retry_after_seconds", None)
        return max(base_delay + jitter, float(retry_after or 0.0))

    def _log_retry(
        self,
        endpoint: Endpoint,
        model: str,
        cache_namespace: str,
        attempt: int,
        max_attempts: int,
        delay: float,
        error: LLMError,
    ) -> None:
        self.runtime.record_event(endpoint, model, cache_namespace, "retry")
        logger.warning(
            "llm_retry endpoint=%s model=%s namespace=%s attempt=%d/%d delay=%.3fs error=%s status=%s",
            endpoint.id,
            model,
            cache_namespace,
            attempt,
            max_attempts,
            delay,
            type(error).__name__,
            getattr(error, "status_code", None),
            extra={
                "llm_event": {
                    "event": "retry",
                    "endpoint": endpoint.id,
                    "model": model,
                    "cache_namespace": cache_namespace,
                    "attempt": attempt,
                    "max_attempts": max_attempts,
                    "delay_seconds": delay,
                    "error_type": type(error).__name__,
                    "status_code": getattr(error, "status_code", None),
                }
            },
        )

    def _log_endpoint_failure(
        self,
        from_endpoint: Endpoint,
        to_endpoint: Endpoint,
        model: str,
        cache_namespace: str,
        error: Optional[LLMError],
    ) -> None:
        if self._add_log is None:
            return
        error_type = type(error).__name__ if error else ""
        status_code = getattr(error, "status_code", None)
        meta = {
            "event": "endpoint_failover",
            "from_endpoint": from_endpoint.id,
            "to_endpoint": to_endpoint.id,
            "model": model,
            "cache_namespace": cache_namespace,
            "error_type": error_type,
            # 不持久化异常原文：可能包含私有端点、凭据或上游响应正文。
            "error": error_type,
            "status_code": status_code,
        }
        try:
            self._add_log(
                "llm_trace",
                f"endpoint={from_endpoint.id} failed, failover to {to_endpoint.id}: {error_type}",
                audience=LogAudienceType.GOD,
                meta=meta,
            )
        except TypeError:
            # 外部旧回调尚未接入 audience；保持 legacy 私密位，不得默认公开错误详情。
            self._add_log("llm_trace", meta["error"], is_public=False, meta=meta)

    # ---------- SSE 解析 ----------

    async def _consume_sse(
        self, resp: httpx.Response
    ) -> tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        event_name = ""
        data_lines: List[str] = []
        created: Optional[Dict[str, Any]] = None
        completed: Optional[Dict[str, Any]] = None

        async for line in resp.aiter_lines():
            if line == "":
                if data_lines:
                    data = "\n".join(data_lines)
                    data_lines = []
                    if data != "[DONE]":
                        try:
                            parsed = json.loads(data)
                        except json.JSONDecodeError as e:
                            raise LLMProtocolError(f"bad SSE json: {e}") from e
                        if event_name == "response.created":
                            created = parsed.get("response")
                        elif event_name == "response.completed":
                            completed = parsed.get("response")
                event_name = ""
                continue
            if line.startswith(":"):
                continue
            if line.startswith("event:"):
                event_name = line[6:].strip()
                continue
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip())

        # 末尾如果没有空行收尾，把缓冲冲掉
        if data_lines:
            data = "\n".join(data_lines)
            if data != "[DONE]":
                try:
                    parsed = json.loads(data)
                except json.JSONDecodeError as e:
                    raise LLMProtocolError(f"bad SSE json: {e}") from e
                if event_name == "response.created":
                    created = parsed.get("response")
                elif event_name == "response.completed":
                    completed = parsed.get("response")

        return completed, created
