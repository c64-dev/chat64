"""Anthropic Claude provider using streaming REST."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx

from .base import ChatMessage, LLMProvider


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, api_key: str, model: str, system_prompt: str) -> None:
        self.model = model
        self.usage: dict[str, int] | None = None
        self._system_prompt = system_prompt
        self._client = httpx.AsyncClient(
            base_url="https://api.anthropic.com/v1",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            },
            timeout=120,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def stream_reply(
        self, messages: list[ChatMessage], session_id: str | None = None
    ) -> AsyncIterator[str]:
        self.usage = None
        prompt_tokens = 0
        completion_tokens = 0
        payload = {
            "model": self.model,
            "max_tokens": 2048,
            "stream": True,
            "system": self._system_prompt,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        async with self._client.stream("POST", "/messages", json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if not data:
                    continue
                event = json.loads(data)
                event_type = event.get("type")

                if event_type == "message_start":
                    usage = (event.get("message") or {}).get("usage") or {}
                    prompt_tokens = usage.get("input_tokens", 0)
                elif event_type == "message_delta":
                    usage = event.get("usage") or {}
                    completion_tokens = usage.get("output_tokens", completion_tokens)

                if event_type != "content_block_delta":
                    continue
                delta = event.get("delta") or {}
                if delta.get("type") == "text" and delta.get("text"):
                    yield delta["text"]

        if prompt_tokens or completion_tokens:
            self.usage = {
                "prompt": prompt_tokens,
                "completion": completion_tokens,
                "total": prompt_tokens + completion_tokens,
            }
