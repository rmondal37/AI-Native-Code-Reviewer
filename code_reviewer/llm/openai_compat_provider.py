"""OpenAI-compatible API provider — works with vLLM, LM Studio, text-generation-inference, etc."""

from __future__ import annotations

import httpx
import structlog

from code_reviewer.llm.base import LLMProvider, LLMResponse

logger = structlog.get_logger(__name__)


class OpenAICompatProvider(LLMProvider):
    """Any server that exposes the OpenAI /v1/chat/completions endpoint.

    Covers: vLLM, LM Studio, LocalAI, text-generation-inference, llama.cpp server, etc.
    """

    def __init__(
        self,
        *,
        model: str = "local-model",
        base_url: str = "http://localhost:8080/v1",
        api_key: str = "not-needed",
        timeout: float = 300.0,
        extra_headers: dict[str, str] | None = None,
        **kwargs,
    ) -> None:
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout
        self._extra_headers = extra_headers or {}

    @property
    def name(self) -> str:
        return "openai_compatible"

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
            "max_tokens": max_tokens,
            "temperature": temperature,
        }

        headers = {"Authorization": f"Bearer {self._api_key}", **self._extra_headers}

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{self._base_url}/chat/completions",
                json=payload,
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()

        choice = data["choices"][0]
        usage = data.get("usage", {})

        return LLMResponse(
            text=choice["message"]["content"],
            model=data.get("model", self._model),
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
        )

    async def healthcheck(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{self._base_url}/models")
                return resp.status_code == 200
        except Exception:
            return False
