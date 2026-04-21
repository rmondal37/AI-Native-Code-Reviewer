"""SQLAlchemy models for persistent job state and review history."""

from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Declarative base for all models."""


class JobStatus(str, enum.Enum):
    QUEUED = "queued"
    FETCHING_DIFF = "fetching_diff"
    RUNNING_TOOLS = "running_tools"
    ANALYSING = "analysing"
    POSTING_REVIEW = "posting_review"
    COMPLETED = "completed"
    FAILED = "failed"


class Severity(str, enum.Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class ReviewJob(Base):
    """Tracks the lifecycle of a single PR review."""

    __tablename__ = "review_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    github_delivery_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    repo_full_name: Mapped[str] = mapped_column(String(256), index=True)
    pr_number: Mapped[int] = mapped_column(Integer)
    head_sha: Mapped[str] = mapped_column(String(40))
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus), default=JobStatus.QUEUED, index=True
    )
    celery_task_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # Checkpoint: serialised intermediate state so a crashed worker can resume.
    checkpoint_data: Mapped[str | None] = mapped_column(Text, nullable=True)

    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    findings: Mapped[list[ReviewFinding]] = relationship(back_populates="job", cascade="all, delete")

    __table_args__ = (Index("ix_repo_pr", "repo_full_name", "pr_number"),)


class ReviewFinding(Base):
    """An individual finding (comment) within a review."""

    __tablename__ = "review_findings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("review_jobs.id", ondelete="CASCADE"))
    file_path: Mapped[str] = mapped_column(String(512))
    line_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    severity: Mapped[Severity] = mapped_column(Enum(Severity))
    category: Mapped[str] = mapped_column(String(64))  # security, logic, style, coverage
    title: Mapped[str] = mapped_column(String(256))
    body: Mapped[str] = mapped_column(Text)
    tool_source: Mapped[str | None] = mapped_column(String(64), nullable=True)  # semgrep, bandit, llm, …
    posted: Mapped[bool] = mapped_column(default=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    job: Mapped[ReviewJob] = relationship(back_populates="findings")
