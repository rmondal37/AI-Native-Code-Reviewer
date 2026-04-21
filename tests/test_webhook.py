"""Tests for the webhook server."""

from __future__ import annotations

import hashlib
import hmac
import json
from unittest.mock import patch, MagicMock

import pytest
from fastapi.testclient import TestClient

from code_reviewer.webhook.server import app


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def pr_payload() -> dict:
    return {
        "action": "opened",
        "number": 1,
        "pull_request": {
            "number": 1,
            "title": "Add feature",
            "body": "Description",
            "user": {"login": "testuser"},
            "head": {"sha": "abc123" + "0" * 34, "ref": "feature-branch"},
            "base": {"sha": "def456" + "0" * 34, "ref": "main"},
            "diff_url": "https://github.com/owner/repo/pull/1.diff",
            "html_url": "https://github.com/owner/repo/pull/1",
        },
        "repository": {
            "full_name": "owner/repo",
            "clone_url": "https://github.com/owner/repo.git",
            "default_branch": "main",
        },
    }


def _sign_payload(payload: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


class TestHealthEndpoint:
    def test_health(self, client: TestClient):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}


class TestWebhookEndpoint:
    @patch("code_reviewer.webhook.server.settings")
    @patch("code_reviewer.webhook.server.analyse_pr_task")
    def test_pr_opened_queues_task(
        self, mock_task: MagicMock, mock_settings: MagicMock, client: TestClient, pr_payload: dict
    ):
        mock_settings.github_webhook_secret = ""
        mock_task.delay.return_value = MagicMock(id="task-123")

        body = json.dumps(pr_payload).encode()
        resp = client.post(
            "/webhook/github",
            content=body,
            headers={
                "X-GitHub-Event": "pull_request",
                "X-Hub-Signature-256": "",
                "X-GitHub-Delivery": "delivery-001",
                "Content-Type": "application/json",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "queued"
        assert data["task_id"] == "task-123"
        mock_task.delay.assert_called_once()

    @patch("code_reviewer.webhook.server.settings")
    def test_non_pr_event_ignored(
        self, mock_settings: MagicMock, client: TestClient
    ):
        mock_settings.github_webhook_secret = ""
        resp = client.post(
            "/webhook/github",
            content=b'{"action":"completed"}',
            headers={
                "X-GitHub-Event": "check_run",
                "X-Hub-Signature-256": "",
                "X-GitHub-Delivery": "delivery-002",
                "Content-Type": "application/json",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "ignored"

    @patch("code_reviewer.webhook.server.settings")
    def test_closed_action_ignored(
        self, mock_settings: MagicMock, client: TestClient, pr_payload: dict
    ):
        mock_settings.github_webhook_secret = ""
        pr_payload["action"] = "closed"
        body = json.dumps(pr_payload).encode()
        resp = client.post(
            "/webhook/github",
            content=body,
            headers={
                "X-GitHub-Event": "pull_request",
                "X-Hub-Signature-256": "",
                "X-GitHub-Delivery": "delivery-003",
                "Content-Type": "application/json",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "ignored"

    @patch("code_reviewer.webhook.server.settings")
    def test_invalid_signature_rejected(
        self, mock_settings: MagicMock, client: TestClient, pr_payload: dict
    ):
        mock_settings.github_webhook_secret = "real-secret"
        body = json.dumps(pr_payload).encode()
        resp = client.post(
            "/webhook/github",
            content=body,
            headers={
                "X-GitHub-Event": "pull_request",
                "X-Hub-Signature-256": "sha256=badsignature",
                "X-GitHub-Delivery": "delivery-004",
                "Content-Type": "application/json",
            },
        )
        assert resp.status_code == 401

    @patch("code_reviewer.webhook.server.settings")
    @patch("code_reviewer.webhook.server.analyse_pr_task")
    def test_valid_signature_accepted(
        self, mock_task: MagicMock, mock_settings: MagicMock, client: TestClient, pr_payload: dict
    ):
        secret = "test-secret-key"
        mock_settings.github_webhook_secret = secret
        mock_task.delay.return_value = MagicMock(id="task-456")

        body = json.dumps(pr_payload).encode()
        sig = _sign_payload(body, secret)

        resp = client.post(
            "/webhook/github",
            content=body,
            headers={
                "X-GitHub-Event": "pull_request",
                "X-Hub-Signature-256": sig,
                "X-GitHub-Delivery": "delivery-005",
                "Content-Type": "application/json",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "queued"
