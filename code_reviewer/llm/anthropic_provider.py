"""Anthropic (Claude) LLM provider."""

from __future__ import annotations

import structlog

from code_reviewer.llm.base import LLMProvider, LLMResponse

logger = structlog.get_logger(__name__)


class AnthropicProvider(LLMProvider):
    """Claude models via the Anthropic SDK."""

    def __init__(self, *, api_key: str, model: str = "claude-sonnet-4-20250514", **kwargs) -> None:
        import anthropic

        self._client = anthropic.AsyncAnthropic(api_key=api_key)
        self._model = model

    @property
    def name(self) -> str:
        return "anthropic"

    @property
    def model(self) -> str:
        return self._model

    async def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
        temperature: float = 0.0,
    ) -> LLMResponse:
        message = await self._client.messages.create(
            model=self._model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )

        return LLMResponse(
            text=message.content[0].text,
            model=self._model,
            input_tokens=message.usage.input_tokens,
            output_tokens=message.usage.output_tokens,
        )

    async def healthcheck(self) -> bool:
        try:
            resp = await self._client.messages.create(
                model=self._model,
                max_tokens=10,
                messages=[{"role": "user", "content": "ping"}],
            )
            return bool(resp.content)
        except Exception:
            return False
