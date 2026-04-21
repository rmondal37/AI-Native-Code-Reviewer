"""Output layer — posts review comments and sets check statuses on GitHub."""

from __future__ import annotations

import structlog

from code_reviewer.config import settings
from code_reviewer.github.client import GitHubClient
from code_reviewer.schemas import ReviewResult

logger = structlog.get_logger(__name__)

SEVERITY_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}


def _should_fail(result: ReviewResult) -> bool:
    """Determine if the review should set a failing check status."""
    threshold = SEVERITY_RANK.get(settings.severity_fail_threshold, 3)
    for c in result.comments:
        if SEVERITY_RANK.get(c.severity, 0) >= threshold:
            return True
    return False


async def post_review(
    gh: GitHubClient,
    repo_full_name: str,
    pr_number: int,
    head_sha: str,
    result: ReviewResult,
) -> None:
    """Post review comments and set check status on GitHub.

    Steps:
    1. Set check status to "pending".
    2. Post the PR review (inline comments + summary).
    3. Set check status to "success" or "failure" based on findings.
    """
    # 1. Pending status
    await gh.set_check_status(
        repo_full_name,
        head_sha,
        state="pending",
        description="AI code review in progress…",
    )

    try:
        # 2. Post review
        await gh.post_review(repo_full_name, pr_number, head_sha, result)

        # 3. Final status
        failed = _should_fail(result)
        state = "failure" if failed else "success"
        desc = (
            f"Review complete — {result.stats.get('total_comments', 0)} comments"
            f" ({result.verdict})"
        )

        await gh.set_check_status(
            repo_full_name,
            head_sha,
            state=state,
            description=desc,
        )

        logger.info(
            "review_posted_successfully",
            repo=repo_full_name,
            pr=pr_number,
            verdict=result.verdict,
            check_state=state,
        )

    except Exception as exc:
        logger.error("review_post_failed", error=str(exc))
        await gh.set_check_status(
            repo_full_name,
            head_sha,
            state="error",
            description=f"Review failed: {str(exc)[:100]}",
        )
        raise
