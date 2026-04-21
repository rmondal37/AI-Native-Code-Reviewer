"""Pydantic schemas for API request/response and internal data transfer."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# GitHub webhook payloads (only the fields we care about)
# ---------------------------------------------------------------------------

class PRUser(BaseModel):
    login: str


class PRHead(BaseModel):
    sha: str
    ref: str


class PRBase(BaseModel):
    sha: str
    ref: str


class PullRequest(BaseModel):
    number: int
    title: str
    body: str | None = None
    user: PRUser
    head: PRHead
    base: PRBase
    diff_url: str
    html_url: str


class Repository(BaseModel):
    full_name: str
    clone_url: str
    default_branch: str = "main"


class PRWebhookPayload(BaseModel):
    action: str
    number: int
    pull_request: PullRequest
    repository: Repository


# ---------------------------------------------------------------------------
# Internal schemas
# ---------------------------------------------------------------------------

class Language(str, Enum):
    PYTHON = "python"
    JAVA = "java"
    CPP = "cpp"
    DART = "dart"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"
    UNKNOWN = "unknown"


class FileDiff(BaseModel):
    """Parsed representation of a single file's diff."""
    filename: str
    status: str  # added, modified, removed, renamed
    language: Language = Language.UNKNOWN
    patch: str = ""
    additions: int = 0
    deletions: int = 0
    changed_lines: list[int] = Field(default_factory=list)


class PRDiff(BaseModel):
    """Full PR diff broken into per-file chunks."""
    repo_full_name: str
    pr_number: int
    head_sha: str
    base_sha: str
    files: list[FileDiff] = Field(default_factory=list)
    languages_detected: set[Language] = Field(default_factory=set)


class ToolFinding(BaseModel):
    """Standardised output from any analysis tool."""
    tool: str
    file_path: str
    line: int | None = None
    end_line: int | None = None
    severity: str  # critical, high, medium, low, info
    category: str  # security, logic, style, coverage, performance
    rule_id: str = ""
    title: str
    message: str
    suggestion: str = ""


class ToolResult(BaseModel):
    """Result wrapper from running a single tool."""
    tool_name: str
    success: bool
    findings: list[ToolFinding] = Field(default_factory=list)
    raw_output: str = ""
    error: str = ""
    execution_time_seconds: float = 0.0


class ReviewComment(BaseModel):
    """A single inline or file-level comment to post on the PR."""
    file_path: str
    line: int | None = None
    side: str = "RIGHT"
    severity: str
    title: str
    body: str


class ReviewResult(BaseModel):
    """Final output of the agent — ready to post to GitHub."""
    summary: str
    verdict: str  # approve, request_changes, comment
    comments: list[ReviewComment] = Field(default_factory=list)
    stats: dict[str, int] = Field(default_factory=dict)
