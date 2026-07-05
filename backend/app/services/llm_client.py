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
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence

import httpx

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

    def __init__(self, status_code: int, message: str = "") -> None:
        super().__init__(message or f"HTTP {status_code}")
        self.status_code = status_code


class LLMProtocolError(LLMError):
    """SSE 解析失败 / 缺少 response.completed / JSON 损坏。"""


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

    @property
    def api_v1_base_url(self) -> str:
        base = (self.base_url or "").rstrip("/")
        return base if base.endswith("/v1") else f"{base}/v1"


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
        backoff_schedule: Sequence[float] = (0.6, 1.8),
        retryable_http: Optional[Sequence[int]] = None,
        add_log: Optional[Callable[..., Any]] = None,
        http_client_factory=None,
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
        self.backoff_schedule = tuple(backoff_schedule)
        self.retryable_http = set(int(status) for status in (retryable_http or _RETRYABLE_HTTP_STATUSES))
        self._add_log = add_log
        # 测试用：注入 httpx.AsyncClient 工厂（通常返回 AsyncClient(transport=MockTransport(...))).
        self._http_client_factory = http_client_factory or (lambda: httpx.AsyncClient())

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
                        )
                    completed, created = await self._consume_sse(resp)
        except httpx.TimeoutException as e:
            raise LLMTimeoutError(str(e) or "timeout") from e
        except httpx.RequestError as e:
            raise LLMNetworkError(str(e) or e.__class__.__name__) from e

        if completed is None:
            raise LLMProtocolError("missing response.completed event")

        usage = completed.get("usage") or {}
        return LLMResult(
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
    ) -> LLMResult:
        """带端点级退避重试；当前端点耗尽后降级到下一端点。"""
        last_exc: Optional[LLMError] = None
        for endpoint_index, endpoint in enumerate(self.endpoints):
            for attempt in range(self.max_attempts):
                if attempt > 0:
                    # backoff_schedule 长度不足时取最后一个值兜底
                    delays = self.backoff_schedule or (0.6,)
                    delay = delays[min(attempt - 1, len(delays) - 1)]
                    await asyncio.sleep(delay)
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
                    )
                except LLMHttpError as e:
                    last_exc = e
                    if e.status_code not in self.retryable_http:
                        raise
                    logger.warning(
                        "llm endpoint=%s http %s, retrying (%d/%d): %s",
                        endpoint.id, e.status_code, attempt + 1, self.max_attempts, e,
                    )
                except (LLMTimeoutError, LLMNetworkError, LLMProtocolError) as e:
                    last_exc = e
                    logger.warning(
                        "llm endpoint=%s %s, retrying (%d/%d): %s",
                        endpoint.id, type(e).__name__, attempt + 1, self.max_attempts, e,
                    )

            next_endpoint = self.endpoints[endpoint_index + 1] if endpoint_index + 1 < len(self.endpoints) else None
            if next_endpoint is not None:
                self._log_endpoint_failure(endpoint, next_endpoint, model, last_exc)
        assert last_exc is not None  # 进了循环就不可能没有异常
        raise last_exc

    def _log_endpoint_failure(
        self,
        from_endpoint: Endpoint,
        to_endpoint: Endpoint,
        model: str,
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
            "error_type": error_type,
            "error": str(error) if error else "",
            "status_code": status_code,
        }
        try:
            self._add_log(
                "llm_failure",
                f"endpoint={from_endpoint.id} failed, failover to {to_endpoint.id}: {error_type}",
                is_public=False,
                meta=meta,
            )
        except TypeError:
            self._add_log("llm_failure", meta["error"], meta=meta)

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
