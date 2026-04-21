"""Tests for the output / reviewer layer."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from code_reviewer.output.reviewer import _should_fail, post_review
from code_reviewer.schemas import ReviewComment, ReviewResult


class TestShouldFail:
    @patch("code_reviewer.output.reviewer.settings")
    def test_fails_on_high_severity(self, mock_settings: MagicMock):
        mock_settings.severity_fail_threshold = "high"
        result = ReviewResult(
            summary="Issues found.",
            verdict="request_changes",
            comments=[
                ReviewComment(
                    file_path="a.py", line=1, severity="high",
                    title="Bad", body="Details",
                ),
            ],
        )
        assert _should_fail(result) is True

    @patch("code_reviewer.output.reviewer.settings")
    def test_passes_when_only_low(self, mock_settings: MagicMock):
        mock_settings.severity_fail_threshold = "high"
        result = ReviewResult(
            summary="Minor issues.",
            verdict="comment",
            comments=[
                ReviewComment(
                    file_path="a.py", line=1, severity="low",
                    title="Nit", body="Details",
                ),
            ],
        )
        assert _should_fail(result) is False

    @patch("code_reviewer.output.reviewer.settings")
    def test_fails_on_critical(self, mock_settings: MagicMock):
        mock_settings.severity_fail_threshold = "high"
        result = ReviewResult(
            summary="Critical.",
            verdict="request_changes",
            comments=[
                ReviewComment(
                    file_path="a.py", line=1, severity="critical",
                    title="CVE", body="Details",
                ),
            ],
        )
        assert _should_fail(result) is True

    @patch("code_reviewer.output.reviewer.settings")
    def test_no_comments_passes(self, mock_settings: MagicMock):
        mock_settings.severity_fail_threshold = "high"
        result = ReviewResult(summary="Clean.", verdict="approve", comments=[])
        assert _should_fail(result) is False

    @patch("code_reviewer.output.reviewer.settings")
    def test_medium_threshold(self, mock_settings: MagicMock):
        mock_settings.severity_fail_threshold = "medium"
        result = ReviewResult(
            summary="Some issues.",
            verdict="comment",
            comments=[
                ReviewComment(
                    file_path="a.py", line=1, severity="medium",
                    title="Warn", body="Details",
                ),
            ],
        )
        assert _should_fail(result) is True


class TestPostReview:
    @pytest.mark.asyncio
    async def test_posts_review_and_sets_status(self):
        gh = AsyncMock()
        result = ReviewResult(
            summary="Looks good.",
            verdict="approve",
            comments=[],
            stats={"total_comments": 0},
        )

        with patch("code_reviewer.output.reviewer.settings") as mock_settings:
            mock_settings.severity_fail_threshold = "high"
            await post_review(gh, "owner/repo", 1, "abc123", result)

        # Should have set pending, posted review, then set success
        assert gh.set_check_status.call_count == 2
        first_call = gh.set_check_status.call_args_list[0]
        assert first_call.kwargs["state"] == "pending" or first_call[1]["state"] == "pending"

        last_call = gh.set_check_status.call_args_list[1]
        last_state = last_call.kwargs.get("state") or last_call[1].get("state")
        assert last_state == "success"

        gh.post_review.assert_called_once()

    @pytest.mark.asyncio
    async def test_sets_failure_on_high_severity(self):
        gh = AsyncMock()
        result = ReviewResult(
            summary="Security issue.",
            verdict="request_changes",
            comments=[
                ReviewComment(
                    file_path="a.py", line=1, severity="high",
                    title="Vuln", body="Details",
                ),
            ],
            stats={"total_comments": 1, "high": 1},
        )

        with patch("code_reviewer.output.reviewer.settings") as mock_settings:
            mock_settings.severity_fail_threshold = "high"
            await post_review(gh, "owner/repo", 1, "abc123", result)

        last_call = gh.set_check_status.call_args_list[-1]
        last_state = last_call.kwargs.get("state") or last_call[1].get("state")
        assert last_state == "failure"

    @pytest.mark.asyncio
    async def test_sets_error_on_exception(self):
        gh = AsyncMock()
        gh.post_review.side_effect = RuntimeError("API down")
        result = ReviewResult(summary="x", verdict="comment")

        with patch("code_reviewer.output.reviewer.settings") as mock_settings:
            mock_settings.severity_fail_threshold = "high"
            with pytest.raises(RuntimeError, match="API down"):
                await post_review(gh, "owner/repo", 1, "abc123", result)

        # Should have set error status
        last_call = gh.set_check_status.call_args_list[-1]
        last_state = last_call.kwargs.get("state") or last_call[1].get("state")
        assert last_state == "error"
