"""dart analyze — static analysis for Dart code."""

from __future__ import annotations

import json
import re

import structlog

from code_reviewer.sandbox.docker_runner import DockerSandbox
from code_reviewer.schemas import Language, ToolFinding, ToolResult
from code_reviewer.tools.base import BaseTool

logger = structlog.get_logger(__name__)

SEVERITY_MAP = {
    "ERROR": "high",
    "WARNING": "medium",
    "INFO": "low",
    "LINT": "low",
}

# Pattern: SEVERITY|TYPE|FILE|LINE|COL|MESSAGE
ANALYZE_LINE_RE = re.compile(
    r"^\s*(ERROR|WARNING|INFO|LINT)\|([^|]*)\|([^|]*)\|(\d+)\|(\d+)\|(.*)$"
)


class DartAnalyzeTool(BaseTool):
    name = "dart_analyze"
    supported_languages = {Language.DART}

    def __init__(self) -> None:
        self._sandbox = DockerSandbox()

    async def run(self, repo_dir: str, changed_files: list[str]) -> ToolResult:
        dart_files = [f for f in changed_files if f.endswith(".dart")]
        if not dart_files:
            return self._empty_result()

        # dart analyze outputs machine-readable format with --format=machine
        command = ["dart", "analyze", "--format=machine", "."]
        result = self._sandbox.run_command(
            command,
            repo_dir,
            image_override="dart:stable",
        )

        findings: list[ToolFinding] = []
        changed_set = set(dart_files)

        for line in result.stdout.splitlines():
            m = ANALYZE_LINE_RE.match(line)
            if not m:
                continue

            severity_str, rule_type, file_path, line_no, col, message = m.groups()

            # Only report findings in changed files
            if file_path not in changed_set:
                continue

            findings.append(
                ToolFinding(
                    tool=self.name,
                    file_path=file_path,
                    line=int(line_no),
                    severity=SEVERITY_MAP.get(severity_str, "low"),
                    category="style" if severity_str in ("LINT", "INFO") else "logic",
                    rule_id=rule_type.strip(),
                    title=f"Dart {severity_str.lower()}: {rule_type.strip()}",
                    message=message.strip(),
                )
            )

        return ToolResult(
            tool_name=self.name,
            success=True,
            findings=findings,
            raw_output=result.stdout[:5000],
            error=result.stderr[:2000] if result.stderr else "",
            execution_time_seconds=result.execution_time,
        )
