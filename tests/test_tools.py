"""Tests for the tool registry and tool selection logic."""

from __future__ import annotations

import pytest

from code_reviewer.schemas import Language
from code_reviewer.tools.registry import get_tools_for_languages, TOOL_REGISTRY


class TestToolRegistry:
    def test_registry_not_empty(self):
        assert len(TOOL_REGISTRY) > 0

    def test_all_tools_have_names(self):
        for tool in TOOL_REGISTRY:
            assert tool.name, f"Tool {tool.__class__.__name__} has no name"

    def test_all_tools_have_supported_languages(self):
        for tool in TOOL_REGISTRY:
            assert len(tool.supported_languages) > 0, (
                f"Tool {tool.name} supports no languages"
            )


class TestToolSelection:
    def test_python_selects_python_tools(self):
        tools = get_tools_for_languages({Language.PYTHON})
        names = {t.name for t in tools}
        assert "semgrep" in names
        assert "bandit" in names
        assert "ruff" in names
        assert "pylint" in names
        assert "pytest_coverage" in names

    def test_cpp_selects_cppcheck_and_semgrep(self):
        tools = get_tools_for_languages({Language.CPP})
        names = {t.name for t in tools}
        assert "cppcheck" in names
        assert "semgrep" in names
        # Should NOT include Python-only tools
        assert "bandit" not in names
        assert "ruff" not in names

    def test_dart_selects_dart_analyze_and_semgrep(self):
        tools = get_tools_for_languages({Language.DART})
        names = {t.name for t in tools}
        assert "dart_analyze" in names
        assert "semgrep" in names

    def test_java_selects_pmd_and_semgrep(self):
        tools = get_tools_for_languages({Language.JAVA})
        names = {t.name for t in tools}
        assert "pmd" in names
        assert "semgrep" in names

    def test_multi_language_selects_union(self):
        tools = get_tools_for_languages({Language.PYTHON, Language.CPP, Language.DART})
        names = {t.name for t in tools}
        # Should include tools for all three
        assert "semgrep" in names
        assert "bandit" in names
        assert "cppcheck" in names
        assert "dart_analyze" in names

    def test_empty_languages_returns_nothing(self):
        tools = get_tools_for_languages(set())
        assert tools == []
