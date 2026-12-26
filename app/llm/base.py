"""Provider-neutral chat types and interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass


@dataclass(frozen=True)
class ChatMessage:
    role: str  # "user" or "assistant"
    content: str


class LLMProvider(ABC):
    """Minimal interface every model backend implements."""

    name: str
    model: str
    # Populated after a stream completes when the backend reports token usage.
    usage: dict[str, int] | None = None

    @abstractmethod
    async def stream_reply(
        self, messages: list[ChatMessage], session_id: str | None = None
    ) -> AsyncIterator[str]:
        """Yield incremental text for a reply to the provided conversation."""

    def describe(self) -> dict[str, str]:
        return {"provider": self.name, "model": self.model}

    @staticmethod
    def estimate_tokens(text: str) -> int:
        """Rough fallback for providers that do not report usage."""
        return max(1, (len(text) + 3) // 4)
