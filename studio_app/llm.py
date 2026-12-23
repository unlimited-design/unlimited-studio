"""Job-scoped OpenRouter and direct DeepSeek client (no fallback, full provenance)."""
from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
import hashlib
import json
import os
import re
import time
from typing import Any

import requests

from studio_app.astra_route import MODEL as MODEL_ID, ENDPOINT, PROVIDER, KEY_ENV
from .cloud_config import configuration_errors


@dataclass(frozen=True)
class Route:
    id: str
    name: str
    key: str
    endpoint: str
    model: str


DEEPSEEK = Route("deepseek", "DeepSeek", "DEEPSEEK_API_KEY",
                 "https://api.deepseek.com/chat/completions", "deepseek-flash")
_selected = ContextVar("studio_director", default="openrouter")


def route_for(provider: str) -> Route:
    if provider == "openrouter":
        return Route("openrouter", PROVIDER, KEY_ENV, ENDPOINT, MODEL_ID)
    if provider == DEEPSEEK.id:
        return DEEPSEEK
    raise ValueError("常规生成仅支持 OpenRouter 或 DeepSeek 官方 API，请选择模型后新建任务")


def current_route() -> Route:
    return route_for(_selected.get())


def with_director(func):
    """Scope the keyword-only provider to one regular job, including its worker contexts."""
    @wraps(func)
    def run(*args, **kwargs):
        route = route_for(kwargs.get("provider", "openrouter"))
        token = _selected.set(route.id)
        try:
            return func(*args, **kwargs)
        finally:
            _selected.reset(token)
    return run


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def require_model_key() -> str:
    key = current_route().key
    errors = configuration_errors([key])
    if errors:
        raise RuntimeError(errors[0])
    return os.environ[key].strip()


def _strip_code_fence(text: str) -> str:
    cleaned = text.strip()
    fence = re.match(r"^```(?:json|javascript|js|ts|tsx)?\s*\n(.*?)\n```$", cleaned, re.S | re.I)
    if fence:
        return fence.group(1).strip()
    return cleaned


def check_model(stage: str, actual_model: Any) -> None:
    route = current_route()
    # The official alias can be returned as its versioned Flash model ID.
    pattern = (r"deepseek-(?:v4\.1-)?flash" if route == DEEPSEEK else re.escape(route.model))
    if not isinstance(actual_model, str) or not re.fullmatch(pattern + r"(?:-\d{4,8})?", actual_model, re.I):
        raise RuntimeError(
            f"{stage} returned unexpected model {actual_model!r} (expected {route.model!r}). No fallback."
        )


