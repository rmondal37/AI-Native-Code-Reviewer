"""Bandit — Python-specific security linter."""

from __future__ import annotations

import json

import structlog

from code_reviewer.sandbox.docker_runner import DockerSandbox
from code_reviewer.schemas import Language, ToolFinding, ToolResult
from code_reviewer.tools.base import BaseTool

logger = structlog.get_logger(__name__)

SEVERITY_MAP = {
    "HIGH": "high",
    "MEDIUM": "medium",
    "LOW": "low",
}

CONFIDENCE_BOOST = {"HIGH": 1, "MEDIUM": 0, "LOW": -1}


class BanditTool(BaseTool):
    name = "bandit"
    supported_languages = {Language.PYTHON}

    def __init__(self) -> None:
        self._sandbox = DockerSandbox()

    async def run(self, repo_dir: str, changed_files: list[str]) -> ToolResult:
        py_files = [f for f in changed_files if f.endswith(".py")]
        if not py_files:
            return self._empty_result()

        command = ["bandit", "-f", "json", "-r", *py_files]

        result = self._sandbox.run_command(command, repo_dir)

        findings: list[ToolFinding] = []
        try:
            data = json.loads(result.stdout) if result.stdout.strip() else {}
            for r in data.get("results", []):
                sev = SEVERITY_MAP.get(r.get("issue_severity", ""), "medium")
                findings.append(
                    ToolFinding(
                        tool=self.name,
                        file_path=r.get("filename", ""),
                        line=r.get("line_number"),
                        end_line=r.get("end_col_offset"),
                        severity=sev,
                        category="security",
                        rule_id=r.get("test_id", ""),
                        title=r.get("test_name", "bandit finding"),
                        message=r.get("issue_text", ""),
                    )
                )
        except (json.JSONDecodeError, KeyError) as exc:
            logger.warning("bandit_parse_error", error=str(exc))

        return ToolResult(
            tool_name=self.name,
            success=True,
            findings=findings,
            raw_output=result.stdout[:5000],
            error=result.stderr[:2000] if result.stderr else "",
            execution_time_seconds=result.execution_time,
        )
