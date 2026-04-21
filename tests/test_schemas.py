"""Tests for Pydantic schema validation."""

from __future__ import annotations

import json

import pytest

from code_reviewer.schemas import (
    FileDiff,
    Language,
    PRDiff,
    PRWebhookPayload,
    ReviewComment,
    ReviewResult,
    ToolFinding,
    ToolResult,
)


class TestPRWebhookPayload:
    def test_valid_payload(self):
        raw = {
            "action": "opened",
            "number": 1,
            "pull_request": {
                "number": 1,
                "title": "feat: add auth",
                "user": {"login": "dev"},
                "head": {"sha": "a" * 40, "ref": "feat"},
                "base": {"sha": "b" * 40, "ref": "main"},
                "diff_url": "https://github.com/o/r/pull/1.diff",
                "html_url": "https://github.com/o/r/pull/1",
            },
            "repository": {
                "full_name": "o/r",
                "clone_url": "https://github.com/o/r.git",
            },
        }
        payload = PRWebhookPayload.model_validate(raw)
        assert payload.action == "opened"
        assert payload.pull_request.head.sha == "a" * 40
        assert payload.repository.full_name == "o/r"

    def test_missing_required_field_raises(self):
        with pytest.raises(Exception):
            PRWebhookPayload.model_validate({"action": "opened"})


class TestFileDiff:
    def test_defaults(self):
        fd = FileDiff(filename="main.py", status="added")
        assert fd.language == Language.UNKNOWN
        assert fd.patch == ""
        assert fd.changed_lines == []


class TestPRDiff:
    def test_languages_detected_set(self):
        diff = PRDiff(
            repo_full_name="o/r",
            pr_number=1,
            head_sha="a" * 40,
            base_sha="b" * 40,
            languages_detected={Language.PYTHON, Language.CPP},
        )
        assert Language.PYTHON in diff.languages_detected
        assert Language.DART not in diff.languages_detected


class TestToolFinding:
    def test_minimal_finding(self):
        f = ToolFinding(
            tool="test",
            file_path="a.py",
            severity="high",
            category="security",
            title="Issue",
            message="Details",
        )
        assert f.line is None
        assert f.suggestion == ""


class TestToolResult:
    def test_empty_result(self):
        r = ToolResult(tool_name="test", success=True)
        assert r.findings == []
        assert r.error == ""


class TestReviewResult:
    def test_full_result(self):
        r = ReviewResult(
            summary="Looks good overall.",
            verdict="approve",
            comments=[
                ReviewComment(
                    file_path="x.py",
                    line=10,
                    severity="low",
                    title="Minor",
                    body="Suggestion.",
                ),
            ],
            stats={"total_comments": 1, "low": 1},
        )
        assert r.verdict == "approve"
        assert len(r.comments) == 1

    def test_json_roundtrip(self):
        r = ReviewResult(summary="ok", verdict="comment")
        data = r.model_dump()
        r2 = ReviewResult.model_validate(data)
        assert r2.summary == r.summary
        assert r2.comments == []
