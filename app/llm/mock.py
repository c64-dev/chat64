"""Mock provider used before an API key is configured."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from .base import ChatMessage, LLMProvider


class MockProvider(LLMProvider):
    name = "mock"
    model = "chat64-demo"

    def __init__(self, delay: float = 0.018, reason: str | None = None) -> None:
        self.delay = delay
        self.reason = reason
        self.usage: dict[str, int] | None = None

    async def stream_reply(
        self, messages: list[ChatMessage], session_id: str | None = None
    ) -> AsyncIterator[str]:
        await asyncio.sleep(0.3)
        prefix = f"{self.reason} " if self.reason else ""
        reply = (
            f"{prefix}MOCK MODE. OPEN SETTINGS WITH F2 TO CHOOSE A MODEL AND ADD ITS API KEY. "
            "THIS IS WHERE THE REAL REPLY WILL STREAM INTO THE SCREEN."
        )
        prompt = messages[-1].content if messages else ""
        self.usage = {
            "prompt": self.estimate_tokens(prompt),
            "completion": self.estimate_tokens(reply),
            "total": self.estimate_tokens(prompt) + self.estimate_tokens(reply),
            "estimated": True,
        }
        for char in reply:
            yield char
            await asyncio.sleep(self.delay)
