"""Tests for the LangGraph agent — graph structure and node logic."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from code_reviewer.agent.graph import (
    ReviewState,
    build_review_graph,
    finalise,
    plan_tools,
)
from code_reviewer.agent.prompts import SYSTEM_PROMPT, build_user_prompt
from code_reviewer.schemas import (
    Language,
    PRDiff,
    ReviewComment,
    ReviewResult,
    ToolResult,
)


class TestPlanTools:
    @pytest.mark.asyncio
    async def test_plans_python_tools(self, sample_python_diff: PRDiff):
        state: ReviewState = {"pr_diff": sample_python_diff}
        result = await plan_tools(state)
        tools = result["selected_tools"]
        assert "semgrep" in tools
        assert "bandit" in tools
        assert "ruff" in tools

    @pytest.mark.asyncio
    async def test_plans_multi_lang_tools(self, sample_multi_lang_diff: PRDiff):
        state: ReviewState = {"pr_diff": sample_multi_lang_diff}
        result = await plan_tools(state)
        tools = result["selected_tools"]
        assert "semgrep" in tools
        assert "cppcheck" in tools
        assert "dart_analyze" in tools


class TestFinalise:
    @pytest.mark.asyncio
    async def test_converts_llm_response_to_review_result(self):
        state: ReviewState = {
            "llm_response": {
                "summary": "This PR has security issues.",
                "verdict": "request_changes",
                "comments": [
                    {
                        "file_path": "app/auth.py",
                        "line": 13,
                        "severity": "high",
                        "title": "MD5 usage",
                        "body": "MD5 is broken.",
                    },
                ],
            },
            "tool_results": [],
        }
        result = await finalise(state)
        review = result["review_result"]
        assert isinstance(review, ReviewResult)
        assert review.verdict == "request_changes"
        assert len(review.comments) == 1
        assert review.comments[0].severity == "high"

    @pytest.mark.asyncio
    async def test_caps_comments(self):
        comments = [
            {"file_path": f"file{i}.py", "line": i, "severity": "low", "title": "x", "body": "y"}
            for i in range(50)
        ]
        state: ReviewState = {
            "llm_response": {
                "summary": "Many issues.",
                "verdict": "comment",
                "comments": comments,
            },
            "tool_results": [],
        }
        with patch("code_reviewer.agent.graph.settings") as mock_settings:
            mock_settings.max_comments_per_review = 25
            result = await finalise(state)
        assert len(result["review_result"].comments) == 25


class TestGraphStructure:
    def test_graph_compiles(self):
        graph = build_review_graph()
        compiled = graph.compile()
        assert compiled is not None


class TestPrompts:
    def test_system_prompt_not_empty(self):
        assert len(SYSTEM_PROMPT) > 100
        assert "Senior Staff Engineer" in SYSTEM_PROMPT

    def test_build_user_prompt(self):
        prompt = build_user_prompt(
            repo_full_name="owner/repo",
            pr_number=42,
            languages=["python", "cpp"],
            diff_content="some diff",
            tool_results="no issues",
        )
        assert "owner/repo" in prompt
        assert "#42" in prompt
        assert "python" in prompt
        assert "some diff" in prompt
