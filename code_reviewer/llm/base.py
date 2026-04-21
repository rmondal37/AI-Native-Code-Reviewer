"""Abstract base class for LLM providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class LLMResponse:
    """Standardised response from any LLM provider."""

    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    metadata: dict = field(default_factory=dict)


class LLMProvider(ABC):
    """Interface that every LLM backend must implement."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable provider name (e.g. 'anthropic', 'ollama')."""

    @property
    @abstractmethod
    def model(self) -> str:
        """Model identifier currently configured."""

    @abstractmethod
    async def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
        temperature: float = 0.0,
    ) -> LLMResponse:
        """Send a prompt and return the model's response.

        Args:
            system_prompt: System-level instruction.
            user_prompt: The user message containing the review request.
            max_tokens: Maximum tokens in the response.
            temperature: Sampling temperature (0.0 = deterministic).

        Returns:
            LLMResponse with the generated text and usage metadata.
        """

    async def healthcheck(self) -> bool:
        """Return True if the provider is reachable. Override for custom logic."""
        return True
