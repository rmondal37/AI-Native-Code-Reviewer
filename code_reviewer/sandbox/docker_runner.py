"""Docker-based sandbox for running analysis tools on untrusted code.

Each tool invocation runs inside an isolated container with:
- Network disabled (no exfiltration)
- Memory and CPU limits
- Hard timeout
- Read-only bind-mount of the repo checkout
"""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

import docker
import structlog
from docker.errors import ContainerError, ImageNotFound

from code_reviewer.config import settings

logger = structlog.get_logger(__name__)


class SandboxError(Exception):
    """Raised when a sandboxed command fails fatally (not just lint findings)."""


class DockerSandbox:
    """Manages ephemeral Docker containers for tool execution."""

    def __init__(self) -> None:
        self._client: docker.DockerClient | None = None
        self._image = settings.sandbox_image

    @property
    def client(self) -> docker.DockerClient:
        """Lazy-initialise the Docker client on first use."""
        if self._client is None:
            self._client = docker.from_env()
        return self._client

    def run_command(
        self,
        command: list[str],
        repo_dir: str,
        *,
        timeout: int | None = None,
        extra_env: dict[str, str] | None = None,
        output_file: str | None = None,
        image_override: str | None = None,
    ) -> SandboxResult:
        """Execute *command* inside a sandboxed container.

        Args:
            command: The shell command split into argv form.
            repo_dir: Host path to the cloned repository.
            timeout: Per-command timeout in seconds (default from settings).
            extra_env: Additional environment variables.
            output_file: If the tool writes JSON to a file, read it back.
            image_override: Use a different image for this invocation.

        Returns:
            SandboxResult with stdout, stderr, exit code, and optional parsed JSON.
        """
        timeout = timeout or settings.sandbox_timeout_seconds
        image = image_override or self._image
        env = extra_env or {}

        container = None
        start = time.monotonic()

        try:
            container = self.client.containers.run(
                image=image,
                command=command,
                volumes={repo_dir: {"bind": "/workspace", "mode": "ro"}},
                working_dir="/workspace",
                environment=env,
                network_disabled=settings.sandbox_network_disabled,
                mem_limit=settings.sandbox_memory_limit,
                nano_cpus=int(settings.sandbox_cpu_limit * 1e9),
                stdout=True,
                stderr=True,
                detach=True,
                remove=False,
            )

            exit_info = container.wait(timeout=timeout)
            exit_code = exit_info.get("StatusCode", -1)
            stdout = container.logs(stdout=True, stderr=False).decode(errors="replace")
            stderr = container.logs(stdout=False, stderr=True).decode(errors="replace")

            # Optionally read a structured output file from the container
            parsed_json: dict | list | None = None
            if output_file:
                try:
                    bits, _ = container.get_archive(output_file)
                    import tarfile, io

                    tar = tarfile.open(fileobj=io.BytesIO(b"".join(bits)))
                    for member in tar.getmembers():
                        f = tar.extractfile(member)
                        if f:
                            parsed_json = json.loads(f.read())
                            break
                except Exception:
                    logger.debug("output_file_not_found", path=output_file)

            elapsed = time.monotonic() - start
            logger.info(
                "sandbox_run_complete",
                command=command[:3],
                exit_code=exit_code,
                elapsed=f"{elapsed:.1f}s",
            )

            return SandboxResult(
                exit_code=exit_code,
                stdout=stdout,
                stderr=stderr,
                json_output=parsed_json,
                execution_time=elapsed,
            )

        except Exception as exc:
            elapsed = time.monotonic() - start
            logger.error("sandbox_run_error", error=str(exc), elapsed=f"{elapsed:.1f}s")
            return SandboxResult(
                exit_code=-1,
                stdout="",
                stderr=str(exc),
                json_output=None,
                execution_time=elapsed,
            )

        finally:
            if container:
                try:
                    container.remove(force=True)
                except Exception:
                    pass

    def ensure_image_exists(self) -> bool:
        """Check (and optionally build) the sandbox image."""
        try:
            self.client.images.get(self._image)
            return True
        except ImageNotFound:
            logger.warning("sandbox_image_missing", image=self._image)
            return False


class SandboxResult:
    """Result of a sandboxed command execution."""

    def __init__(
        self,
        exit_code: int,
        stdout: str,
        stderr: str,
        json_output: dict | list | None,
        execution_time: float,
    ) -> None:
        self.exit_code = exit_code
        self.stdout = stdout
        self.stderr = stderr
        self.json_output = json_output
        self.execution_time = execution_time

    @property
    def success(self) -> bool:
        return self.exit_code == 0
