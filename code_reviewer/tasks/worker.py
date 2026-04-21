"""Celery task definitions — the bridge between webhook and agent."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import tempfile
import traceback

import structlog

from code_reviewer.config import settings
from code_reviewer.tasks.celery_app import celery

logger = structlog.get_logger(__name__)


def _run_async(coro):  # type: ignore[no-untyped-def]
    """Run an async coroutine from synchronous Celery context."""
    return asyncio.run(coro)


@celery.task(
    name="code_reviewer.tasks.analyse_pr",
    bind=True,
    max_retries=2,
    default_retry_delay=30,
    acks_late=True,
)
def analyse_pr_task(
    self,  # type: ignore[no-untyped-def]
    delivery_id: str,
    repo_full_name: str,
    pr_number: int,
    head_sha: str,
    base_sha: str,
    clone_url: str,
) -> dict:
    """Top-level Celery task that orchestrates a full PR review.

    Steps:
    1. Create / resume a ReviewJob in the database.
    2. Fetch the PR diff via GitHub API.
    3. Invoke the LangGraph agent loop (tool execution → LLM analysis).
    4. Post findings as PR review comments.
    5. Set GitHub Check status.
    """
    log = logger.bind(
        delivery_id=delivery_id,
        repo=repo_full_name,
        pr=pr_number,
        task_id=self.request.id,
    )
    log.info("task_started")

    try:
        result = _run_async(
            _execute_review(
                delivery_id=delivery_id,
                repo_full_name=repo_full_name,
                pr_number=pr_number,
                head_sha=head_sha,
                base_sha=base_sha,
                clone_url=clone_url,
                celery_task_id=self.request.id or "",
                log=log,
            )
        )
        log.info("task_completed", verdict=result.get("verdict"))
        return result
    except Exception as exc:
        log.error("task_failed", error=str(exc), tb=traceback.format_exc())
        raise self.retry(exc=exc)


async def _execute_review(
    *,
    delivery_id: str,
    repo_full_name: str,
    pr_number: int,
    head_sha: str,
    base_sha: str,
    clone_url: str,
    celery_task_id: str,
    log: structlog.stdlib.BoundLogger,
) -> dict:
    """Async review pipeline — called inside the Celery task."""
    from code_reviewer.database import create_fresh_engine
    from code_reviewer.github.client import GitHubClient
    from code_reviewer.agent.graph import run_review_agent
    from code_reviewer.output.reviewer import post_review
    from code_reviewer.models import JobStatus, ReviewJob
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    # Create fresh engine for this task execution
    engine = create_fresh_engine()
    async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with async_session() as session:
            # --- Upsert job record (supports idempotent retries) ---
            stmt = select(ReviewJob).where(ReviewJob.github_delivery_id == delivery_id)
            existing = (await session.execute(stmt)).scalar_one_or_none()

            if existing and existing.status == JobStatus.COMPLETED:
                log.info("job_already_completed")
                return {"verdict": "already_completed"}

            if existing:
                job = existing
                job.status = JobStatus.FETCHING_DIFF
                job.celery_task_id = celery_task_id
            else:
                job = ReviewJob(
                    github_delivery_id=delivery_id,
                    repo_full_name=repo_full_name,
                    pr_number=pr_number,
                    head_sha=head_sha,
                    status=JobStatus.FETCHING_DIFF,
                    celery_task_id=celery_task_id,
                )
                session.add(job)
            await session.commit()
            await session.refresh(job)

            gh = GitHubClient()

            # Step 1: Fetch diff
            log.info("fetching_diff")
            pr_diff = await gh.get_pr_diff(repo_full_name, pr_number)

            # Step 1.5: Clone the repo at the PR head SHA so tools can analyze actual files
            repo_dir = tempfile.mkdtemp(prefix="code-review-")
            try:
                auth_clone_url = clone_url
                if settings.github_token and "github.com" in clone_url:
                    auth_clone_url = clone_url.replace(
                        "https://", f"https://x-access-token:{settings.github_token}@"
                    )

                log.info("cloning_repo", clone_url=clone_url, sha=head_sha)
                subprocess.run(
                    ["git", "clone", "--depth=1", "--single-branch", auth_clone_url, repo_dir],
                    check=True,
                    capture_output=True,
                    timeout=120,
                )
                subprocess.run(
                    ["git", "fetch", "origin", head_sha, "--depth=1"],
                    cwd=repo_dir,
                    check=True,
                    capture_output=True,
                    timeout=60,
                )
                subprocess.run(
                    ["git", "checkout", head_sha],
                    cwd=repo_dir,
                    check=True,
                    capture_output=True,
                    timeout=30,
                )
                log.info("repo_cloned", repo_dir=repo_dir)

                # Step 2: Run agent (tool execution + LLM analysis)
                job.status = JobStatus.RUNNING_TOOLS
                await session.commit()

                log.info("running_agent", files=len(pr_diff.files), languages=list(pr_diff.languages_detected))
                review_result = await run_review_agent(pr_diff, repo_dir=repo_dir)

                # Step 3: Post review
                job.status = JobStatus.POSTING_REVIEW
                await session.commit()

                log.info("posting_review", comments=len(review_result.comments))
                await post_review(gh, repo_full_name, pr_number, head_sha, review_result)

                # Step 4: Done
                job.status = JobStatus.COMPLETED
                job.checkpoint_data = json.dumps({
                    "verdict": review_result.verdict,
                    "stats": review_result.stats,
                })
                await session.commit()

                return {
                    "verdict": review_result.verdict,
                    "comments_posted": len(review_result.comments),
                    "stats": review_result.stats,
                }
            finally:
                # Clean up cloned repo
                shutil.rmtree(repo_dir, ignore_errors=True)
    finally:
        # Ensure engine is disposed to prevent loop conflicts
        try:
            await engine.dispose()
        except Exception:
            pass  # Loop may already be closed, ignore
