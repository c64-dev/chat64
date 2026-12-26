"""Google Gemini provider using the stateful Interactions API."""

from __future__ import annotations

from collections.abc import AsyncIterator

from google import genai

from .base import ChatMessage, LLMProvider


def _value(obj, name: str, default=0):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default) or default
    return getattr(obj, name, default) or default


def _first(obj, *names: str, default=0):
    for name in names:
        value = _value(obj, name, None)
        if value:
            return value
    return default


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str, system_prompt: str) -> None:
        self.api_key = api_key
        self.model = model
        self.system_prompt = system_prompt
        self.usage: dict[str, int] | None = None
        self._client = genai.Client(api_key=api_key)
        # Session IDs come from the browser; the API stores conversation state,
        # including thought signatures, under the previous interaction ID.
        self._interactions: dict[str, str] = {}

    async def stream_reply(
        self, messages: list[ChatMessage], session_id: str | None = None
    ) -> AsyncIterator[str]:
        if not messages or messages[-1].role != "user":
            raise ValueError("Conversation must end with a user message")

        self.usage = None
        key = session_id or "default"
        previous_id = self._interactions.get(key)
        kwargs: dict = {
            "model": self.model,
            "input": messages[-1].content,
            "stream": True,
        }
        if previous_id:
            kwargs["previous_interaction_id"] = previous_id
        else:
            kwargs["system_instruction"] = self.system_prompt

        try:
            stream = await self._client.aio.interactions.create(**kwargs)
        except Exception:
            # A stale interaction ID (e.g. after a server restart) starts fresh.
            if not previous_id:
                raise
            kwargs.pop("previous_interaction_id", None)
            kwargs["system_instruction"] = self.system_prompt
            stream = await self._client.aio.interactions.create(**kwargs)
            self._interactions.pop(key, None)

        async for event in stream:
            event_type = getattr(event, "event_type", None)

            if event_type in {"interaction.created", "interaction.completed"}:
                interaction = getattr(event, "interaction", None)
                created_id = _value(interaction, "id", None)
                if created_id:
                    self._interactions[key] = created_id
                usage = _value(interaction, "usage", None)
                if usage is not None:
                    prompt = _first(
                        usage, "total_input_tokens", "prompt_token_count"
                    )
                    completion = _first(
                        usage, "total_output_tokens", "response_token_count"
                    )
                    total = _first(
                        usage,
                        "total_tokens",
                        "total_token_count",
                        default=prompt + completion,
                    )
                    self.usage = {
                        "prompt": prompt,
                        "completion": completion,
                        "total": total,
                    }

            delta = getattr(event, "delta", None)
            if event_type == "step.delta" and delta is not None:
                if getattr(delta, "type", None) == "text":
                    text = getattr(delta, "text", None)
                    if text:
                        yield text
