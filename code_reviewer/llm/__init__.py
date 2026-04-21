"""LLM provider abstraction — pluggable backends for code review analysis."""

from code_reviewer.llm.base import LLMProvider, LLMResponse
from code_reviewer.llm.factory import get_llm_provider

__all__ = ["LLMProvider", "LLMResponse", "get_llm_provider"]
