"""Streaming adapters for LLM providers.

Two wire protocols are supported:
  * anthropic  -> POST {base}/v1/messages (SSE)
  * openai     -> POST {base}/v1/chat/completions (SSE); also covers Ollama,
                  vLLM, LM Studio, OpenRouter and other compatible servers.
"""

import json
from typing import AsyncIterator

import httpx

ANTHROPIC_VERSION = "2023-06-01"
TIMEOUT = httpx.Timeout(300.0, connect=15.0)


class ProviderError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def _join(base_url: str, path: str) -> str:
    return f"{(base_url or '').rstrip('/')}{path}"


def _anthropic_messages_url(base_url: str) -> str:
    return _join(base_url, "/messages") if base_url.rstrip("/").endswith("/v1") else _join(base_url, "/v1/messages")


def _openai_chat_url(base_url: str) -> str:
    base = (base_url or "").rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


def _openai_models_url(base_url: str) -> str:
    base = (base_url or "").rstrip("/")
    if base.endswith("/chat/completions"):
        return base[: -len("/chat/completions")] + "/models"
    if base.endswith("/v1"):
        return base + "/models"
    return base + "/v1/models"


def _anthropic_headers(api_key: str) -> dict:
    headers = {"anthropic-version": ANTHROPIC_VERSION, "content-type": "application/json"}
    if api_key:
        headers["x-api-key"] = api_key
    return headers


def _openai_headers(api_key: str) -> dict:
    headers = {"content-type": "application/json"}
    if api_key:
        headers["authorization"] = f"Bearer {api_key}"
    return headers


def _client(timeout: httpx.Timeout) -> httpx.AsyncClient:
    try:
        return httpx.AsyncClient(timeout=timeout)
    except (httpx.InvalidURL, ValueError):
        # Some environments set bracketed IPv6 entries in NO_PROXY (e.g. "[::1]")
        # that httpx fails to parse; fall back to ignoring proxy env vars.
        return httpx.AsyncClient(timeout=timeout, trust_env=False)


def _connection_error(base_url: str, exc: Exception) -> ProviderError:
    if isinstance(exc, httpx.TimeoutException):
        return ProviderError(f"The provider at {base_url} timed out before responding.")
    return ProviderError(f"Could not connect to {base_url} — check the base URL and that the server is running.")


_STATUS_HINTS = {
    400: "The provider rejected the request",
    401: "Authentication failed — check the API key",
    403: "Access denied by the provider",
    404: "The provider endpoint or model was not found — check the base URL and model name",
    429: "Rate limited by the provider — wait a moment and try again",
}


def _error_detail(text: str) -> str:
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return ""
    if not isinstance(data, dict):
        return ""
    error = data.get("error")
    if isinstance(error, dict):
        return str(error.get("message") or "").strip()
    if isinstance(error, str):
        return error.strip()
    detail = data.get("detail") or data.get("message")
    return detail.strip() if isinstance(detail, str) else ""


def _http_error(status: int, text: str) -> ProviderError:
    detail = _error_detail(text)
    if status in _STATUS_HINTS:
        message = _STATUS_HINTS[status] + (f": {detail}" if detail else "")
    elif status >= 500:
        message = f"Provider server error (HTTP {status})" + (f": {detail}" if detail else "")
    elif detail:
        message = detail
    else:
        message = f"Provider returned HTTP {status}: {text[:300]}"
    return ProviderError(message, status)


async def _raise_for_status(response: httpx.Response) -> None:
    if response.status_code >= 400:
        body = (await response.aread()).decode("utf-8", "replace")
        raise _http_error(response.status_code, body)


