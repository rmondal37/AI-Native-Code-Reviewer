"""Pylint — Python linter for deeper logical and convention checks."""

from __future__ import annotations

import json

import structlog

from code_reviewer.sandbox.docker_runner import DockerSandbox
from code_reviewer.schemas import Language, ToolFinding, ToolResult
from code_reviewer.tools.base import BaseTool

logger = structlog.get_logger(__name__)

# Pylint message types → severity
TYPE_SEVERITY = {
    "fatal": "critical",
    "error": "high",
    "warning": "medium",
    "convention": "low",
    "refactor": "low",
    "information": "info",
}


class PylintTool(BaseTool):
    name = "pylint"
    supported_languages = {Language.PYTHON}

    def __init__(self) -> None:
        self._sandbox = DockerSandbox()

    async def run(self, repo_dir: str, changed_files: list[str]) -> ToolResult:
        py_files = [f for f in changed_files if f.endswith(".py")]
        if not py_files:
            return self._empty_result()

        command = [
            "pylint",
            "--output-format=json2",
            "--disable=C0114,C0115,C0116",  # skip missing docstring noise
            *py_files,
        ]
        result = self._sandbox.run_command(command, repo_dir)

        findings: list[ToolFinding] = []
        try:
            data = json.loads(result.stdout) if result.stdout.strip() else {}
            messages = data.get("messages", []) if isinstance(data, dict) else data
            for msg in messages:
                msg_type = msg.get("type", "convention")
                findings.append(
                    ToolFinding(
                        tool=self.name,
                        file_path=msg.get("path", ""),
                        line=msg.get("line"),
                        end_line=msg.get("endLine"),
                        severity=TYPE_SEVERITY.get(msg_type, "low"),
                        category="logic" if msg_type in ("error", "fatal") else "style",
                        rule_id=msg.get("message-id", msg.get("symbol", "")),
                        title=msg.get("symbol", "pylint finding"),
                        message=msg.get("message", ""),
                    )
                )
        except (json.JSONDecodeError, KeyError) as exc:
            logger.warning("pylint_parse_error", error=str(exc))

        return ToolResult(
            tool_name=self.name,
            success=True,
            findings=findings,
            raw_output=result.stdout[:5000],
            error=result.stderr[:2000] if result.stderr else "",
            execution_time_seconds=result.execution_time,
        )
