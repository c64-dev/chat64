"""LLM provider registry."""

from __future__ import annotations

from ..config import Settings
from .anthropic import AnthropicProvider
from .base import ChatMessage, LLMProvider
from .gemini import GeminiProvider
from .mock import MockProvider
from .ollama import OllamaProvider
from .openai import OpenAIProvider


def create_provider(settings: Settings) -> LLMProvider:
    provider = settings.provider

    if provider == "mock":
        return MockProvider()
    if provider == "gemini":
        if not settings.gemini_api_key:
            return MockProvider(reason="GEMINI API KEY MISSING.")
        return GeminiProvider(settings.gemini_api_key, settings.gemini_model, settings.system_prompt)
    if provider == "openai":
        if not settings.openai_api_key:
            return MockProvider(reason="OPENAI API KEY MISSING.")
        return OpenAIProvider(settings.openai_api_key, settings.openai_model, settings.system_prompt)
    if provider == "anthropic":
        if not settings.anthropic_api_key:
            return MockProvider(reason="ANTHROPIC API KEY MISSING.")
        return AnthropicProvider(
            settings.anthropic_api_key, settings.anthropic_model, settings.system_prompt
        )
    if provider == "ollama":
        return OllamaProvider(settings.ollama_base_url, settings.ollama_model, settings.system_prompt)
    raise ValueError(f"Unsupported provider: {provider}")


__all__ = ["ChatMessage", "LLMProvider", "create_provider"]
