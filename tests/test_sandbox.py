"""Tests for the Docker sandbox runner (mocked Docker client)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch, PropertyMock

import pytest

from code_reviewer.sandbox.docker_runner import DockerSandbox, SandboxResult


class TestSandboxResult:
    def test_success_when_exit_zero(self):
        r = SandboxResult(exit_code=0, stdout="ok", stderr="", json_output=None, execution_time=1.0)
        assert r.success is True

    def test_failure_when_exit_nonzero(self):
        r = SandboxResult(exit_code=1, stdout="", stderr="err", json_output=None, execution_time=0.5)
        assert r.success is False

    def test_failure_when_exit_negative(self):
        r = SandboxResult(exit_code=-1, stdout="", stderr="timeout", json_output=None, execution_time=120.0)
        assert r.success is False


class TestDockerSandbox:
    def test_lazy_client_not_created_on_init(self):
        """DockerSandbox should NOT connect to Docker on __init__."""
        sandbox = DockerSandbox()
        # _client should be None until first access via the property
        assert sandbox._client is None

    @patch("code_reviewer.sandbox.docker_runner.docker")
    def test_lazy_client_created_on_first_access(self, mock_docker: MagicMock):
        mock_docker.from_env.return_value = MagicMock()
        sandbox = DockerSandbox()
        _ = sandbox.client  # trigger lazy init
        mock_docker.from_env.assert_called_once()

    @patch("code_reviewer.sandbox.docker_runner.docker")
    def test_run_command_success(self, mock_docker: MagicMock):
        mock_container = MagicMock()
        mock_container.wait.return_value = {"StatusCode": 0}
        mock_container.logs.side_effect = [
            b'{"results": []}',  # stdout
            b"",                  # stderr
        ]

        mock_client = MagicMock()
        mock_client.containers.run.return_value = mock_container
        mock_docker.from_env.return_value = mock_client

        sandbox = DockerSandbox()
        result = sandbox.run_command(
            ["semgrep", "scan", "--json"],
            "/tmp/repo",
        )

        assert result.success
        assert result.exit_code == 0
        mock_container.remove.assert_called_once_with(force=True)

    @patch("code_reviewer.sandbox.docker_runner.docker")
    def test_run_command_failure(self, mock_docker: MagicMock):
        mock_container = MagicMock()
        mock_container.wait.return_value = {"StatusCode": 1}
        mock_container.logs.side_effect = [
            b"",          # stdout
            b"error msg", # stderr
        ]

        mock_client = MagicMock()
        mock_client.containers.run.return_value = mock_container
        mock_docker.from_env.return_value = mock_client

        sandbox = DockerSandbox()
        result = sandbox.run_command(["bad", "command"], "/tmp/repo")

        assert not result.success
        assert result.exit_code == 1

    @patch("code_reviewer.sandbox.docker_runner.docker")
    def test_run_command_exception_returns_error_result(self, mock_docker: MagicMock):
        mock_client = MagicMock()
        mock_client.containers.run.side_effect = RuntimeError("Docker daemon down")
        mock_docker.from_env.return_value = mock_client

        sandbox = DockerSandbox()
        result = sandbox.run_command(["test"], "/tmp/repo")

        assert not result.success
        assert result.exit_code == -1
        assert "Docker daemon down" in result.stderr

    @patch("code_reviewer.sandbox.docker_runner.docker")
    def test_run_command_with_image_override(self, mock_docker: MagicMock):
        mock_container = MagicMock()
        mock_container.wait.return_value = {"StatusCode": 0}
        mock_container.logs.side_effect = [b"ok", b""]

        mock_client = MagicMock()
        mock_client.containers.run.return_value = mock_container
        mock_docker.from_env.return_value = mock_client

        sandbox = DockerSandbox()
        sandbox.run_command(
            ["dart", "analyze"],
            "/tmp/repo",
            image_override="dart:stable",
        )

        call_kwargs = mock_client.containers.run.call_args
        assert call_kwargs[1]["image"] == "dart:stable" or call_kwargs[0][0] == "dart:stable"

    @patch("code_reviewer.sandbox.docker_runner.docker")
    def test_ensure_image_exists_true(self, mock_docker: MagicMock):
        mock_client = MagicMock()
        mock_docker.from_env.return_value = mock_client

        sandbox = DockerSandbox()
        assert sandbox.ensure_image_exists() is True

    @patch("code_reviewer.sandbox.docker_runner.docker")
    def test_ensure_image_exists_false(self, mock_docker: MagicMock):
        from docker.errors import ImageNotFound

        mock_client = MagicMock()
        mock_client.images.get.side_effect = ImageNotFound("not found")
        mock_docker.from_env.return_value = mock_client

        sandbox = DockerSandbox()
        assert sandbox.ensure_image_exists() is False
