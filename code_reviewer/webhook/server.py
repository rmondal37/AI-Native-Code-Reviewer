"""FastAPI webhook server — receives GitHub pull_request events."""

from __future__ import annotations

import hashlib
import hmac
from typing import Any

import structlog
from fastapi import FastAPI, Header, HTTPException, Request, status

from code_reviewer.config import settings
from code_reviewer.schemas import PRWebhookPayload
from code_reviewer.tasks.worker import analyse_pr_task

logger = structlog.get_logger(__name__)

app = FastAPI(
    title="AI Code Reviewer",
    description="Receives GitHub webhooks and triggers AI-powered code reviews.",
    version="0.1.0",
)


def _verify_signature(payload_body: bytes, signature: str, secret: str) -> bool:
    """Validate the GitHub webhook HMAC-SHA256 signature."""
    if not secret:
        logger.warning("webhook_secret_not_set", hint="Skipping signature verification")
        return True
    expected = "sha256=" + hmac.new(
        secret.encode(), payload_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/webhook/github")
async def github_webhook(
    request: Request,
    x_github_event: str = Header(default=""),
    x_hub_signature_256: str = Header(default=""),
    x_github_delivery: str = Header(default=""),
) -> dict[str, Any]:
    """Handle incoming GitHub webhook events.

    Only ``pull_request`` events with ``opened``, ``synchronize``, or
    ``reopened`` actions are processed.  Everything else gets a 200 OK
    (GitHub expects a fast 2xx) but is silently ignored.
    """
    body = await request.body()

    # --- Signature verification ---
    if not _verify_signature(body, x_hub_signature_256, settings.github_webhook_secret):
        logger.error("invalid_signature", delivery=x_github_delivery)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Bad signature")

    # --- Event filtering ---
    if x_github_event != "pull_request":
        logger.info("ignored_event", github_event=x_github_event, delivery=x_github_delivery)
        return {"status": "ignored", "reason": f"event '{x_github_event}' not handled"}

    payload = PRWebhookPayload.model_validate_json(body)

    actionable = {"opened", "synchronize", "reopened"}
    if payload.action not in actionable:
        logger.info("ignored_action", action=payload.action, delivery=x_github_delivery)
        return {"status": "ignored", "reason": f"action '{payload.action}' not handled"}

    # --- Enqueue the analysis job ---
    logger.info(
        "pr_event_received",
        repo=payload.repository.full_name,
        pr=payload.number,
        action=payload.action,
        sha=payload.pull_request.head.sha,
        delivery=x_github_delivery,
    )

    try:
        task = analyse_pr_task.delay(
            delivery_id=x_github_delivery,
            repo_full_name=payload.repository.full_name,
            pr_number=payload.number,
            head_sha=payload.pull_request.head.sha,
            base_sha=payload.pull_request.base.sha,
            clone_url=payload.repository.clone_url,
        )
        logger.info("task_queued", task_id=task.id, delivery=x_github_delivery)
    except Exception as exc:
        logger.error("task_queue_failed", error=str(exc), delivery=x_github_delivery)
        raise HTTPException(status_code=500, detail=f"Failed to queue task: {exc}")

    return {
        "status": "queued",
        "task_id": task.id,
        "pr": payload.number,
        "repo": payload.repository.full_name,
    }
