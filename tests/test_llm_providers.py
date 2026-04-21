"""Tests for the LLM provider abstraction layer."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from code_reviewer.llm.base import LLMProvider, LLMResponse
from code_reviewer.llm.factory import get_llm_provider


class TestLLMResponse:
    def test_defaults(self):
        r = LLMResponse(text="hello", model="test")
        assert r.input_tokens == 0
        assert r.output_tokens == 0
        assert r.metadata == {}

    def test_with_tokens(self):
        r = LLMResponse(text="hi", model="m", input_tokens=10, output_tokens=5)
        assert r.input_tokens == 10
        assert r.output_tokens == 5


class TestFactory:
    @patch("code_reviewer.llm.factory.settings")
    def test_creates_anthropic_provider(self, mock_settings: MagicMock):
        mock_settings.llm_provider = "anthropic"
        mock_settings.llm_model = "claude-sonnet-4-20250514"
        mock_settings.anthropic_api_key = "test-key"

        provider = get_llm_provider()
        assert provider.name == "anthropic"
        assert provider.model == "claude-sonnet-4-20250514"

    @patch("code_reviewer.llm.factory.settings")
    def test_creates_ollama_provider(self, mock_settings: MagicMock):
        mock_settings.llm_provider = "ollama"
        mock_settings.llm_model = "llama3.2"
        mock_settings.ollama_base_url = "http://localhost:11434"

        provider = get_llm_provider()
        assert provider.name == "ollama"
        assert provider.model == "llama3.2"

    @patch("code_reviewer.llm.factory.settings")
    def test_creates_openai_compat_provider(self, mock_settings: MagicMock):
        mock_settings.llm_provider = "openai_compatible"
        mock_settings.llm_model = "deepseek-coder"
        mock_settings.openai_compat_base_url = "http://localhost:8080/v1"
        mock_settings.openai_compat_api_key = "sk-test"

        provider = get_llm_provider()
        assert provider.name == "openai_compatible"
        assert provider.model == "deepseek-coder"

    @patch("code_reviewer.llm.factory.settings")
    def test_override_ignores_config(self, mock_settings: MagicMock):
        mock_settings.llm_provider = "anthropic"
        mock_settings.llm_model = "llama3.2"
        mock_settings.ollama_base_url = "http://localhost:11434"

        provider = get_llm_provider(provider_override="ollama")
        assert provider.name == "ollama"

    @patch("code_reviewer.llm.factory.settings")
    def test_unknown_provider_raises(self, mock_settings: MagicMock):
        mock_settings.llm_provider = "not_a_real_provider"

        with pytest.raises(ValueError, match="Unknown LLM provider"):
            get_llm_provider()


class TestAnthropicProvider:
    @pytest.mark.asyncio
    async def test_generate_calls_api(self):
        from code_reviewer.llm.anthropic_provider import AnthropicProvider

        provider = AnthropicProvider(api_key="test", model="claude-sonnet-4-20250514")

        mock_message = MagicMock()
        mock_message.content = [MagicMock(text='{"summary":"ok","verdict":"approve","comments":[]}')]
        mock_message.usage.input_tokens = 100
        mock_message.usage.output_tokens = 50

        provider._client = AsyncMock()
        provider._client.messages.create = AsyncMock(return_value=mock_message)

        resp = await provider.generate(
            system_prompt="You are a reviewer.",
            user_prompt="Review this code.",
        )

        assert resp.model == "claude-sonnet-4-20250514"
        assert resp.input_tokens == 100
        assert resp.output_tokens == 50
        assert "approve" in resp.text
        provider._client.messages.create.assert_called_once()


class TestOllamaProvider:
    @pytest.mark.asyncio
    async def test_generate_calls_ollama_api(self):
        from code_reviewer.llm.ollama_provider import OllamaProvider

        provider = OllamaProvider(model="llama3.2", base_url="http://localhost:11434")

        mock_response = {
            "message": {"content": '{"summary":"clean","verdict":"approve","comments":[]}'},
            "eval_count": 200,
            "prompt_eval_count": 150,
            "total_duration": 5000000000,
            "load_duration": 100000000,
        }

        with patch("httpx.AsyncClient") as MockClient:
            mock_client = AsyncMock()
            mock_resp = MagicMock()
            mock_resp.json.return_value = mock_response
            mock_resp.raise_for_status = MagicMock()
            mock_client.post = AsyncMock(return_value=mock_resp)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = mock_client

            resp = await provider.generate(
                system_prompt="You are a reviewer.",
                user_prompt="Review this code.",
            )

        assert resp.model == "llama3.2"
        assert resp.output_tokens == 200
        assert resp.input_tokens == 150
        assert "approve" in resp.text

    @pytest.mark.asyncio
    async def test_healthcheck_model_available(self):
        from code_reviewer.llm.ollama_provider import OllamaProvider

        provider = OllamaProvider(model="llama3.2")

        with patch("httpx.AsyncClient") as MockClient:
            mock_client = AsyncMock()
            mock_resp = MagicMock()
            mock_resp.json.return_value = {
                "models": [{"name": "llama3.2:latest"}, {"name": "codellama:7b"}]
            }
            mock_resp.raise_for_status = MagicMock()
            mock_client.get = AsyncMock(return_value=mock_resp)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = mock_client

            assert await provider.healthcheck() is True

    @pytest.mark.asyncio
    async def test_healthcheck_model_missing(self):
        from code_reviewer.llm.ollama_provider import OllamaProvider

        provider = OllamaProvider(model="llama3.2")

        with patch("httpx.AsyncClient") as MockClient:
            mock_client = AsyncMock()
            mock_resp = MagicMock()
            mock_resp.json.return_value = {"models": [{"name": "mistral:latest"}]}
            mock_resp.raise_for_status = MagicMock()
            mock_client.get = AsyncMock(return_value=mock_resp)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = mock_client

            assert await provider.healthcheck() is False


class TestOpenAICompatProvider:
    @pytest.mark.asyncio
    async def test_generate_calls_openai_api(self):
        from code_reviewer.llm.openai_compat_provider import OpenAICompatProvider

        provider = OpenAICompatProvider(
            model="deepseek-coder",
            base_url="http://localhost:8080/v1",
        )

        mock_response = {
            "choices": [{"message": {"content": '{"summary":"ok","verdict":"comment","comments":[]}'}}],
            "model": "deepseek-coder",
            "usage": {"prompt_tokens": 80, "completion_tokens": 40},
        }

        with patch("httpx.AsyncClient") as MockClient:
            mock_client = AsyncMock()
            mock_resp = MagicMock()
            mock_resp.json.return_value = mock_response
            mock_resp.raise_for_status = MagicMock()
            mock_client.post = AsyncMock(return_value=mock_resp)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = mock_client

            resp = await provider.generate(
                system_prompt="You are a reviewer.",
                user_prompt="Review this.",
            )

        assert resp.model == "deepseek-coder"
        assert resp.input_tokens == 80
        assert resp.output_tokens == 40