async def stream_anthropic(
    *, base_url: str, api_key: str, model: str, system: str, messages: list[dict], max_tokens: int = 4096
) -> AsyncIterator[dict]:
    body = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": messages,
        "stream": True,
    }
    if system:
        body["system"] = system

    usage: dict = {}
    async with _client(TIMEOUT) as client:
        try:
            async with client.stream(
                "POST", _anthropic_messages_url(base_url), json=body, headers=_anthropic_headers(api_key)
            ) as response:
                await _raise_for_status(response)
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line[len("data:"):].strip()
                    if not payload:
                        continue
                    try:
                        event = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    event_type = event.get("type")
                    if event_type == "message_start":
                        message_usage = (event.get("message") or {}).get("usage") or {}
                        if message_usage.get("input_tokens") is not None:
                            usage["prompt_tokens"] = message_usage["input_tokens"]
                    elif event_type == "content_block_delta":
                        delta = event.get("delta") or {}
                        if delta.get("type") == "text_delta" and delta.get("text"):
                            yield {"type": "text", "text": delta["text"]}
                    elif event_type == "message_delta":
                        delta_usage = event.get("usage") or {}
                        if delta_usage.get("output_tokens") is not None:
                            usage["completion_tokens"] = delta_usage["output_tokens"]
                    elif event_type == "error":
                        error = event.get("error") or {}
                        raise ProviderError(error.get("message") or "Anthropic stream error")
        except httpx.TransportError as exc:
            raise _connection_error(base_url, exc) from exc

    if usage:
        yield {"type": "usage", "usage": usage}


async def _openai_stream_once(
    client: httpx.AsyncClient, url: str, body: dict, headers: dict
) -> AsyncIterator[dict]:
    usage: dict | None = None
    async with client.stream("POST", url, json=body, headers=headers) as response:
        await _raise_for_status(response)
        async for line in response.aiter_lines():
            if not line.startswith("data:"):
                continue
            payload = line[len("data:"):].strip()
            if not payload:
                continue
            if payload == "[DONE]":
                break
            try:
                event = json.loads(payload)
            except json.JSONDecodeError:
                continue
            if event.get("error"):
                error = event["error"]
                message = error.get("message") if isinstance(error, dict) else str(error)
                raise ProviderError(message or "Provider stream error")
            chunk_usage = event.get("usage")
            if chunk_usage:
                usage = {
                    "prompt_tokens": chunk_usage.get("prompt_tokens"),
                    "completion_tokens": chunk_usage.get("completion_tokens"),
                }
            choices = event.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            text = delta.get("content")
            if text:
                yield {"type": "text", "text": text}

    if usage:
        yield {"type": "usage", "usage": usage}


async def stream_openai(
    *, base_url: str, api_key: str, model: str, system: str, messages: list[dict], max_tokens: int = 4096
) -> AsyncIterator[dict]:
    payload_messages = ([{"role": "system", "content": system}] if system else []) + messages
    body = {
        "model": model,
        "messages": payload_messages,
        "stream": True,
        "max_tokens": max_tokens,
    }
    url = _openai_chat_url(base_url)
    headers = _openai_headers(api_key)

    async with _client(TIMEOUT) as client:
        try:
            try:
                async for event in _openai_stream_once(
                    client, url, {**body, "stream_options": {"include_usage": True}}, headers
                ):
                    yield event
            except ProviderError as exc:
                # Older OpenAI-compatible servers reject stream_options; retry without it.
                if exc.status != 400:
                    raise
                async for event in _openai_stream_once(client, url, body, headers):
                    yield event
        except httpx.TransportError as exc:
            raise _connection_error(base_url, exc) from exc


async def list_models(*, base_url: str, api_key: str, kind: str) -> list[dict]:
    async with _client(httpx.Timeout(30.0, connect=10.0)) as client:
        try:
            if kind == "anthropic":
                url = _join(base_url, "/models") if base_url.rstrip("/").endswith("/v1") else _join(base_url, "/v1/models")
                response = await client.get(url, headers=_anthropic_headers(api_key))
                if response.status_code >= 400:
                    raise _http_error(response.status_code, response.text)
                data = response.json().get("data", [])
                models = [
                    {"id": m.get("id"), "name": m.get("display_name") or m.get("id")}
                    for m in data
                    if m.get("id")
                ]
                return sorted(models, key=lambda m: m["name"] or "", reverse=True)

            response = await client.get(_openai_models_url(base_url), headers=_openai_headers(api_key))
            if response.status_code >= 400:
                raise _http_error(response.status_code, response.text)
            data = response.json().get("data", [])
            models = [{"id": m["id"], "name": m["id"]} for m in data if isinstance(m, dict) and m.get("id")]
            return sorted(models, key=lambda m: m["id"])
        except httpx.TransportError as exc:
            raise _connection_error(base_url, exc) from exc
