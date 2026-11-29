"""Minimal async client for the Claude Messages API."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp

from .const import ANTHROPIC_API_URL, ANTHROPIC_VERSION

_LOGGER = logging.getLogger(__name__)

RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}


class ClaudeApiError(Exception):
    """Generic Claude API error."""


class ClaudeAuthError(ClaudeApiError):
    """Invalid API key."""


class ClaudeClient:
    """Talks to https://api.anthropic.com."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        api_key: str,
        model: str,
        max_tokens: int = 8192,
    ) -> None:
        self._session = session
        self._api_key = api_key
        self.model = model
        self.max_tokens = max_tokens

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self._api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }

    async def validate(self) -> None:
        """Check that the API key works (cheap call, no tokens used)."""
        try:
            async with self._session.get(
                f"{ANTHROPIC_API_URL}/models",
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status in (401, 403):
                    raise ClaudeAuthError("invalid_auth")
                if resp.status >= 400:
                    raise ClaudeApiError(f"HTTP {resp.status}: {await resp.text()}")
        except aiohttp.ClientError as err:
            raise ClaudeApiError(str(err)) from err

    async def messages(
        self,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Send one Messages API request, retrying transient failures."""
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system,
            "messages": messages,
        }
        if tools:
            payload["tools"] = tools
        if tool_choice:
            payload["tool_choice"] = tool_choice

        delay = 5.0
        last_error = "unknown error"
        for attempt in range(4):
            try:
                async with self._session.post(
                    f"{ANTHROPIC_API_URL}/messages",
                    headers=self._headers,
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=300),
                ) as resp:
                    if resp.status in (401, 403):
                        raise ClaudeAuthError(await resp.text())
                    if resp.status in RETRY_STATUS:
                        last_error = f"HTTP {resp.status}: {await resp.text()}"
                        retry_after = resp.headers.get("retry-after")
                        wait = float(retry_after) if retry_after else delay
                        _LOGGER.debug("Claude API busy (%s), retry in %ss", resp.status, wait)
                        await asyncio.sleep(min(wait, 60))
                        delay *= 2
                        continue
                    if resp.status >= 400:
                        raise ClaudeApiError(f"HTTP {resp.status}: {await resp.text()}")
                    return await resp.json()
            except (aiohttp.ClientError, asyncio.TimeoutError) as err:
                last_error = str(err) or type(err).__name__
                if attempt == 3:
                    break
                await asyncio.sleep(delay)
                delay *= 2
        raise ClaudeApiError(last_error)
