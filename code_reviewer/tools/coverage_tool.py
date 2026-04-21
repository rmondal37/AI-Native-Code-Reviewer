"""Test coverage analysis — checks whether new/changed code has test coverage."""

from __future__ import annotations

import json
import re

import structlog

from code_reviewer.sandbox.docker_runner import DockerSandbox
from code_reviewer.schemas import Language, ToolFinding, ToolResult
from code_reviewer.tools.base import BaseTool

logger = structlog.get_logger(__name__)


class PytestCoverageTool(BaseTool):
    """Runs pytest with coverage and checks whether changed lines are covered."""

    name = "pytest_coverage"
    supported_languages = {Language.PYTHON}

    def __init__(self) -> None:
        self._sandbox = DockerSandbox()

    async def run(self, repo_dir: str, changed_files: list[str]) -> ToolResult:
        py_files = [f for f in changed_files if f.endswith(".py")]
        if not py_files:
            return self._empty_result()

        # Run pytest with JSON coverage report
        command = [
            "sh", "-c",
            "pip install -q pytest pytest-cov 2>/dev/null && "
            "python -m pytest --cov=. --cov-report=json:/tmp/cov.json "
            "-x -q --tb=short 2>&1 || true && "
            "cat /tmp/cov.json 2>/dev/null || echo '{}'",
        ]

        result = self._sandbox.run_command(
            command,
            repo_dir,
            timeout=180,  # tests can be slow
            image_override="python:3.12-slim",
        )

        findings: list[ToolFinding] = []
        try:
            # Try to extract JSON from stdout (it may have pytest output before it)
            json_start = result.stdout.rfind("{")
            if json_start >= 0:
                cov_data = json.loads(result.stdout[json_start:])
            else:
                cov_data = {}

            files_section = cov_data.get("files", {})
            changed_set = set(py_files)

            for fpath, info in files_section.items():
                if fpath not in changed_set:
                    continue
                missing = info.get("missing_lines", [])
                coverage_pct = info.get("summary", {}).get("percent_covered", 100)

                if missing:
                    findings.append(
                        ToolFinding(
                            tool=self.name,
                            file_path=fpath,
                            line=missing[0] if missing else None,
                            severity="medium" if coverage_pct < 50 else "low",
                            category="coverage",
                            rule_id="missing_coverage",
                            title=f"Test coverage: {coverage_pct:.0f}%",
                            message=(
                                f"Lines not covered by tests: {missing[:20]}"
                                f"{'...' if len(missing) > 20 else ''}"
                            ),
                            suggestion="Add tests covering the uncovered lines.",
                        )
                    )

            # Overall coverage stat
            total_cov = cov_data.get("totals", {}).get("percent_covered", None)
            if total_cov is not None and total_cov < 60:
                findings.append(
                    ToolFinding(
                        tool=self.name,
                        file_path="(project)",
                        severity="medium",
                        category="coverage",
                        rule_id="low_overall_coverage",
                        title=f"Overall test coverage is {total_cov:.0f}%",
                        message="Overall project test coverage is below 60%.",
                        suggestion="Consider adding more tests.",
                    )
                )

        except (json.JSONDecodeError, KeyError) as exc:
            logger.warning("coverage_parse_error", error=str(exc))

        return ToolResult(
            tool_name=self.name,
            success=True,
            findings=findings,
            raw_output=result.stdout[:5000],
            error=result.stderr[:2000] if result.stderr else "",
            execution_time_seconds=result.execution_time,
        )
