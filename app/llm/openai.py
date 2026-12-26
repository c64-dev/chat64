"""OpenAI-compatible chat provider using streaming REST."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx

from .base import ChatMessage, LLMProvider


class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self, api_key: str, model: str, system_prompt: str) -> None:
        self.model = model
        self.usage: dict[str, int] | None = None
        self._system_prompt = system_prompt
        self._client = httpx.AsyncClient(
            base_url="https://api.openai.com/v1",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=120,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def stream_reply(
        self, messages: list[ChatMessage], session_id: str | None = None
    ) -> AsyncIterator[str]:
        self.usage = None
        payload = {
            "model": self.model,
            "stream": True,
            "stream_options": {"include_usage": True},
            "messages": [
                {"role": "system", "content": self._system_prompt},
                *[{"role": m.role, "content": m.content} for m in messages],
            ],
        }
        async with self._client.stream("POST", "/chat/completions", json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                chunk = json.loads(data)
                usage = chunk.get("usage") or {}
                if usage:
                    prompt = usage.get("prompt_tokens", 0)
                    completion = usage.get("completion_tokens", 0)
                    self.usage = {
                        "prompt": prompt,
                        "completion": completion,
                        "total": usage.get("total_tokens", prompt + completion),
                    }
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                text = (choices[0].get("delta") or {}).get("content")
                if text:
                    yield text
