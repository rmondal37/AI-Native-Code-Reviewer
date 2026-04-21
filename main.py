"""AI-Native Code Reviewer — application entry point.

Usage:
    # Start the webhook server
    uv run python main.py server

    # Start a Celery worker
    uv run python main.py worker

    # Run a one-off local review (for testing without GitHub)
    uv run python main.py review --repo owner/repo --pr 42
"""

from __future__ import annotations

import argparse
import sys


def start_server() -> None:
    """Launch the FastAPI webhook server."""
    import uvicorn
    from code_reviewer.config import settings

    uvicorn.run(
        "code_reviewer.webhook.server:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level,
        reload=False,
    )


def start_worker() -> None:
    """Launch the Celery worker."""
    from code_reviewer.tasks.celery_app import celery

    celery.worker_main(
        [
            "worker",
            "--loglevel=info",
            "--concurrency=1",  # solo pool needs concurrency=1
            "--pool=solo",  # single thread, avoids all async loop issues
        ]
    )


def run_local_review(repo: str, pr: int) -> None:
    """Run a review directly (no Celery) — useful for local development."""
    import asyncio
    from code_reviewer.github.client import GitHubClient
    from code_reviewer.agent.graph import run_review_agent
    from code_reviewer.output.reviewer import post_review

    async def _main() -> None:
        gh = GitHubClient()
        print(f"Fetching diff for {repo}#{pr}...")
        pr_diff = await gh.get_pr_diff(repo, pr)
        print(f"  {len(pr_diff.files)} files, languages: {pr_diff.languages_detected}")

        print("Running review agent...")
        result = await run_review_agent(pr_diff)

        print(f"\n{'='*60}")
        print(f"Verdict: {result.verdict}")
        print(f"Summary: {result.summary}")
        print(f"Comments: {len(result.comments)}")
        for c in result.comments:
            print(f"  [{c.severity}] {c.file_path}:{c.line} — {c.title}")
            print(f"    {c.body[:200]}")
        print(f"{'='*60}")

        answer = input("\nPost this review to GitHub? [y/N] ")
        if answer.strip().lower() == "y":
            await post_review(gh, repo, pr, pr_diff.head_sha, result)
            print("Review posted!")

    asyncio.run(_main())


def main() -> None:
    parser = argparse.ArgumentParser(description="AI-Native Code Reviewer")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("server", help="Start the webhook server")
    sub.add_parser("worker", help="Start the Celery worker")

    review_parser = sub.add_parser("review", help="Run a local review")
    review_parser.add_argument("--repo", required=True, help="owner/repo")
    review_parser.add_argument("--pr", required=True, type=int, help="PR number")

    args = parser.parse_args()

    if args.command == "server":
        start_server()
    elif args.command == "worker":
        start_worker()
    elif args.command == "review":
        run_local_review(args.repo, args.pr)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
