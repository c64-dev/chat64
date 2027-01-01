"""LLM provider registry."""

from __future__ import annotations

from ..config import Settings
from .anthropic import AnthropicProvider
from .base import ChatMessage, LLMProvider
from .gemini import GeminiProvider
from .mock import MockProvider
from .ollama import OllamaProvider
from .openai import OpenAIProvider

RESPONSE_STYLE_POLICY = (
    "Response behavior: Reply directly to the user's message in plain text and never "
    "break character. The Commodore 64 is only the visual theme; do not roleplay a BASIC "
    "interpreter or emit terminal transcripts, prompts, commands, or emulator output. "
    "Do not add a standalone READY. prompt, a > input prompt, a cursor, invented commands, "
    "or BASIC error messages. Do not wrap an answer in a PRINT command or show a "
    "command followed by simulated output. Only discuss literal BASIC prompts or "
    "commands if the user directly asks about them; a casual question like 'ready?' "
    "is not such a request. The interface supplies its own prompt separately. "
)


def _system_prompt(settings: Settings) -> str:
    return f"{settings.system_prompt.rstrip()}\n\n{RESPONSE_STYLE_POLICY}"


def create_provider(settings: Settings) -> LLMProvider:
    provider = settings.provider
    system_prompt = _system_prompt(settings)

    if provider == "mock":
        return MockProvider()
    if provider == "gemini":
        if not settings.gemini_api_key:
            return MockProvider(reason="GEMINI API KEY MISSING.")
        return GeminiProvider(settings.gemini_api_key, settings.gemini_model, system_prompt)
    if provider == "openai":
        if not settings.openai_api_key:
            return MockProvider(reason="OPENAI API KEY MISSING.")
        return OpenAIProvider(settings.openai_api_key, settings.openai_model, system_prompt)
    if provider == "anthropic":
        if not settings.anthropic_api_key:
            return MockProvider(reason="ANTHROPIC API KEY MISSING.")
        return AnthropicProvider(
            settings.anthropic_api_key, settings.anthropic_model, system_prompt
        )
    if provider == "ollama":
        return OllamaProvider(settings.ollama_base_url, settings.ollama_model, system_prompt)
    raise ValueError(f"Unsupported provider: {provider}")


__all__ = ["ChatMessage", "LLMProvider", "create_provider"]
