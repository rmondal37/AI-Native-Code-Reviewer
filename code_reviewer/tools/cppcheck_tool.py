"""cppcheck — static analysis for C/C++ code."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET

import structlog

from code_reviewer.sandbox.docker_runner import DockerSandbox
from code_reviewer.schemas import Language, ToolFinding, ToolResult
from code_reviewer.tools.base import BaseTool

logger = structlog.get_logger(__name__)

CPP_EXTENSIONS = {".cpp", ".cc", ".cxx", ".c", ".h", ".hpp"}

SEVERITY_MAP = {
    "error": "high",
    "warning": "medium",
    "style": "low",
    "performance": "medium",
    "portability": "low",
    "information": "info",
}


class CppcheckTool(BaseTool):
    name = "cppcheck"
    supported_languages = {Language.CPP}

    def __init__(self) -> None:
        self._sandbox = DockerSandbox()

    async def run(self, repo_dir: str, changed_files: list[str]) -> ToolResult:
        cpp_files = [f for f in changed_files if any(f.endswith(e) for e in CPP_EXTENSIONS)]
        if not cpp_files:
            return self._empty_result()

        command = [
            "cppcheck",
            "--enable=all",
            "--xml",
            "--suppress=missingInclude",
            *cpp_files,
        ]

        result = self._sandbox.run_command(command, repo_dir)

        # cppcheck writes XML to stderr
        findings: list[ToolFinding] = []
        xml_output = result.stderr if result.stderr else ""
        try:
            root = ET.fromstring(xml_output)
            for error in root.iter("error"):
                sev = SEVERITY_MAP.get(error.get("severity", ""), "medium")
                location = error.find("location")
                file_path = ""
                line = None
                if location is not None:
                    file_path = location.get("file", "")
                    line_str = location.get("line")
                    line = int(line_str) if line_str else None

                findings.append(
                    ToolFinding(
                        tool=self.name,
                        file_path=file_path,
                        line=line,
                        severity=sev,
                        category="logic" if sev in ("high", "medium") else "style",
                        rule_id=error.get("id", ""),
                        title=error.get("id", "cppcheck finding"),
                        message=error.get("msg", ""),
                    )
                )
        except ET.ParseError as exc:
            logger.warning("cppcheck_parse_error", error=str(exc))

        return ToolResult(
            tool_name=self.name,
            success=True,
            findings=findings,
            raw_output=xml_output[:5000],
            error="" if findings or not result.stderr else result.stderr[:2000],
            execution_time_seconds=result.execution_time,
        )
