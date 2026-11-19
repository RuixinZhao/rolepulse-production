"""Minimal OpenAI-compatible client for iFlytek Spark HTTP API."""

from __future__ import annotations

import asyncio
import base64
from email.utils import formatdate
import hashlib
import hmac
import json
from typing import Any, Mapping
from urllib.parse import urlencode, urlparse
from uuid import uuid4

import httpx
import websockets


class SparkConfigurationError(RuntimeError):
    """Raised when the local Spark API configuration is incomplete."""


class SparkApiError(RuntimeError):
    """Raised when Spark cannot return a usable JSON object."""


class SparkClient:
    def __init__(
        self,
        *,
        api_password: str,
        provider: str = "spark",
        base_url: str,
        model: str,
        timeout_seconds: float = 90,
        max_tokens: int = 6000,
        max_retries: int = 2,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_password.strip():
            raise SparkConfigurationError("尚未配置 SPARK_API_PASSWORD")
        self._provider = provider
        self._label = "DeepSeek" if provider == "deepseek" else "星火"
        self._api_password = api_password.strip()
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout = timeout_seconds
        self._max_tokens = max_tokens
        self._max_retries = max(0, max_retries)
        self._transport = transport
        self._http_client: httpx.AsyncClient | None = None

    async def _get_http_client(self) -> httpx.AsyncClient:
        """Reuse the connection pool while concurrent requests share a loop."""
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(
                timeout=self._timeout,
                transport=self._transport,
            )
        return self._http_client

    async def aclose(self) -> None:
        if self._http_client is not None and not self._http_client.is_closed:
            await self._http_client.aclose()

    async def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: Mapping[str, Any] | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        request_max_tokens = self._max_tokens if max_tokens is None else min(
            self._max_tokens,
            max(1, max_tokens),
        )
        # DeepSeek rejects JSON Object mode unless a message explicitly mentions JSON.
        if self._provider == "deepseek" and response_schema is None and "json" not in system_prompt.lower():
            system_prompt += "\n请仅返回一个有效的 JSON 对象。"
        request_payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "temperature": 0.1,
            "top_k": 1,
            "max_tokens": request_max_tokens,
            "response_format": {"type": "json_object"},
        }
        if response_schema is not None:
            function_name = "emit_role_graph_draft"
            request_payload.pop("response_format")
            request_payload.update(
                {
                    "tools": [
                        {
                            "type": "function",
                            "function": {
                                "name": function_name,
                                "description": (
                                    "按照给定 JSON Schema 返回岗位知识图谱语义草稿"
                                ),
                                "parameters": dict(response_schema),
                            },
                        }
                    ],
                    # Ultra currently honors the documented string mode more
                    # consistently than the equivalent forced-function object.
                    # There is only one function in the request, so "required"
                    # still forces this exact schema-producing call.
                    "tool_choice": "required",
                    "tool_calls_switch": True,
                }
            )
        if self._provider == "deepseek":
            request_payload.pop("top_k", None)
            request_payload.pop("tool_calls_switch", None)
            if response_schema is not None:
                request_payload["tool_choice"] = {
                    "type": "function", "function": {"name": "emit_role_graph_draft"},
                }
        headers = {
            "Authorization": f"Bearer {self._api_password}",
            "Content-Type": "application/json",
        }

        last_error: Exception | None = None
        client = await self._get_http_client()
        for attempt in range(self._max_retries + 1):
            try:
                response = await client.post(
                    f"{self._base_url}/chat/completions",
                    headers=headers,
                    json=request_payload,
                )
                if response.status_code in {408, 409, 429} or (
                    500 <= response.status_code < 600
                ):
                    raise httpx.HTTPStatusError(
                        f"{self._label} 服务暂时不可用",
                        request=response.request,
                        response=response,
                    )
                response.raise_for_status()
                return self._extract_json_object(response.json())
            except (
                httpx.TimeoutException,
                httpx.TransportError,
                httpx.HTTPStatusError,
            ) as error:
                last_error = error
                retryable = not isinstance(
                    error,
                    httpx.HTTPStatusError,
                ) or error.response.status_code in {
                    408,
                    409,
                    429,
                    500,
                    502,
                    503,
                    504,
                }
                if not retryable or attempt >= self._max_retries:
                    break
                await asyncio.sleep(0.4 * (2**attempt))
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
                raise SparkApiError(f"{self._label} 返回内容不是有效 JSON 对象") from error

        if isinstance(last_error, httpx.HTTPStatusError):
            status_code = last_error.response.status_code
            if status_code in {401, 403}:
                raise SparkApiError(
                    f"{self._label} API 鉴权失败，请检查服务端密钥和模型权限"
                ) from last_error
            raise SparkApiError(
                f"{self._label} API 请求失败（HTTP {status_code}）"
            ) from last_error
        raise SparkApiError(f"连接{self._label} API 失败或请求超时") from last_error

    @staticmethod
    def _extract_json_object(payload: Any) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise TypeError("response must be an object")
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise KeyError("choices")
        first = choices[0]
        if not isinstance(first, dict):
            raise TypeError("choice must be an object")
        message = first.get("message")
        if not isinstance(message, dict):
            raise KeyError("message")

        tool_calls = message.get("tool_calls")
        if isinstance(tool_calls, dict):
            tool_calls = [tool_calls]
        if isinstance(tool_calls, list):
            for tool_call in tool_calls:
                if not isinstance(tool_call, dict):
                    continue
                function = tool_call.get("function")
                if not isinstance(function, dict):
                    continue
                arguments = function.get("arguments")
                if isinstance(arguments, dict):
                    return arguments
                if isinstance(arguments, str):
                    value: Any = json.loads(arguments)
                    # Spark X2 can serialize function arguments twice, e.g.
                    # `"{\"ok\": true}"`, instead of returning the JSON object
                    # directly. Decode once more before validating the schema.
                    if isinstance(value, str):
                        value = json.loads(value)
                    if not isinstance(value, dict):
                        raise TypeError("function arguments must be an object")
                    return value

        content = message.get("content")
        if not isinstance(content, str):
            raise TypeError("message content must be text")
        text = content.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()
        value = json.loads(text)
        if not isinstance(value, dict):
            raise TypeError("model JSON must be an object")
        return value


