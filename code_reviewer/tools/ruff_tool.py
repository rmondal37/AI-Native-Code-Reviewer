"""Ruff — fast Python linter for style and logical errors."""

from __future__ import annotations

import json

import structlog

from code_reviewer.sandbox.docker_runner import DockerSandbox
from code_reviewer.schemas import Language, ToolFinding, ToolResult
from code_reviewer.tools.base import BaseTool

logger = structlog.get_logger(__name__)

# Ruff codes → severity heuristic
SEVERITY_PREFIXES = {
    "S": "high",      # security (bandit-compat rules)
    "B": "medium",    # bugbear
    "E": "low",       # pycodestyle errors
    "W": "low",       # pycodestyle warnings
    "F": "medium",    # pyflakes
    "C": "low",       # conventions
    "I": "info",      # isort
    "N": "info",      # pep8-naming
}


def _severity_from_code(code: str) -> str:
    for prefix, sev in SEVERITY_PREFIXES.items():
        if code.startswith(prefix):
            return sev
    return "low"


class RuffTool(BaseTool):
    name = "ruff"
    supported_languages = {Language.PYTHON}

    def __init__(self) -> None:
        self._sandbox = DockerSandbox()

    async def run(self, repo_dir: str, changed_files: list[str]) -> ToolResult:
        py_files = [f for f in changed_files if f.endswith(".py")]
        if not py_files:
            return self._empty_result()

        command = ["ruff", "check", "--output-format=json", "--no-fix", *py_files]
        result = self._sandbox.run_command(command, repo_dir)

        findings: list[ToolFinding] = []
        try:
            items = json.loads(result.stdout) if result.stdout.strip() else []
            for item in items:
                code = item.get("code", "")
                findings.append(
                    ToolFinding(
                        tool=self.name,
                        file_path=item.get("filename", ""),
                        line=item.get("location", {}).get("row"),
                        end_line=item.get("end_location", {}).get("row"),
                        severity=_severity_from_code(code),
                        category="style",
                        rule_id=code,
                        title=f"Ruff {code}",
                        message=item.get("message", ""),
                        suggestion=item.get("fix", {}).get("message", "") if item.get("fix") else "",
                    )
                )
        except (json.JSONDecodeError, KeyError) as exc:
            logger.warning("ruff_parse_error", error=str(exc))

        return ToolResult(
            tool_name=self.name,
            success=True,
            findings=findings,
            raw_output=result.stdout[:5000],
            error=result.stderr[:2000] if result.stderr else "",
            execution_time_seconds=result.execution_time,
        )
