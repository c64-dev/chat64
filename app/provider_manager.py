"""Runtime holder for the active provider and its settings."""

from __future__ import annotations

import asyncio
import json

from .config import Settings, load_settings, save_settings
from .llm import create_provider
from .llm.base import LLMProvider


class ProviderManager:
    def __init__(self) -> None:
        self.settings: Settings = load_settings()
        self.provider: LLMProvider | None = None
        self.error: str | None = None
        self._rebuild()

    def _rebuild(self) -> None:
        old = self.provider
        self.provider = None
        self.error = None
        if old is not None and hasattr(old, "aclose"):
            try:
                asyncio.get_running_loop().create_task(old.aclose())
            except RuntimeError:
                asyncio.run(old.aclose())
        try:
            self.provider = create_provider(self.settings)
        except Exception as exc:
            self.error = str(exc)

    def apply(self, settings: Settings) -> None:
        save_settings(settings)
        self.settings = settings
        self._rebuild()

    def status(self) -> dict:
        if self.error:
            return {
                "provider": self.settings.provider,
                "model": self.settings.model,
                "mock_mode": True,
                "available": False,
                "error": self.error,
            }
        assert self.provider is not None
        return {
            **self.provider.describe(),
            "mock_mode": self.settings.mock_mode,
            "available": True,
        }

    async def stream(self, messages, session_id):
        if self.provider is None:
            message = self.error or "Provider unavailable"
            yield f"EVENT ERROR {json.dumps({'message': message}, ensure_ascii=False)}\n\n"
            return
        provider = self.provider
        provider.usage = None
        chunks: list[str] = []
        async for text in provider.stream_reply(messages, session_id=session_id):
            if text:
                chunks.append(text)
                yield f"EVENT DELTA {json.dumps({'text': text}, ensure_ascii=False)}\n\n"

        usage = getattr(provider, "usage", None)
        if not usage or not usage.get("total"):
            # Some backends omit usage in streaming mode. Fall back to a rough
            # estimate so the counter never silently stays at zero.
            prompt = provider.estimate_tokens(" ".join(m.content for m in messages))
            completion = provider.estimate_tokens("".join(chunks))
            usage = {
                "prompt": prompt,
                "completion": completion,
                "total": prompt + completion,
                "estimated": True,
            }
        yield f"EVENT USAGE {json.dumps(usage, ensure_ascii=False)}\n\n"