class SparkWebSocketClient:
    """Spark Ultra WebSocket client using the documented HMAC URL auth."""

    def __init__(
        self,
        *,
        app_id: str,
        api_key: str,
        api_secret: str,
        ws_url: str,
        domain: str,
        timeout_seconds: float = 90,
        max_tokens: int = 6000,
        max_retries: int = 2,
    ) -> None:
        if not all(
            value.strip() for value in (app_id, api_key, api_secret)
        ):
            raise SparkConfigurationError(
                "尚未完整配置 SPARK_APP_ID、SPARK_API_KEY、SPARK_API_SECRET"
            )
        parsed = urlparse(ws_url)
        if parsed.scheme != "wss" or not parsed.hostname or not parsed.path:
            raise SparkConfigurationError("SPARK_WS_URL 必须是有效的 wss 地址")
        self._app_id = app_id.strip()
        self._api_key = api_key.strip()
        self._api_secret = api_secret.strip()
        self._ws_url = ws_url
        self._domain = domain
        self._timeout = timeout_seconds
        self._max_tokens = max_tokens
        self._max_retries = max(0, max_retries)

    def _authenticated_url(self) -> str:
        parsed = urlparse(self._ws_url)
        host = parsed.hostname
        assert host is not None
        date_value = formatdate(timeval=None, localtime=False, usegmt=True)
        signature_origin = (
            f"host: {host}\n"
            f"date: {date_value}\n"
            f"GET {parsed.path} HTTP/1.1"
        )
        signature = base64.b64encode(
            hmac.new(
                self._api_secret.encode("utf-8"),
                signature_origin.encode("utf-8"),
                digestmod=hashlib.sha256,
            ).digest()
        ).decode("utf-8")
        authorization_origin = (
            f'api_key="{self._api_key}", algorithm="hmac-sha256", '
            'headers="host date request-line", '
            f'signature="{signature}"'
        )
        authorization = base64.b64encode(
            authorization_origin.encode("utf-8")
        ).decode("utf-8")
        query = urlencode(
            {
                "authorization": authorization,
                "date": date_value,
                "host": host,
            }
        )
        return f"{self._ws_url}?{query}"

    async def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: Mapping[str, Any] | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        request_max_tokens = self._max_tokens if max_tokens is None else min(
            self._max_tokens,
            max(1, max_tokens),
        )
        request_payload = {
            "header": {
                "app_id": self._app_id,
                "uid": f"jobgraph_{uuid4().hex[:16]}",
            },
            "parameter": {
                "chat": {
                    "domain": self._domain,
                    "temperature": 0.1,
                    "top_k": 1,
                    "max_tokens": request_max_tokens,
                }
            },
            "payload": {
                "message": {
                    "text": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ]
                }
            },
        }
        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                parts: list[str] = []
                async with asyncio.timeout(self._timeout):
                    async with websockets.connect(
                        self._authenticated_url(),
                        open_timeout=self._timeout,
                        close_timeout=10,
                    ) as socket:
                        await socket.send(
                            json.dumps(
                                request_payload,
                                ensure_ascii=False,
                                separators=(",", ":"),
                            )
                        )
                        async for raw_message in socket:
                            message = json.loads(raw_message)
                            if not isinstance(message, dict):
                                raise SparkApiError("星火 WebSocket 返回格式错误")
                            header = message.get("header")
                            if not isinstance(header, dict):
                                raise SparkApiError("星火 WebSocket 缺少响应头")
                            code = header.get("code")
                            if code != 0:
                                if code in {10005, 10006, 10007, 11200}:
                                    raise SparkApiError(
                                        f"星火 WebSocket 鉴权或授权失败（{code}）"
                                    )
                                raise SparkApiError(
                                    f"星火 WebSocket 请求失败（{code}）"
                                )
                            payload = message.get("payload")
                            if not isinstance(payload, dict):
                                continue
                            choices = payload.get("choices")
                            if not isinstance(choices, dict):
                                continue
                            text_items = choices.get("text")
                            if isinstance(text_items, list):
                                for item in text_items:
                                    if (
                                        isinstance(item, dict)
                                        and isinstance(item.get("content"), str)
                                    ):
                                        parts.append(item["content"])
                            if choices.get("status") == 2:
                                break
                if not parts:
                    raise SparkApiError("星火 WebSocket 未返回模型内容")
                return SparkClient._extract_json_object(
                    {
                        "choices": [
                            {
                                "message": {
                                    "content": "".join(parts),
                                }
                            }
                        ]
                    }
                )
            except SparkApiError:
                raise
            except (
                TimeoutError,
                OSError,
                websockets.WebSocketException,
                json.JSONDecodeError,
            ) as error:
                last_error = error
                if attempt >= self._max_retries:
                    break
                await asyncio.sleep(0.4 * (2**attempt))
        raise SparkApiError("连接星火 WebSocket 失败或请求超时") from last_error


__all__ = [
    "SparkApiError",
    "SparkClient",
    "SparkConfigurationError",
    "SparkWebSocketClient",
]
