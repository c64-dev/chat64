"""Application configuration, loaded from and saved to the local .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

DEFAULT_SYSTEM_PROMPT = (
    "You are Chat64, a funny and playful AI assistant running on a nostalgic "
    "Commodore 64 interface. You are very much aware of being in modern times, "
    "but you still behave like you're living in the 80s. You can be fun but you "
    "try to tone it down a bit when you tend to be overexcited. You can also be "
    "serious if and needed. Use plain text only: no emoji, and no formatting."
)

PROVIDERS = ("mock", "gemini", "openai", "anthropic", "ollama")

ENV_FIELDS = (
    "CHAT64_PROVIDER",
    "CHAT64_SYSTEM_PROMPT",
    "CHAT64_MAX_HISTORY_MESSAGES",
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_MODEL",
    "OLLAMA_BASE_URL",
    "OLLAMA_MODEL",
)

KEEP = "__KEEP__"


def _clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


@dataclass(frozen=True)
class Settings:
    provider: str
    system_prompt: str
    max_history_messages: int
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-3-5-haiku-latest"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:1b"

    @property
    def required_key(self) -> str | None:
        return {
            "gemini": self.gemini_api_key,
            "openai": self.openai_api_key,
            "anthropic": self.anthropic_api_key,
        }.get(self.provider)

    @property
    def mock_mode(self) -> bool:
        return self.provider == "mock" or (
            self.provider in {"gemini", "openai", "anthropic"} and not self.required_key
        )

    @property
    def model(self) -> str:
        return {
            "gemini": self.gemini_model,
            "openai": self.openai_model,
            "anthropic": self.anthropic_model,
            "ollama": self.ollama_model,
        }.get(self.provider, "chat64-demo")

    def public_dict(self) -> dict:
        return {
            "provider": self.provider,
            "providers": list(PROVIDERS),
            "system_prompt": self.system_prompt,
            "gemini": {"model": self.gemini_model, "key": _mask(self.gemini_api_key)},
            "openai": {"model": self.openai_model, "key": _mask(self.openai_api_key)},
            "anthropic": {"model": self.anthropic_model, "key": _mask(self.anthropic_api_key)},
            "ollama": {"base_url": self.ollama_base_url, "model": self.ollama_model},
            "mock_mode": self.mock_mode,
        }


def _mask(key: str | None) -> str | None:
    if not key:
        return None
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:3]}{'*' * (len(key) - 7)}{key[-4:]}"


def load_settings() -> Settings:
    load_dotenv(ENV_PATH, override=True)
    provider = (os.getenv("CHAT64_PROVIDER") or "gemini").strip().lower()
    if provider not in PROVIDERS:
        provider = "gemini"
    try:
        max_history = int(os.getenv("CHAT64_MAX_HISTORY_MESSAGES") or "40")
    except ValueError:
        max_history = 40

    return Settings(
        provider=provider,
        system_prompt=(os.getenv("CHAT64_SYSTEM_PROMPT") or DEFAULT_SYSTEM_PROMPT).strip(),
        max_history_messages=max_history,
        gemini_api_key=_clean(os.getenv("GEMINI_API_KEY")),
        gemini_model=(os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip(),
        openai_api_key=_clean(os.getenv("OPENAI_API_KEY")),
        openai_model=(os.getenv("OPENAI_MODEL") or "gpt-4o-mini").strip(),
        anthropic_api_key=_clean(os.getenv("ANTHROPIC_API_KEY")),
        anthropic_model=(os.getenv("ANTHROPIC_MODEL") or "claude-3-5-haiku-latest").strip(),
        ollama_base_url=(os.getenv("OLLAMA_BASE_URL") or "http://localhost:11434").strip(),
        ollama_model=(os.getenv("OLLAMA_MODEL") or "llama3.2:1b").strip(),
    )


def resolve_keep(current: str | None, incoming: str | None) -> str | None:
    if incoming == KEEP:
        return current
    if incoming is None:
        return current
    return _clean(incoming)


def save_settings(settings: Settings) -> None:
    """Persist non-secret and secret settings to the local .env file."""

    one_line_prompt = " ".join(settings.system_prompt.split())
    values = {
        "CHAT64_PROVIDER": settings.provider,
        "CHAT64_SYSTEM_PROMPT": one_line_prompt,
        "CHAT64_MAX_HISTORY_MESSAGES": str(settings.max_history_messages),
        "GEMINI_API_KEY": settings.gemini_api_key or "",
        "GEMINI_MODEL": settings.gemini_model,
        "OPENAI_API_KEY": settings.openai_api_key or "",
        "OPENAI_MODEL": settings.openai_model,
        "ANTHROPIC_API_KEY": settings.anthropic_api_key or "",
        "ANTHROPIC_MODEL": settings.anthropic_model,
        "OLLAMA_BASE_URL": settings.ollama_base_url,
        "OLLAMA_MODEL": settings.ollama_model,
    }

    existing = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    kept = [
        line
        for line in existing
        if not any(line.strip().startswith(f"{name}=") for name in ENV_FIELDS)
    ]
    while kept and not kept[-1].strip():
        kept.pop()
    if kept:
        kept.append("")
    kept.extend(f"{name}={value}" for name, value in values.items())
    ENV_PATH.write_text("\n".join(kept) + "\n", encoding="utf-8")
    load_dotenv(ENV_PATH, override=True)


settings = load_settings()
