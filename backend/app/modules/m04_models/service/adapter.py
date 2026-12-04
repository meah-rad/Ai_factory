"""OpenAI Compatible 适配器 —— 第一批 2 个供应商（a6api / loctek）唯一的差异。

为什么先做「OpenAI 兼容」而不是逐个厂商 SDK
--------------------------------------------
国内中转站与自建网关几乎都暴露 `/v1/chat/completions` 与 `/v1/models`；
只要协议一致，换供应商就只是换 `base_url + api_key + model` 三个值，
**上层的 Agent 代码完全不需要知道背后是谁**。这是 M03 能「多 Provider 适配」的前提。

协议差异的兜底
--------------
- `/models` 不是必需能力：有些网关不实现，测试时退化为「只测 chat」。
- 用量字段可能缺失：缺失时按字符数估算（`len/4` 向上取整），并在 `usage_estimated` 标注。
- 上游错误一律包成 `ProviderRequestError`，由 service 转成平台错误码，**不把上游原文直接透给用户**。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

import httpx
import httpcore

from app.modules.m04_models.service.transport import AddressFailoverTransport

_DEFAULT_TIMEOUT = httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=10.0)


class ProviderRequestError(Exception):
    """上游返回非 2xx 或不可解析。"""

    def __init__(
        self,
        message: str,
        *,
        upstream_status: int | None = None,
        upstream_code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.upstream_status = upstream_status
        self.upstream_code = upstream_code
        # 推理模型把预算全花在 reasoning_content 上、正文字段为空：
        # 这不是「上游坏了」，而是「预算不够」，调用方可以按需放大预算重试。
        self.reasoning_only = False


@dataclass(frozen=True, slots=True)
class ToolCall:
    """模型请求调用一个工具。`arguments` 是原始 JSON 字符串，由调用方解析。"""

    id: str
    name: str
    arguments: str


@dataclass(frozen=True, slots=True)
class ChatResult:
    content: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    usage_estimated: bool
    latency_ms: int
    finish_reason: str | None = None
    raw_usage: dict[str, Any] = field(default_factory=dict)
    tool_calls: tuple[ToolCall, ...] = ()


def _estimate_tokens(text: str) -> int:
    """粗略估算：英文字符约 4 个 1 token，中文约 1 字 1 token；取偏大的估计。"""
    if not text:
        return 0
    return max(1, (len(text) + 2) // 4 + text.count("\u4e00") // 2)


class OpenAICompatibleClient:
    """一个供应商实例 = base_url + api_key 的轻量封装（无状态，可复用）。"""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        timeout: httpx.Timeout | None = None,
        resolve_ips: str | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout or _DEFAULT_TIMEOUT
        self._resolve_ips = [
            part.strip() for part in (resolve_ips or "").split(",") if part.strip()
        ]

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def _request(
        self, method: str, path: str, *, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                transport=AddressFailoverTransport(override_addresses=self._resolve_ips),
            ) as client:
                response = await client.request(
                    method, url, headers=self._headers(), json=payload
                )
        except httpx.TimeoutException as exc:
            raise ProviderRequestError("上游请求超时", upstream_status=None) from exc
        except httpx.HTTPError as exc:
            raise ProviderRequestError(
                f"无法连接上游：{exc.__class__.__name__}（{exc}）"
            ) from exc
        except httpcore.HTTPError as exc:
            # 自建的故障转移传输层直接把 httpcore 异常抛上来，httpx 不会再包装一次；
            # 这里兜底，避免任何链路异常变成平台的 500。
            raise ProviderRequestError(
                f"上游连接异常：{exc.__class__.__name__}（{exc}）"
            ) from exc

        if response.status_code >= 400:
            upstream_code, upstream_message = _parse_error(response)
            raise ProviderRequestError(
                upstream_message or f"上游返回 {response.status_code}",
                upstream_status=response.status_code,
                upstream_code=upstream_code,
            )
        try:
            data = response.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise ProviderRequestError(
                "上游返回的不是 JSON（base_url 可能指向了网页而不是 API）",
                upstream_status=response.status_code,
            ) from exc
        if not isinstance(data, dict):
            raise ProviderRequestError(
                "上游返回的 JSON 结构不符合 OpenAI 协议",
                upstream_status=response.status_code,
            )
        return data

    async def list_models(self) -> list[str]:
        data = await self._request("GET", "/models")
        items = data.get("data")
        if not isinstance(items, list):
            raise ProviderRequestError("`/models` 响应缺少 `data` 数组")
        return sorted(
            {str(item.get("id")) for item in items if isinstance(item, dict) and item.get("id")}
        )

    async def chat(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 1024,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResult:
        started = time.perf_counter()
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        data = await self._request("POST", "/chat/completions", payload=payload)
        latency_ms = int((time.perf_counter() - started) * 1000)

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ProviderRequestError("上游响应缺少 `choices`")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = (message or {}).get("content") if isinstance(message, dict) else None
        finish_reason: str | None = choices[0].get("finish_reason")
        tool_calls = _parse_tool_calls(message if isinstance(message, dict) else None)
        if not isinstance(content, str) or not content.strip():
            # 调工具的回合 content 允许为空（OpenAI 协议），只要带 tool_calls 就是正常响应。
            if tool_calls:
                content = ""
            else:
                # 推理模型（如 glm-5.x 的思考模式）会把 max_tokens 先花在 reasoning_content 上，
                # 预算太小就会「只有推理、没有正文」。这不是协议错误，必须让调用方看懂原因。
                reasoning = (
                    message.get("reasoning_content") if isinstance(message, dict) else None
                )
                if reasoning:
                    error = ProviderRequestError(
                        "上游只返回了推理内容、没有正文（推理模型请调大 max_tokens）",
                        upstream_code=str(finish_reason or "no_content"),
                    )
                    error.reasoning_only = True
                    raise error
                raise ProviderRequestError("上游响应里没有文本内容")

        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        total_tokens = int(usage.get("total_tokens") or prompt_tokens + completion_tokens)
        estimated = False
        if prompt_tokens <= 0 and completion_tokens <= 0:
            prompt_tokens = sum(_estimate_tokens(m.get("content") or "") for m in messages)
            completion_tokens = _estimate_tokens(content)
            total_tokens = prompt_tokens + completion_tokens
            estimated = True

        return ChatResult(
            content=content.strip(),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            usage_estimated=estimated,
            latency_ms=latency_ms,
            finish_reason=str(finish_reason) if finish_reason else None,
            raw_usage=usage,
            tool_calls=tool_calls,
        )


def _parse_tool_calls(message: dict[str, Any] | None) -> tuple[ToolCall, ...]:
    """把 OpenAI 风格 `message.tool_calls` 归一成不可变结构；坏条目直接跳过。"""
    if not isinstance(message, dict):
        return ()
    raw = message.get("tool_calls")
    if not isinstance(raw, list):
        return ()
    calls: list[ToolCall] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        function = item.get("function")
        if not isinstance(function, dict):
            continue
        name = function.get("name")
        if not isinstance(name, str) or not name:
            continue
        arguments = function.get("arguments")
        calls.append(
            ToolCall(
                id=str(item.get("id") or f"call_{len(calls)}"),
                name=name,
                arguments=arguments if isinstance(arguments, str) else "{}",
            )
        )
    return tuple(calls)


def _parse_error(response: httpx.Response) -> tuple[str | None, str | None]:
    """从 OpenAI 风格错误体里取出 code 与 message。"""
    try:
        data = response.json()
    except (json.JSONDecodeError, ValueError):
        return None, None
    if not isinstance(data, dict):
        return None, None
    error = data.get("error")
    if isinstance(error, dict):
        code = error.get("code") or error.get("type")
        message = error.get("message")
        return (
            str(code) if code else None,
            str(message) if message else None,
        )
    if isinstance(error, str):
        return None, error
    return None, None
