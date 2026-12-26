"""Local Ollama provider using streaming REST."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx

from .base import ChatMessage, LLMProvider


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, base_url: str, model: str, system_prompt: str) -> None:
        self.model = model
        self.usage: dict[str, int] | None = None
        self._system_prompt = system_prompt
        self._client = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=120)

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
            "stream": True,
            "messages": [
                {"role": "system", "content": self._system_prompt},
                *[{"role": m.role, "content": m.content} for m in messages],
            ],
        }
        async with self._client.stream("POST", "/api/chat", json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                chunk = json.loads(line)
                prompt_tokens = chunk.get("prompt_eval_count", prompt_tokens)
                completion_tokens = chunk.get("eval_count", completion_tokens)
                text = (chunk.get("message") or {}).get("content")
                if text:
                    yield text

        if prompt_tokens or completion_tokens:
            self.usage = {
                "prompt": prompt_tokens,
                "completion": completion_tokens,
                "total": prompt_tokens + completion_tokens,
            }