def chat_complete(
    *,
    stage: str,
    messages: list[dict[str, Any]],
    json_mode: bool = False,
    max_tokens: int = 16000,
    temperature: float = 0.25,
    timeout: int = 180,
) -> tuple[str, dict[str, Any]]:
    """Call the selected director with strict model and completion checks."""
    route = current_route()
    token = require_model_key()
    payload: dict[str, Any] = {
        "model": route.model,
        "messages": messages,
        "stream": True,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    if route == DEEPSEEK:
        payload["thinking"] = {"type": "disabled"}
    else:
        payload["provider"] = {"allow_fallbacks": False}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    body_str = json.dumps(payload, ensure_ascii=False)
    body_bytes = body_str.encode("utf-8")
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }

    actual_model: Any = None
    finish_reason: Any = None
    content = ""
    usage: dict[str, Any] = {}
    transient_errors = (
        requests.exceptions.ConnectionError,
        requests.exceptions.Timeout,
        requests.exceptions.ChunkedEncodingError,
    )

    started = time.monotonic()
    retries = []
    for attempt in range(3):
        first_content = None
        try:
            with requests.post(
                route.endpoint,
                data=body_bytes,
                headers=headers,
                timeout=(15, min(timeout, 120)),
                allow_redirects=False,
                stream=True,
            ) as resp:
                if resp.status_code in (502, 503, 504) and attempt < 2:
                    retries.append(str(resp.status_code))
                    time.sleep(3 * (attempt + 1))
                    continue
                if resp.status_code != 200:
                    hint = {
                        401: f"请检查 .env 中的 {route.key} 并重启工作台",
                        402: "请检查账户余额和密钥额度",
                        403: "请检查模型权限和密钥额度",
                        429: "请求频率或并发超限，请稍后重试",
                    }.get(resp.status_code, "")
                    raise RuntimeError(f"{stage} {route.name} HTTP {resp.status_code} {hint}".rstrip())

                ctype = (resp.headers.get("Content-Type") or "").lower()
                if "text/event-stream" not in ctype and not ctype.startswith("text/plain"):
                    data = resp.json()
                    actual_model = data.get("model")
                    choices = data.get("choices") or []
                    if not choices:
                        raise RuntimeError(f"{stage} returned empty choices.")
                    choice = choices[0]
                    finish_reason = choice.get("finish_reason")
                    content = ((choice.get("message") or {}).get("content") or "").strip()
                    usage = data.get("usage") or {}
                else:
                    resp.encoding = "utf-8"
                    parts: list[str] = []
                    actual_model = None
                    finish_reason = None
                    usage = {}
                    saw_chunk = False
                    for raw_line in resp.iter_lines(decode_unicode=True):
                        if not raw_line:
                            continue
                        line = raw_line.strip()
                        if line.startswith(":"):
                            continue
                        if not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        chunk = json.loads(data_str)
                        if isinstance(chunk.get("error"), dict):
                            raise RuntimeError(f"{stage} {route.name} stream error")
                        saw_chunk = True
                        if chunk.get("model"):
                            actual_model = chunk["model"]
                            check_model(stage, actual_model)
                        if isinstance(chunk.get("usage"), dict) and chunk["usage"]:
                            usage = chunk["usage"]
                        choices = chunk.get("choices") or []
                        if choices:
                            c0 = choices[0]
                            delta = c0.get("delta") or {}
                            piece = delta.get("content")
                            if piece:
                                if first_content is None:
                                    first_content = time.monotonic()
                                parts.append(piece)
                            if c0.get("finish_reason"):
                                finish_reason = c0["finish_reason"]
                    else:
                        # Some gateways close cleanly between SSE records on disconnect.
                        if saw_chunk and finish_reason is None and actual_model:
                            raise requests.exceptions.ChunkedEncodingError("Premature SSE EOF")
                    if not saw_chunk:
                        raise requests.exceptions.ChunkedEncodingError("Empty SSE stream")
                    content = "".join(parts).strip()
                break
        except transient_errors as exc:
            retries.append(type(exc).__name__)
            if attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            detail = type(exc).__name__
            raise RuntimeError(f"{stage} {route.name} request failed: {detail}") from None
        except requests.RequestException as exc:
            detail = type(exc).__name__
            raise RuntimeError(f"{stage} {route.name} request failed: {detail}") from None

    check_model(stage, actual_model)

    if finish_reason != "stop":
        raise RuntimeError(
            f"{stage} response incomplete (finish_reason={finish_reason!r}, chars={len(content)})."
        )

    if not content:
        raise RuntimeError(f"{stage} returned empty content.")

    meta = {
        "stage": stage,
        "elapsed_s": round(time.monotonic() - started, 3),
        "first_content_s": round(first_content - started, 3) if first_content is not None else None,
        "retries": retries,
        "provider": route.name,
        "requested_model": route.model,
        "actual_model": actual_model,
        "finish_reason": finish_reason,
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "request_sha256": sha256_text(body_str),
        "response_sha256": sha256_text(content),
    }
    return content, meta


def chat_json(
    *,
    stage: str,
    messages: list[dict[str, Any]],
    max_tokens: int = 8000,
    temperature: float = 0.25,
) -> tuple[dict[str, Any], dict[str, Any]]:
    raw, meta = chat_complete(
        stage=stage,
        messages=messages,
        json_mode=True,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    cleaned = _strip_code_fence(raw)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{stage} returned invalid JSON: {exc}") from None
    if not isinstance(parsed, dict):
        raise ValueError(f"{stage} expected a JSON object, got {type(parsed).__name__}")
    return parsed, meta


def chat_code(
    *,
    stage: str,
    messages: list[dict[str, Any]],
    max_tokens: int = 16000,
    temperature: float = 0.25,
) -> tuple[str, dict[str, Any]]:
    raw, meta = chat_complete(
        stage=stage,
        messages=messages,
        json_mode=False,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    return _strip_code_fence(raw), meta
