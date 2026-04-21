"""Ollama LLM provider — run local models like Llama 3.2, Mistral, CodeLlama, etc."""

from __future__ import annotations

import httpx
import structlog

from code_reviewer.llm.base import LLMProvider, LLMResponse

logger = structlog.get_logger(__name__)

DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"


class OllamaProvider(LLMProvider):
    """Local models served by Ollama (https://ollama.com).

    Ollama exposes an OpenAI-compatible chat API at /api/chat.
    Supports any model pulled locally: llama3.2, codellama, mistral, deepseek-coder, etc.
    """

    def __init__(
        self,
        *,
        model: str = "llama3.2",
        base_url: str = DEFAULT_OLLAMA_BASE_URL,
        timeout: float = 300.0,
        **kwargs,
    ) -> None:
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    @property
    def name(self) -> str:
        return "ollama"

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
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(f"{self._base_url}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()

        message = data.get("message", {})
        text = message.get("content", "")

        # Ollama returns token counts in the response metadata
        eval_count = data.get("eval_count", 0)
        prompt_eval_count = data.get("prompt_eval_count", 0)

        return LLMResponse(
            text=text,
            model=self._model,
            input_tokens=prompt_eval_count,
            output_tokens=eval_count,
            metadata={
                "total_duration_ns": data.get("total_duration", 0),
                "load_duration_ns": data.get("load_duration", 0),
            },
        )

    async def healthcheck(self) -> bool:
        """Check if Ollama is running and the model is available."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{self._base_url}/api/tags")
                resp.raise_for_status()
                tags = resp.json()
                available = [m["name"] for m in tags.get("models", [])]
                # Match with or without :latest tag
                model_base = self._model.split(":")[0]
                return any(model_base in m for m in available)
        except Exception:
            return False
