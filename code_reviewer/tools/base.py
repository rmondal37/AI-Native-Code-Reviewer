"""Base class for all analysis tools."""

from __future__ import annotations

import abc
import time

from code_reviewer.schemas import Language, ToolResult


class BaseTool(abc.ABC):
    """Every analysis tool inherits from this and implements ``run``."""

    name: str = "base"
    supported_languages: set[Language] = set()

    @abc.abstractmethod
    async def run(self, repo_dir: str, changed_files: list[str]) -> ToolResult:
        """Execute the tool and return normalised results."""

    def supports(self, language: Language) -> bool:
        """Check whether this tool handles the given language."""
        return language in self.supported_languages

    def _empty_result(self, success: bool = True, error: str = "") -> ToolResult:
        return ToolResult(
            tool_name=self.name,
            success=success,
            findings=[],
            raw_output="",
            error=error,
        )
