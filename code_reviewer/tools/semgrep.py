"""Semgrep — multi-language static analysis for security patterns."""

from __future__ import annotations

import json

import structlog

from code_reviewer.sandbox.docker_runner import DockerSandbox
from code_reviewer.schemas import Language, ToolFinding, ToolResult
from code_reviewer.tools.base import BaseTool

logger = structlog.get_logger(__name__)

SEVERITY_MAP = {
    "ERROR": "high",
    "WARNING": "medium",
    "INFO": "low",
}


class SemgrepTool(BaseTool):
    name = "semgrep"
    supported_languages = {
        Language.PYTHON,
        Language.JAVA,
        Language.CPP,
        Language.DART,
        Language.JAVASCRIPT,
        Language.TYPESCRIPT,
    }

    def __init__(self) -> None:
        self._sandbox = DockerSandbox()

    async def run(self, repo_dir: str, changed_files: list[str]) -> ToolResult:
        if not changed_files:
            return self._empty_result()

        command = [
            "semgrep",
            "scan",
            "--json",
            "--config=auto",
            "--metrics=off",
            "--no-git-ignore",
            *changed_files,
        ]

        result = self._sandbox.run_command(
            command,
            repo_dir,
            image_override="returntocorp/semgrep:latest",
        )

        findings: list[ToolFinding] = []
        try:
            data = json.loads(result.stdout) if result.stdout.strip() else {}
            for r in data.get("results", []):
                findings.append(
                    ToolFinding(
                        tool=self.name,
                        file_path=r.get("path", ""),
                        line=r.get("start", {}).get("line"),
                        end_line=r.get("end", {}).get("line"),
                        severity=SEVERITY_MAP.get(r.get("extra", {}).get("severity", ""), "medium"),
                        category="security",
                        rule_id=r.get("check_id", ""),
                        title=r.get("check_id", "semgrep finding"),
                        message=r.get("extra", {}).get("message", ""),
                        suggestion=r.get("extra", {}).get("fix", ""),
                    )
                )
        except (json.JSONDecodeError, KeyError) as exc:
            logger.warning("semgrep_parse_error", error=str(exc))

        return ToolResult(
            tool_name=self.name,
            success=True,
            findings=findings,
            raw_output=result.stdout[:5000],
            error=result.stderr[:2000] if result.stderr else "",
            execution_time_seconds=result.execution_time,
        )
