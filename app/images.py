"""Free, keyless image generation through Pollinations."""

import asyncio
import os
import urllib.parse

import httpx

from .providers import ProviderError, _client, _connection_error

TIMEOUT = httpx.Timeout(180.0, connect=15.0)
DEFAULT_MODEL = "flux"
ATTEMPTS = 3
RETRYABLE = {500, 502, 503, 504}


async def generate_image(prompt: str, *, width: int = 1024, height: int = 1024) -> tuple[bytes, str]:
    url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt, safe='')}"
    params = {"width": width, "height": height, "nologo": "true", "model": DEFAULT_MODEL}
    token = os.environ.get("POLLINATIONS_API_KEY", "").strip()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with _client(TIMEOUT) as client:
        for attempt in range(ATTEMPTS):
            try:
                response = await client.get(url, params=params, headers=headers)
            except httpx.TransportError as exc:
                raise _connection_error("the image service", exc) from exc
            if response.status_code not in RETRYABLE or attempt == ATTEMPTS - 1:
                break
            await asyncio.sleep(2.0 * (attempt + 1))
    if response.status_code in (402, 429):
        retry_after = response.headers.get("retry-after", "").strip()
        wait = f" Try again in about {retry_after} seconds." if retry_after.isdigit() else " Try again in a moment."
        raise ProviderError(
            "The free image service allows one image every 45 seconds per network."
            + wait
            + " (Set POLLINATIONS_API_KEY to lift the limit.)",
            response.status_code,
        )
    if response.status_code >= 400:
        raise ProviderError(
            f"The image service is busy (HTTP {response.status_code}). Try again in a moment.",
            response.status_code,
        )
    media_type = response.headers.get("content-type", "").split(";")[0].strip()
    if not media_type.startswith("image/") or not response.content:
        raise ProviderError("The image service did not return an image. Try again in a moment.")
    return response.content, media_type
