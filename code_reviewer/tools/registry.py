"""Tool registry — maps languages to the tools that should run."""

from __future__ import annotations

from code_reviewer.schemas import Language
from code_reviewer.tools.base import BaseTool
from code_reviewer.tools.semgrep import SemgrepTool
from code_reviewer.tools.bandit_tool import BanditTool
from code_reviewer.tools.ruff_tool import RuffTool
from code_reviewer.tools.pylint_tool import PylintTool
from code_reviewer.tools.cppcheck_tool import CppcheckTool
from code_reviewer.tools.dart_analyze_tool import DartAnalyzeTool
from code_reviewer.tools.java_checkstyle_tool import PMDTool
from code_reviewer.tools.coverage_tool import PytestCoverageTool


TOOL_REGISTRY: list[BaseTool] = [
    SemgrepTool(),       # multi-language security
    BanditTool(),        # Python security
    RuffTool(),          # Python linting
    PylintTool(),        # Python deep lint
    PytestCoverageTool(),# Python test coverage
    CppcheckTool(),      # C/C++
    DartAnalyzeTool(),   # Dart
    PMDTool(),           # Java
]


def get_tools_for_languages(languages: set[Language]) -> list[BaseTool]:
    """Return tools relevant to the detected languages in a PR."""
    selected: list[BaseTool] = []
    for tool in TOOL_REGISTRY:
        if any(tool.supports(lang) for lang in languages):
            selected.append(tool)
    return selected
