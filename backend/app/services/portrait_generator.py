"""Image generation client for role portraits."""

from __future__ import annotations

import base64
import json
import time
from pathlib import Path
from typing import Any, Dict, Iterator

import httpx


CONNECT_TIMEOUT = 30.0
READ_TIMEOUT = 300.0


def build_payload(prompt: str, *, model: str, tool_model: str, size: str, quality: str) -> Dict[str, Any]:
    return {
        "model": model,
        "instructions": prompt,
        "input": [{
            "role": "user",
            "content": [{"type": "input_text", "text": prompt}],
        }],
        "tools": [{
            "type": "image_generation",
            "action": "generate",
            "model": tool_model,
            "size": size,
            "quality": quality,
            "output_format": "webp",
        }],
        "stream": True,
    }


def iter_sse_events(chunks: Iterator[str]) -> Iterator[tuple[str, str]]:
    event_type = ""
    data_lines: list[str] = []
    buffer = ""
    for chunk in chunks:
        buffer += chunk
        while "\n" in buffer:
            line, buffer = buffer.split("\n", 1)
            line = line.rstrip("\r")
            if not line:
                if event_type or data_lines:
                    yield event_type or "", "\n".join(data_lines)
                event_type = ""
                data_lines = []
                continue
            if line.startswith(":"):
                continue
            if line.startswith("event:"):
                event_type = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
    if event_type or data_lines:
        yield event_type or "", "\n".join(data_lines)


def extract_image_b64(payload: Any) -> tuple[str, str | None] | None:
    if not isinstance(payload, dict):
        return None
    for direct in ("b64_json", "result", "partial_image_b64"):
        if payload.get(direct):
            return payload[direct], payload.get("mime_type")
    item = payload.get("item")
    if isinstance(item, dict):
        if item.get("result"):
            return item["result"], item.get("mime_type")
        content = item.get("content")
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("result"):
                    return part["result"], part.get("mime_type")
    data = payload.get("data")
    if isinstance(data, list):
        for entry in data:
            if isinstance(entry, dict) and entry.get("b64_json"):
                return entry["b64_json"], entry.get("mime_type")
    return None


async def _collect_stream_text(resp: httpx.Response) -> list[str]:
    chunks: list[str] = []
    async for chunk in resp.aiter_text():
        chunks.append(chunk)
    return chunks


async def stream_one_image(client: httpx.AsyncClient, url: str, headers: dict, payload: dict) -> bytes | None:
    final_b64: str | None = None
    last_partial_b64: str | None = None
    async with client.stream(
        "POST",
        url,
        headers=headers,
        json=payload,
        timeout=httpx.Timeout(READ_TIMEOUT, connect=CONNECT_TIMEOUT),
    ) as resp:
        if resp.status_code >= 400:
            body = (await resp.aread()).decode("utf-8", errors="replace")[:800]
            raise httpx.HTTPStatusError(f"HTTP {resp.status_code}: {body}", request=resp.request, response=resp)
        chunks = await _collect_stream_text(resp)

    for event_type, data_text in iter_sse_events(iter(chunks)):
        if not data_text:
            continue
        try:
            data = json.loads(data_text)
        except json.JSONDecodeError:
            continue
        got = extract_image_b64(data)
        if not got:
            continue
        b64, _ = got
        if "partial_image" in (event_type or ""):
            last_partial_b64 = b64
        else:
            final_b64 = b64
    chosen = final_b64 or last_partial_b64
    return base64.b64decode(chosen) if chosen else None


async def generate_one_image(
    *,
    prompt: str,
    model: str,
    size: str,
    quality: str,
    image_tool_model: str,
    api_url: str,
    api_key: str,
    out_path: Path,
) -> Dict[str, Any]:
    if not api_url:
        raise ValueError("WEREWOLF_IMAGE_API_URL 未配置")
    if not api_key:
        raise ValueError("WEREWOLF_IMAGE_API_KEY 未配置")
    payload = build_payload(prompt, model=model, tool_model=image_tool_model, size=size, quality=quality)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }
    started = time.perf_counter()
    async with httpx.AsyncClient(http2=False, follow_redirects=True) as client:
        img_bytes = await stream_one_image(client, api_url, headers, payload)
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    if not img_bytes:
        raise RuntimeError("empty_stream")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(img_bytes)
    return {
        "file_size": len(img_bytes),
        "generation_ms": elapsed_ms,
    }
