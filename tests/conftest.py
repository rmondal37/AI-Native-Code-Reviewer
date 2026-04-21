"""Shared test fixtures."""

from __future__ import annotations

import pytest

from code_reviewer.schemas import (
    FileDiff,
    Language,
    PRDiff,
    ToolFinding,
    ToolResult,
)


@pytest.fixture
def sample_python_diff() -> PRDiff:
    """A minimal Python-only PR diff for testing."""
    return PRDiff(
        repo_full_name="test-org/test-repo",
        pr_number=42,
        head_sha="abc1234567890abcdef1234567890abcdef123456",
        base_sha="def1234567890abcdef1234567890abcdef123456",
        files=[
            FileDiff(
                filename="app/auth.py",
                status="modified",
                language=Language.PYTHON,
                patch=(
                    "@@ -10,6 +10,12 @@\n"
                    " import hashlib\n"
                    " \n"
                    "+def verify_token(token: str) -> bool:\n"
                    "+    secret = 'hardcoded-secret-123'\n"
                    "+    return hashlib.md5(token.encode()).hexdigest() == secret\n"
                    "+\n"
                ),
                additions=4,
                deletions=0,
                changed_lines=[12, 13, 14, 15],
            ),
            FileDiff(
                filename="app/utils.py",
                status="added",
                language=Language.PYTHON,
                patch=(
                    "@@ -0,0 +1,8 @@\n"
                    "+import subprocess\n"
                    "+\n"
                    "+def run_command(cmd: str) -> str:\n"
                    "+    result = subprocess.run(cmd, shell=True, capture_output=True)\n"
                    "+    return result.stdout.decode()\n"
                ),
                additions=5,
                deletions=0,
                changed_lines=[1, 2, 3, 4, 5],
            ),
        ],
        languages_detected={Language.PYTHON},
    )


@pytest.fixture
def sample_multi_lang_diff() -> PRDiff:
    """A PR diff with multiple languages."""
    return PRDiff(
        repo_full_name="test-org/multi-repo",
        pr_number=7,
        head_sha="aaa1234567890abcdef1234567890abcdef123456",
        base_sha="bbb1234567890abcdef1234567890abcdef123456",
        files=[
            FileDiff(
                filename="src/main.py",
                status="modified",
                language=Language.PYTHON,
                patch="@@ -1,3 +1,5 @@\n+import os\n+print(os.environ)\n",
                additions=2,
                deletions=0,
                changed_lines=[1, 2],
            ),
            FileDiff(
                filename="lib/parser.cpp",
                status="added",
                language=Language.CPP,
                patch="@@ -0,0 +1,5 @@\n+#include <cstring>\n+void parse(char* buf) {\n+    strcpy(buf, \"hello\");\n+}\n",
                additions=4,
                deletions=0,
                changed_lines=[1, 2, 3, 4],
            ),
            FileDiff(
                filename="app/widget.dart",
                status="modified",
                language=Language.DART,
                patch="@@ -5,3 +5,6 @@\n+class MyWidget extends StatelessWidget {\n+  @override\n+  Widget build(BuildContext context) => Container();\n+}\n",
                additions=4,
                deletions=0,
                changed_lines=[5, 6, 7, 8],
            ),
        ],
        languages_detected={Language.PYTHON, Language.CPP, Language.DART},
    )


@pytest.fixture
def sample_tool_findings() -> list[ToolResult]:
    """Pre-built tool results for testing the LLM / output layers."""
    return [
        ToolResult(
            tool_name="semgrep",
            success=True,
            findings=[
                ToolFinding(
                    tool="semgrep",
                    file_path="app/auth.py",
                    line=13,
                    severity="high",
                    category="security",
                    rule_id="python.lang.security.audit.md5-used",
                    title="Use of MD5 hash",
                    message="MD5 is cryptographically broken. Use SHA-256 or better.",
                ),
            ],
        ),
        ToolResult(
            tool_name="bandit",
            success=True,
            findings=[
                ToolFinding(
                    tool="bandit",
                    file_path="app/utils.py",
                    line=4,
                    severity="high",
                    category="security",
                    rule_id="B602",
                    title="subprocess call with shell=True",
                    message="Using shell=True with subprocess can be a security hazard.",
                ),
            ],
        ),
        ToolResult(tool_name="ruff", success=True, findings=[]),
    ]
