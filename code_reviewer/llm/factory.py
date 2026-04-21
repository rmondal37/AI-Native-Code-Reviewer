"""Factory function to instantiate the configured LLM provider."""

from __future__ import annotations

import structlog

from code_reviewer.config import settings
from code_reviewer.llm.base import LLMProvider

logger = structlog.get_logger(__name__)

# Supported provider identifiers
PROVIDERS = ("anthropic", "ollama", "openai_compatible")


def get_llm_provider(provider_override: str | None = None) -> LLMProvider:
    """Return an LLMProvider instance based on settings (or an explicit override).

    Args:
        provider_override: If set, use this provider name instead of the config value.

    Returns:
        Configured LLMProvider ready to call ``generate()``.

    Raises:
        ValueError: If the provider name is not recognised.
    """
    provider = provider_override or settings.llm_provider

    if provider == "anthropic":
        from code_reviewer.llm.anthropic_provider import AnthropicProvider

        return AnthropicProvider(
            api_key=settings.anthropic_api_key,
            model=settings.llm_model,
        )

    if provider == "ollama":
        from code_reviewer.llm.ollama_provider import OllamaProvider

        return OllamaProvider(
            model=settings.llm_model,
            base_url=settings.ollama_base_url,
        )

    if provider == "openai_compatible":
        from code_reviewer.llm.openai_compat_provider import OpenAICompatProvider

        # OpenRouter recommends these headers for tracking/ranking
        extra_headers: dict[str, str] = {}
        if "openrouter.ai" in settings.openai_compat_base_url:
            extra_headers["HTTP-Referer"] = "https://github.com/ai-native-code-reviewer"
            extra_headers["X-Title"] = "AI Code Reviewer"

        return OpenAICompatProvider(
            model=settings.llm_model,
            base_url=settings.openai_compat_base_url,
            api_key=settings.openai_compat_api_key,
            extra_headers=extra_headers,
        )

    raise ValueError(
        f"Unknown LLM provider '{provider}'. Supported: {', '.join(PROVIDERS)}"
    )
