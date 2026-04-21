"""Java analysis — PMD and Checkstyle via Semgrep; spotbugs for deeper checks."""

from __future__ import annotations

import json

import structlog

from code_reviewer.sandbox.docker_runner import DockerSandbox
from code_reviewer.schemas import Language, ToolFinding, ToolResult
from code_reviewer.tools.base import BaseTool

logger = structlog.get_logger(__name__)

SEVERITY_MAP = {
    "1": "critical",
    "2": "high",
    "3": "medium",
    "4": "low",
    "5": "info",
}


class PMDTool(BaseTool):
    """PMD static analysis for Java code."""

    name = "pmd"
    supported_languages = {Language.JAVA}

    def __init__(self) -> None:
        self._sandbox = DockerSandbox()

    async def run(self, repo_dir: str, changed_files: list[str]) -> ToolResult:
        java_files = [f for f in changed_files if f.endswith(".java")]
        if not java_files:
            return self._empty_result()

        # PMD can take a comma-separated file list
        file_list = ",".join(java_files)
        command = [
            "pmd", "check",
            "-d", file_list,
            "-R", "rulesets/java/quickstart.xml",
            "-f", "json",
            "--no-cache",
        ]

        result = self._sandbox.run_command(
            command,
            repo_dir,
            image_override="code-reviewer-sandbox:latest",
        )

        findings: list[ToolFinding] = []
        try:
            data = json.loads(result.stdout) if result.stdout.strip() else {}
            for violation_file in data.get("files", []):
                fname = violation_file.get("filename", "")
                for v in violation_file.get("violations", []):
                    priority = str(v.get("priority", "3"))
                    findings.append(
                        ToolFinding(
                            tool=self.name,
                            file_path=fname,
                            line=v.get("beginline"),
                            end_line=v.get("endline"),
                            severity=SEVERITY_MAP.get(priority, "medium"),
                            category="logic" if int(priority) <= 2 else "style",
                            rule_id=v.get("rule", ""),
                            title=v.get("rule", "PMD finding"),
                            message=v.get("description", ""),
                        )
                    )
        except (json.JSONDecodeError, KeyError, ValueError) as exc:
            logger.warning("pmd_parse_error", error=str(exc))

        return ToolResult(
            tool_name=self.name,
            success=True,
            findings=findings,
            raw_output=result.stdout[:5000],
            error=result.stderr[:2000] if result.stderr else "",
            execution_time_seconds=result.execution_time,
        )
